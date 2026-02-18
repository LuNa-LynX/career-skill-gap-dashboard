import os
import json
import math
import re
from typing import Dict, List, Tuple, Any

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS

import pdfplumber
from docx import Document

# -----------------------------
# Config
# -----------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

ROLES_PATH = os.path.join(DATA_DIR, "roles.json")
RESOURCES_PATH = os.path.join(DATA_DIR, "resources.json")
SYNONYMS_PATH = os.path.join(DATA_DIR, "skills_synonyms.json")

LEVEL_LABELS = {1: "Beginner", 2: "Intermediate", 3: "Advanced"}


# -----------------------------
# Helpers: load JSON
# -----------------------------
def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


roles_data = load_json(ROLES_PATH)             # role -> required_skills
resources_data = load_json(RESOURCES_PATH)     # skill -> resources
synonyms_data = load_json(SYNONYMS_PATH)       # canonical_skill -> synonyms

# Build reverse synonym map: synonym -> canonical
# Include canonical name itself as a recognized token.
synonym_to_canonical: Dict[str, str] = {}
all_canonical_skills: List[str] = []

for canonical, syns in synonyms_data.items():
    all_canonical_skills.append(canonical)
    synonym_to_canonical[canonical.lower()] = canonical
    for s in syns:
        synonym_to_canonical[s.lower()] = canonical

# Precompute regex patterns for matching.
# For very short synonyms like "js", prefer word boundaries.
def make_pattern(token: str) -> re.Pattern:
    t = re.escape(token)
    if len(token) <= 3:
        return re.compile(rf"\b{t}\b", re.IGNORECASE)
    return re.compile(t, re.IGNORECASE)

synonym_patterns: List[Tuple[str, re.Pattern]] = []
for syn, canonical in synonym_to_canonical.items():
    synonym_patterns.append((syn, make_pattern(syn)))

# Sort patterns so longer tokens match first (reduces false positives for short tokens)
synonym_patterns.sort(key=lambda x: len(x[0]), reverse=True)


# -----------------------------
# Vector math
# -----------------------------
def cosine_similarity(a: Dict[str, float], b: Dict[str, float]) -> float:
    # Compute cosine similarity for sparse vectors.
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0

    keys = set(a.keys()) | set(b.keys())
    for k in keys:
        av = float(a.get(k, 0.0))
        bv = float(b.get(k, 0.0))
        dot += av * bv
        norm_a += av * av
        norm_b += bv * bv

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def clamp_level(level: Any) -> int:
    try:
        lvl = int(level)
    except Exception:
        return 1
    return max(1, min(3, lvl))


# -----------------------------
# Text extraction
# -----------------------------
def extract_text_from_pdf(file_path: str) -> str:
    text_parts = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            text_parts.append(page_text)
    return "\n".join(text_parts)


def extract_text_from_docx(file_path: str) -> str:
    doc = Document(file_path)
    paras = [p.text for p in doc.paragraphs if p.text]
    return "\n".join(paras)


def extract_text_from_txt(file_path: str) -> str:
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def extract_skills_from_text(raw_text: str) -> Dict[str, Dict[str, Any]]:
    """
    Keyword matching using predefined synonym dictionary.
    Returns:
      {
        "Python": {"level": 1, "source": "resume", "inferred": True, "matched_terms": ["python"]},
        ...
      }
    """
    text = (raw_text or "").strip()
    if not text:
        return {}

    found: Dict[str, Dict[str, Any]] = {}
    lowered = text.lower()

    matched_terms_by_skill: Dict[str, set] = {}

    # Keyword scan
    for syn, pattern in synonym_patterns:
        if pattern.search(lowered):
            canonical = synonym_to_canonical[syn]
            matched_terms_by_skill.setdefault(canonical, set()).add(syn)

    for canonical, terms in matched_terms_by_skill.items():
        found[canonical] = {
            "level": 1,  # default Beginner if cannot infer
            "source": "resume",
            "inferred": True,
            "matched_terms": sorted(list(terms))
        }

    return found


# -----------------------------
# Analysis logic
# -----------------------------
def build_student_vector(skills_list: List[Dict[str, Any]]) -> Dict[str, float]:
    """
    Build skill -> level vector
    """
    vec: Dict[str, float] = {}
    for item in skills_list:
        skill = str(item.get("skill", "")).strip()
        if not skill:
            continue
        level = clamp_level(item.get("level", 1))
        vec[skill] = float(level)
    return vec


def build_role_vector(role_required: Dict[str, Any]) -> Dict[str, float]:
    """
    role_required example:
      {
        "Python": {"level": 2, "weight": 1.2},
        ...
      }
    For cosine similarity, we use required level * weight (so important skills matter more).
    """
    vec: Dict[str, float] = {}
    for skill, meta in role_required.items():
        req_level = clamp_level(meta.get("level", 1))
        weight = float(meta.get("weight", 1.0))
        vec[skill] = float(req_level) * weight
    return vec


