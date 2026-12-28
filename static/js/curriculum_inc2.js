window.ROMCurriculumInc2 = (() => {
  const api = async (url, opts = {}) => {
    const t = localStorage.getItem("token") || localStorage.getItem("access_token") || "";
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(t ? { Authorization: `Bearer ${t}` } : {}) },
      ...opts,
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  };

  async function render(hostId = "rom-inc2-root") {
    const host = document.getElementById(hostId);
    if (!host) return;
    try {
      const [pathways, comp] = await Promise.all([api("/api/inc2/pathways"), api("/api/inc2/competencies")]);
      const today = new Date().toISOString().slice(0, 10);
      host.innerHTML = `
        <div class="card" style="padding:14px;margin-bottom:14px;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
            <strong style="font-size:1.05rem;">Orthopaedic Curriculum Pathways (FCPS • UHS • FMU)</strong>
            <span style="font-size:0.76rem;padding:2px 8px;border-radius:99px;background:#e0f2fe;color:#0369a1;">Non-Duplicating Tag Registry</span>
          </div>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(0,1fr));gap:10px;margin-bottom:12px;">
            ${pathways.map(p => `
              <div class="card" style="padding:10px;">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <strong>${p.code}</strong>
                  <span style="font-size:0.72rem;padding:2px 6px;border-radius:99px;background:${p.has_verified_syllabus ? "#dcfce7" : "#fef3c7"};color:${p.has_verified_syllabus ? "#166534" : "#92400e"};">
                    ${p.has_verified_syllabus ? "Verified Official PDF" : "Awaiting Official PDF"}
                  </span>
                </div>
                <div style="font-size:0.84rem;font-weight:600;margin-top:4px;">${p.name}</div>
                <div style="font-size:0.76rem;opacity:0.75;">${p.authority}</div>
                <div style="font-size:0.8rem;margin-top:6px;">Mapped MCQs: <strong>${p.tagged_mcqs_count}</strong> • Official Docs: <strong>${p.official_documents.length}</strong></div>
              </div>`).join("")}
          </div>

          <hr style="margin:12px 0;opacity:0.2;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
            <strong style="font-size:1.02rem;">Clinical &amp; Surgical Competency Tracker (${comp.total_logged} Logged)</strong>
            <a class="btn btn-sm" href="/api/inc2/competencies/export" target="_blank">Export Educational CSV</a>
          </div>
          <div style="font-size:0.76rem;padding:6px 10px;border-radius:6px;background:#fef3c7;color:#92400e;margin-bottom:10px;">
            ${comp.disclaimer}
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;">
            <select id="inc2-prog" class="form-control" style="width:100%;max-width:100%;min-width:0;">
              <option value="FCPS-II">FCPS-II</option><option value="FCPS-I">FCPS-I</option><option value="UHS">UHS</option><option value="FMU">FMU</option>
            </select>
            <select id="inc2-type" class="form-control" style="width:100%;max-width:100%;min-width:0;">
              <option value="Mini-CEX">Mini-CEX</option><option value="DOPS">DOPS</option><option value="OSCE">OSCE</option><option value="Procedure">Procedure</option><option value="Case">Case</option>
            </select>
            <input id="inc2-title" class="form-control" placeholder="Case / Procedure (e.g. DHS Intertrochanteric Fixation)" style="width:100%;max-width:100%;min-width:0;">
            <input id="inc2-sup" class="form-control" placeholder="Supervisor (Optional)" style="width:100%;max-width:100%;min-width:0;">
            <input id="inc2-date" type="date" value="${today}" class="form-control" style="width:100%;max-width:100%;min-width:0;">
            <button class="btn btn-sm btn-primary" onclick="ROMCurriculumInc2.addLog()">+ Log Entry</button>
          </div>
          ${comp.items.slice(0, 6).map(it => `
            <div style="padding:6px 0;border-bottom:1px solid rgba(148,163,184,0.2);font-size:0.83rem;display:flex;justify-content:space-between;gap:8px;">
              <div><strong>[${it.program} • ${it.assessment_type}]</strong> ${it.case_title} <span style="opacity:0.75;">(${it.supervision_level})</span></div>
              <span style="opacity:0.75;white-space:nowrap;">${it.logged_date}</span>
            </div>`).join("") || "<p style='font-size:0.83rem;opacity:0.75;'>No personal educational competency entries logged yet.</p>"}
        </div>`;
    } catch (e) {
      host.innerHTML = `<div class="card" style="padding:10px;color:#dc2626;">Curriculum module error: ${e.message}</div>`;
    }
  }

  async function addLog() {
    const title = document.getElementById("inc2-title").value.trim();
    if (!title) return alert("Enter a case or procedure title.");
    await api("/api/inc2/competencies", {
      method: "POST",
      body: JSON.stringify({
        program: document.getElementById("inc2-prog").value,
        assessment_type: document.getElementById("inc2-type").value,
        case_title: title,
        supervisor_name: document.getElementById("inc2-sup").value.trim(),
        logged_date: document.getElementById("inc2-date").value,
      }),
    });
    render();
  }

  return { render, addLog };
})();

(function() {
  function mountInc2() {
    var shell = document.getElementById("app-shell");
    if (!shell || shell.classList.contains("hidden")) return;
    var r7 = document.getElementById("r7-specialized-root");
    if (!document.getElementById("rom-inc2-root") && r7 && r7.parentNode) {
      var div = document.createElement("div");
      div.id = "rom-inc2-root";
      div.style.cssText = "display:block;width:100%;max-width:960px;margin:14px auto;padding:0;box-sizing:border-box;";
      r7.parentNode.insertBefore(div, r7);
      window.ROMCurriculumInc2.render("rom-inc2-root");
    }
  }
  setInterval(mountInc2, 600);
})();
