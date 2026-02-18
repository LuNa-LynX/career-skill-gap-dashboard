let roles = [];
let skillsMeta = [];
let readinessChart = null;

function el(id) { return document.getElementById(id); }

function showMsg(type, text) {
  const box = el("msgBox");
  box.className = `alert alert-${type}`;
  box.textContent = text;
  box.classList.remove("d-none");
}

function clearMsg() {
  const box = el("msgBox");
  box.classList.add("d-none");
  box.textContent = "";
}

function setMode(mode) {
  // mode: "manual" | "resume"
  const manual = el("manualMode");
  const resume = el("resumeMode");
  const btnManual = el("btnManual");
  const btnResume = el("btnResume");

  if (mode === "manual") {
    manual.classList.remove("d-none");
    resume.classList.add("d-none");
    btnManual.classList.add("active");
    btnResume.classList.remove("active");
  } else {
    manual.classList.add("d-none");
    resume.classList.remove("d-none");
    btnManual.classList.remove("active");
    btnResume.classList.add("active");
  }
  clearMsg();
}

function levelSelectHTML(selected = 1) {
  const opts = [
    { v: 1, t: "1 (Beginner)" },
    { v: 2, t: "2 (Intermediate)" },
    { v: 3, t: "3 (Advanced)" }
  ];
  return `
    <select class="form-select form-select-sm levelSel">
      ${opts.map(o => `<option value="${o.v}" ${Number(selected) === o.v ? "selected" : ""}>${o.t}</option>`).join("")}
    </select>
  `;
}

function skillDatalistId() {
  return "skillsDatalist";
}

function ensureSkillsDatalist() {
  // Create a datalist for skill autocomplete.
  let dl = document.getElementById(skillDatalistId());
  if (dl) return;

  dl = document.createElement("datalist");
  dl.id = skillDatalistId();

  (skillsMeta || []).forEach(s => {
    const opt = document.createElement("option");
    opt.value = s.skill;
    dl.appendChild(opt);
  });
  document.body.appendChild(dl);
}

function addManualRow(skill = "", level = 1) {
  ensureSkillsDatalist();
  const tbody = el("manualSkillsBody");
  const tr = document.createElement("tr");

  tr.innerHTML = `
    <td>
      <input class="form-control form-control-sm skillInput" list="${skillDatalistId()}" placeholder="e.g., Python" value="${escapeHtml(skill)}">
    </td>
    <td>${levelSelectHTML(level)}</td>
    <td class="text-end">
      <button class="btn btn-outline-danger btn-sm btnDel">Remove</button>
    </td>
  `;

  tr.querySelector(".btnDel").addEventListener("click", () => tr.remove());
  tbody.appendChild(tr);
}

function addExtractedRow(skill, level, matchedTerms = []) {
  const tbody = el("extractedSkillsBody");
  const tr = document.createElement("tr");

  tr.innerHTML = `
    <td><input class="form-control form-control-sm skillInput" value="${escapeHtml(skill)}"></td>
    <td>${levelSelectHTML(level)}</td>
    <td><span class="small text-muted">${escapeHtml((matchedTerms || []).join(", "))}</span></td>
    <td class="text-end"><button class="btn btn-outline-danger btn-sm btnDel">X</button></td>
  `;
  tr.querySelector(".btnDel").addEventListener("click", () => tr.remove());
  tbody.appendChild(tr);
}

function getSkillsFromTable(tbodyId) {
  const tbody = el(tbodyId);
  const rows = Array.from(tbody.querySelectorAll("tr"));
  const items = [];
  for (const r of rows) {
    const skillInput = r.querySelector(".skillInput");
    const levelSel = r.querySelector(".levelSel");
    const skill = (skillInput?.value || "").trim();
    const level = Number(levelSel?.value || 1);
    if (!skill) continue;
    items.push({ skill, level });
  }
  return items;
}