def compute_readiness(role_required: Dict[str, Any], student_vec: Dict[str, float]) -> Tuple[float, List[Dict[str, Any]]]:
    """
    Readiness score (0-100) based on weighted coverage:
      coverage(skill) = min(student_level / required_level, 1)
      contribution = weight * coverage
      readiness = sum(contribution) / sum(weight) * 100

    Returns:
      readiness_score, breakdown list per skill
    """
    total_weight = 0.0
    total_contrib = 0.0
    breakdown = []

    for skill, meta in role_required.items():
        req_level = clamp_level(meta.get("level", 1))
        weight = float(meta.get("weight", 1.0))
        student_level = float(student_vec.get(skill, 0.0))

        coverage = 0.0
        if req_level > 0:
            coverage = min(student_level / float(req_level), 1.0)

        contribution = weight * coverage

        total_weight += weight
        total_contrib += contribution

        breakdown.append({
            "skill": skill,
            "required_level": req_level,
            "required_label": LEVEL_LABELS.get(req_level, str(req_level)),
            "weight": round(weight, 3),
            "student_level": int(student_level),
            "student_label": LEVEL_LABELS.get(int(student_level), "None") if student_level > 0 else "None",
            "coverage": round(coverage, 3),
            "contribution": round(contribution, 3)
        })

    readiness = 0.0
    if total_weight > 0:
        readiness = (total_contrib / total_weight) * 100.0

    return round(readiness, 2), breakdown


def compute_skill_gaps(role_required: Dict[str, Any], student_vec: Dict[str, float]) -> List[Dict[str, Any]]:
    """
    Missing skills and severity:
      severity = required_level - student_level
    Include skills where severity > 0 (missing or under-level).
    """
    gaps = []
    for skill, meta in role_required.items():
        req_level = clamp_level(meta.get("level", 1))
        weight = float(meta.get("weight", 1.0))
        student_level = int(student_vec.get(skill, 0.0))
        severity = req_level - student_level
        if severity > 0:
            gaps.append({
                "skill": skill,
                "required_level": req_level,
                "student_level": student_level,
                "severity": severity,
                "weight": round(weight, 3),
                "priority_score": round(weight * severity, 3)
            })

    gaps.sort(key=lambda x: x["priority_score"], reverse=True)
    return gaps


def choose_target_role(preferred_role: str, student_vec: Dict[str, float]) -> str:
    # If preferred role exists, use it.
    if preferred_role and preferred_role in roles_data:
        return preferred_role

    # Otherwise choose best cosine match.
    best_role = None
    best_score = -1.0
    for role_name, role_required in roles_data.items():
        role_vec = build_role_vector(role_required)
        score = cosine_similarity(student_vec, role_vec)
        if score > best_score:
            best_score = score
            best_role = role_name

    return best_role or list(roles_data.keys())[0]


def get_top_career_recommendations(student_vec: Dict[str, float], top_k: int = 2) -> List[Dict[str, Any]]:
    scores = []
    for role_name, role_required in roles_data.items():
        role_vec = build_role_vector(role_required)
        score = cosine_similarity(student_vec, role_vec)
        scores.append((role_name, score))

    scores.sort(key=lambda x: x[1], reverse=True)
    top = scores[:top_k]
    return [{"role": r, "score": round(s, 4)} for r, s in top]


def roadmap_weeks_from_gaps(gaps: List[Dict[str, Any]]) -> int:
    # Simple rule: more missing skills => more weeks (4-6).
    n = len(gaps)
    if n <= 4:
        return 4
    if n <= 7:
        return 5
    return 6


