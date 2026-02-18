# AI-enabled Career & Skill Gap Analyzer Dashboard (Local MVP)

This is a complete local MVP web app:
- Backend: Python Flask REST API
- Frontend: HTML + Bootstrap + Vanilla JS
- Data: JSON files (roles → skills, skills → resources, skills synonyms)
- Resume parsing: lightweight text extraction for PDF/DOCX/TXT + keyword/synonym matching
- No deep learning, no cloud services, no paid APIs

## Features
### Input modes
1) Manual Input: enter skill + level (1–3)
2) Resume Mode:
   - Upload PDF/DOCX/TXT OR paste resume text
   - Extract skills via keyword matching (synonyms supported)
   - Default extracted skill level = Beginner (1) if not inferred
   - Editable extracted skills table before analysis

### Outputs
- Readiness score (0–100) with breakdown per skill
- Skill gaps + severity (required_level − your_level)
- Top 2 career recommendations using cosine similarity
- Personalized roadmap (4–6 weeks): skills + free resources + mini project each week
- Explainability: shows how readiness was computed

---

## Setup (Local)

### 1) Create and activate a virtual environment (recommended)
**Windows (PowerShell)**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