function escapeHtml(str) {
  return String(str || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function fetchMeta() {
  const [rolesRes, skillsRes] = await Promise.all([
    fetch("/meta/roles"),
    fetch("/meta/skills")
  ]);

  const rolesJson = await rolesRes.json();
  const skillsJson = await skillsRes.json();

  roles = rolesJson.roles || [];
  skillsMeta = skillsJson.skills || [];

  const roleSelect = el("preferredRole");
  roles.forEach(r => {
    const opt = document.createElement("option");
    opt.value = r;
    opt.textContent = r;
    roleSelect.appendChild(opt);
  });

  // Start with two empty manual rows
  addManualRow("", 1);
  addManualRow("", 1);
}

function renderResults(data) {
  el("resultsEmpty").classList.add("d-none");
  el("resultsArea").classList.remove("d-none");

  const targetRole = data.target_role || "";
  el("resultSubtitle").textContent = `Target role: ${targetRole}`;
  el("targetRoleLine").textContent = `Target role used for gaps/readiness: ${targetRole}`;

  // Readiness
  const readiness = data.readiness || {};
  const score = readiness.score ?? 0;
  el("readinessScore").textContent = `${score}`;
  el("readinessMethod").textContent = readiness.method || "";

  renderReadinessChart(score);

  // Recommendations
  const rec = (data.career_recommendations || {}).top_2 || [];
  const ol = el("recommendationsList");
  ol.innerHTML = "";
  rec.forEach(item => {
    const li = document.createElement("li");
    li.textContent = `${item.role} — score ${item.score}`;
    ol.appendChild(li);
  });

  // Gaps
  const gaps = data.skill_gaps || [];
  const gapsBody = el("gapsBody");
  gapsBody.innerHTML = "";
  if (gaps.length === 0) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td colspan="6" class="text-muted">No gaps found for this role. Nice.</td>`;
    gapsBody.appendChild(tr);
  } else {
    gaps.forEach(g => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${escapeHtml(g.skill)}</td>
        <td>${g.required_level}</td>
        <td>${g.student_level}</td>
        <td><span class="badge bg-warning text-dark">${g.severity}</span></td>
        <td>${g.weight}</td>
        <td><span class="badge bg-secondary">${g.priority_score}</span></td>
      `;
      gapsBody.appendChild(tr);
    });
  }

  // Roadmap
  const roadmap = (data.roadmap || {}).plan || [];
  const acc = el("roadmapAccordion");
  acc.innerHTML = "";

  roadmap.forEach((w, idx) => {
    const wid = `wk${idx}`;
    const skills = (w.skills || []);
    const resources = (w.resources || []);

    const skillsHtml = skills.length
      ? `<ul class="mb-2">${skills.map(s => `<li><b>${escapeHtml(s.skill)}</b> (severity ${s.severity}, priority ${s.priority_score})</li>`).join("")}</ul>`
      : `<div class="text-muted mb-2">No new skills this week.</div>`;

    const resHtml = resources.length
      ? `<ul class="mb-2">${resources.map(r => `<li><span class="badge bg-light text-dark me-1">${escapeHtml(r.skill)}</span> <a href="${escapeHtml(r.url)}" target="_blank" rel="noreferrer">${escapeHtml(r.title)}</a> <span class="text-muted small">(${escapeHtml(r.type)})</span></li>`).join("")}</ul>`
      : `<div class="text-muted mb-2">No resources listed.</div>`;

    const item = document.createElement("div");
    item.className = "accordion-item";
    item.innerHTML = `
      <h2 class="accordion-header" id="h-${wid}">
        <button class="accordion-button ${idx === 0 ? "" : "collapsed"}" type="button" data-bs-toggle="collapse" data-bs-target="#c-${wid}">
          Week ${w.week}
        </button>
      </h2>
      <div id="c-${wid}" class="accordion-collapse collapse ${idx === 0 ? "show" : ""}" data-bs-parent="#roadmapAccordion">
        <div class="accordion-body">
          <div class="mb-2"><b>Skills</b></div>
          ${skillsHtml}
          <div class="mb-2"><b>Free Resources</b></div>
          ${resHtml}
          <div class="mb-2"><b>Mini Project</b></div>
          <div>${escapeHtml(w.mini_project || "")}</div>
        </div>
      </div>
    `;
    acc.appendChild(item);
  });

  // Explainability
  const explain = ((data.explainability || {}).readiness_breakdown) || [];
  const explainBody = el("explainBody");
  explainBody.innerHTML = "";
  explain.forEach(x => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(x.skill)}</td>
      <td>${x.required_level} <span class="text-muted small">(${escapeHtml(x.required_label)})</span></td>
      <td>${x.weight}</td>
      <td>${x.student_level} <span class="text-muted small">(${escapeHtml(x.student_label)})</span></td>
      <td>${x.coverage}</td>
      <td>${x.contribution}</td>
    `;
    explainBody.appendChild(tr);
  });
}

function renderReadinessChart(score) {
  const ctx = document.getElementById("readinessChart");
  if (!ctx) return;

  const val = Math.max(0, Math.min(100, Number(score || 0)));
  const remain = 100 - val;

  if (readinessChart) {
    readinessChart.destroy();
    readinessChart = null;
  }

  readinessChart = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: ["Ready", "Remaining"],
      datasets: [{
        data: [val, remain]
      }]
    },
    options: {
      responsive: true,
      plugins: {
        legend: { display: false },
        tooltip: { enabled: true }
      },
      cutout: "70%"
    }
  });
}

async function analyze(skills) {
  clearMsg();

  const name = (el("studentName").value || "").trim();
  const preferred_role = el("preferredRole").value || "";

  if (!skills || skills.length === 0) {
    showMsg("warning", "Please add at least one skill before analyzing.");
    return;
  }

  const payload = { name, preferred_role, skills };

  const res = await fetch("/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });

  const data = await res.json();
  if (!res.ok) {
    showMsg("danger", data.error || "Analyze failed.");
    return;
  }

  renderResults(data);
}

async function extractSkills() {
  clearMsg();
  el("btnAnalyzeResume").disabled = true;
  el("extractedSkillsBody").innerHTML = "";
  el("assumptionsBox").classList.add("d-none");
  el("assumptionsBox").textContent = "";

  const fileInput = el("resumeFile");
  const text = (el("resumeText").value || "").trim();

  let res;
  if (fileInput.files && fileInput.files.length > 0) {
    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    res = await fetch("/extract-skills", { method: "POST", body: fd });
  } else if (text) {
    res = await fetch("/extract-skills", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text })
    });
  } else {
    showMsg("warning", "Upload a resume file or paste resume text.");
    return;
  }

  const data = await res.json();
  if (!res.ok) {
    showMsg("danger", data.error || "Extraction failed.");
    return;
  }

  const extracted = data.extracted_skills || {};
  const assumptions = data.assumptions || [];

  if (assumptions.length) {
    el("assumptionsBox").classList.remove("d-none");
    el("assumptionsBox").textContent = assumptions.join(" ");
  }

  const keys = Object.keys(extracted);
  if (keys.length === 0) {
    showMsg("warning", "No skills matched from the resume text. Try adding skills manually or check your resume content.");
    return;
  }

  keys.sort().forEach(skill => {
    const item = extracted[skill];
    const level = Number(item.level || 1);
    const matchedTerms = item.matched_terms || [];
    addExtractedRow(skill, level, matchedTerms);
  });

  el("btnAnalyzeResume").disabled = false;
}

function clearAll() {
  clearMsg();

  // manual
  el("manualSkillsBody").innerHTML = "";
  addManualRow("", 1);
  addManualRow("", 1);

  // resume
  el("resumeFile").value = "";
  el("resumeText").value = "";
  el("extractedSkillsBody").innerHTML = "";
  el("btnAnalyzeResume").disabled = true;
  el("assumptionsBox").classList.add("d-none");
  el("assumptionsBox").textContent = "";

  // results
  el("resultsArea").classList.add("d-none");
  el("resultsEmpty").classList.remove("d-none");
  el("resultSubtitle").textContent = "Run an analysis to see results.";
  if (readinessChart) {
    readinessChart.destroy();
    readinessChart = null;
  }
}

window.addEventListener("DOMContentLoaded", async () => {
  // Mode buttons
  el("btnManual").addEventListener("click", () => setMode("manual"));
  el("btnResume").addEventListener("click", () => setMode("resume"));

  // Manual actions
  el("btnAddManualSkill").addEventListener("click", () => addManualRow("", 1));
  el("btnAnalyzeManual").addEventListener("click", () => {
    const skills = getSkillsFromTable("manualSkillsBody");
    analyze(skills);
  });

  // Resume actions
  el("btnExtract").addEventListener("click", extractSkills);
  el("btnAnalyzeResume").addEventListener("click", () => {
    const skills = getSkillsFromTable("extractedSkillsBody");
    analyze(skills);
  });

  // Clear
  el("btnClear").addEventListener("click", clearAll);

  // Load meta
  await fetchMeta();
  setMode("manual");
});