def generate_roadmap(gaps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    4-6 week roadmap from missing skills.
    Prioritize by (importance weight × gap severity) => priority_score.
    Each week: skills + free resources + a mini project task.
    """
    if not gaps:
        return [{
            "week": 1,
            "skills": [],
            "resources": [],
            "mini_project": "You are already covering the required skills. Build a small portfolio project to showcase your strengths."
        }]

    weeks_count = roadmap_weeks_from_gaps(gaps)

    # Distribute skills across weeks (1-3 per week depending on count)
    skills_per_week = max(1, math.ceil(len(gaps) / weeks_count))

    roadmap = []
    idx = 0
    for w in range(1, weeks_count + 1):
        week_gaps = gaps[idx: idx + skills_per_week]
        idx += skills_per_week

        week_skills = []
        week_resources = []
        for g in week_gaps:
            skill = g["skill"]
            week_skills.append({
                "skill": skill,
                "severity": g["severity"],
                "priority_score": g["priority_score"]
            })

            # Attach resources (free links/titles stored in JSON)
            res_list = resources_data.get(skill, [])
            for r in res_list[:3]:
                week_resources.append({
                    "skill": skill,
                    "title": r.get("title", ""),
                    "type": r.get("type", ""),
                    "url": r.get("url", "")
                })

        # Mini project (simple and beginner-friendly)
        if week_skills:
            if len(week_skills) == 1:
                mp = f"Mini project: Create a small exercise that demonstrates {week_skills[0]['skill']} and write a short README explaining what you learned."
            else:
                skill_names = ", ".join([s["skill"] for s in week_skills])
                mp = f"Mini project: Build a small project that combines: {skill_names}. Keep it simple, focus on correctness, and publish it to GitHub."
        else:
            mp = "Mini project: Review and practice previous weeks, and improve your portfolio."

        roadmap.append({
            "week": w,
            "skills": week_skills,
            "resources": week_resources,
            "mini_project": mp
        })

        if idx >= len(gaps):
            # If we've assigned all gaps, remaining weeks become review/portfolio weeks
            for w2 in range(w + 1, weeks_count + 1):
                roadmap.append({
                    "week": w2,
                    "skills": [],
                    "resources": [],
                    "mini_project": "Portfolio week: Improve your resume and build one polished project showcasing your new skills."
                })
            break

    return roadmap


# -----------------------------
# Flask app
# -----------------------------
app = Flask(__name__, static_folder="static", template_folder="templates")
CORS(app)


@app.route("/", methods=["GET"])
def home():
    return render_template("index.html")


# -----------------------------
# API: Meta endpoints
# -----------------------------
@app.route("/meta/roles", methods=["GET"])
def meta_roles():
    return jsonify({
        "roles": sorted(list(roles_data.keys()))
    })


@app.route("/meta/skills", methods=["GET"])
def meta_skills():
    # Return canonical skills and synonyms
    skills = []
    for canonical in sorted(list(synonyms_data.keys())):
        skills.append({
            "skill": canonical,
            "synonyms": synonyms_data.get(canonical, [])
        })
    return jsonify({
        "skills": skills
    })


# -----------------------------
# API: Extract skills
# -----------------------------
@app.route("/extract-skills", methods=["POST"])
def extract_skills():
    """
    Accept:
      - multipart/form-data with file
      - application/json with {"text": "..."}
    Return extracted skills dict.
    """
    raw_text = ""

    # Case 1: JSON with text
    if request.is_json:
        payload = request.get_json(silent=True) or {}
        raw_text = str(payload.get("text", "")).strip()

    # Case 2: multipart file upload
    if not raw_text and "file" in request.files:
        f = request.files["file"]
        filename = (f.filename or "").lower()
        if not filename:
            return jsonify({"error": "No filename provided."}), 400

        ext = os.path.splitext(filename)[1]
        tmp_path = os.path.join(BASE_DIR, "_tmp_upload" + ext)
        f.save(tmp_path)

        try:
            if ext == ".pdf":
                raw_text = extract_text_from_pdf(tmp_path)
            elif ext == ".docx":
                raw_text = extract_text_from_docx(tmp_path)
            elif ext == ".txt":
                raw_text = extract_text_from_txt(tmp_path)
            else:
                return jsonify({"error": "Unsupported file type. Use PDF, DOCX, or TXT."}), 400
        finally:
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    if not raw_text:
        return jsonify({"error": "No resume text provided. Upload a file or paste text."}), 400

    extracted = extract_skills_from_text(raw_text)

    # UI assumptions: default level is Beginner if not inferred
    assumptions = []
    if extracted:
        assumptions.append("Proficiency levels could not be reliably inferred, so extracted skills default to Beginner (1). You can edit levels before analysis.")

    return jsonify({
        "extracted_skills": extracted,
        "assumptions": assumptions,
        "text_length": len(raw_text)
    })


# -----------------------------
# API: Analyze
# -----------------------------
@app.route("/analyze", methods=["POST"])
def analyze():
    """
    Input JSON:
      {
        "name": "Swathi",
        "preferred_role": "Data Analyst" (optional),
        "skills": [{"skill":"Python","level":2}, ...]
      }

    Output:
      readiness, gaps, recommendations, roadmap, explanations
    """
    if not request.is_json:
        return jsonify({"error": "Expected application/json"}), 400

    payload = request.get_json(silent=True) or {}

    name = str(payload.get("name", "")).strip()
    preferred_role = str(payload.get("preferred_role", "")).strip()
    skills_list = payload.get("skills", [])

    if not isinstance(skills_list, list):
        return jsonify({"error": "skills must be a list"}), 400

    student_vec = build_student_vector(skills_list)

    # Determine target role
    target_role = choose_target_role(preferred_role, student_vec)
    role_required = roles_data.get(target_role, {})

    # Compute outputs
    readiness_score, readiness_breakdown = compute_readiness(role_required, student_vec)
    gaps = compute_skill_gaps(role_required, student_vec)
    recommendations = get_top_career_recommendations(student_vec, top_k=2)
    roadmap = generate_roadmap(gaps)

    response = {
        "student": {
            "name": name,
            "skills_count": len(student_vec)
        },
        "target_role": target_role,
        "readiness": {
            "score": readiness_score,
            "scale": "0-100",
            "method": "Weighted coverage of required skills using min(student_level/required_level, 1) per skill"
        },
        "skill_gaps": gaps,
        "career_recommendations": {
            "method": "Cosine similarity between student skill vector and each role skill vector",
            "top_2": recommendations
        },
        "roadmap": {
            "weeks": len(roadmap),
            "plan": roadmap,
            "priority_method": "priority_score = weight * severity"
        },
        "explainability": {
            "readiness_breakdown": readiness_breakdown
        }
    }

    return jsonify(response)


if __name__ == "__main__":
    # Runs locally at http://127.0.0.1:5000
    app.run(debug=True)
