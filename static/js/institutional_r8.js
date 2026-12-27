window.R8Admin = (() => {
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

  async function renderHub(containerId = "r8-admin-root") {
    const el = document.getElementById(containerId);
    if (!el) return;
    try {
      const prof = await api("/api/r5/profile");
      if (!["SUPER_ADMIN", "AUTHORIZED_EDITOR"].includes(String(prof.role).toUpperCase())) return;
      el.innerHTML = `
        <div class="card" style="padding:14px;margin-bottom:14px;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
            <strong style="font-size:1.05rem;">Institutional Admin &amp; Audit Logs</strong>
            <div style="display:flex;gap:6px;">
              <button class="btn btn-sm" onclick="R8Admin.loadTab('institutions')">Institutions &amp; Cohorts</button>
              <button class="btn btn-sm" onclick="R8Admin.loadTab('audit')">Audit Logs</button>
            </div>
          </div>
          <div id="r8-tab-body">Loading...</div>
        </div>`;
      loadTab("institutions");
    } catch (_) {}
  }

  async function loadTab(tab) {
    const box = document.getElementById("r8-tab-body");
    if (!box) return;
    try {
      if (tab === "institutions") {
        const list = await api("/api/r8/institutions");
        box.innerHTML = `
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;">
            <input id="r8-inst-name" class="form-control" placeholder="Institution / Hospital Name" style="max-width:220px;">
            <input id="r8-inst-dept" class="form-control" value="Orthopaedics" placeholder="Department" style="max-width:150px;">
            <button class="btn btn-sm btn-primary" onclick="R8Admin.createInst()">+ Add Institution</button>
          </div>
          ${list.map(i => `
            <div class="card" style="padding:10px;margin-bottom:8px;">
              <strong>${i.name}</strong> (${i.department}) — Code: <code>${i.code}</code> | Cohort Members: ${i.member_count}
              <div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap;">
                <button class="btn btn-sm" onclick="R8Admin.openOnboard('${i.id}','${i.name}')">Batch Onboard</button>
                <a class="btn btn-sm" href="/api/r8/institutions/${i.id}/analytics-export" target="_blank">Export Analytics CSV</a>
              </div>
            </div>`).join("") || "<p>No institutions configured yet.</p>"}
          <div id="r8-onboard-box"></div>`;
      } else if (tab === "audit") {
        const logs = await api("/api/r8/audit-logs?limit=50");
        box.innerHTML = `
          <div style="overflow-x:auto;">
            <table class="table" style="width:100%;font-size:0.85rem;">
              <thead><tr><th>Time</th><th>Action</th><th>Target</th><th>Actor</th></tr></thead>
              <tbody>${logs.map(l => `<tr><td>${new Date(l.created_at).toLocaleString()}</td><td><code>${l.action}</code></td><td>${l.target_type} ${l.target_id?.slice(0,8)||""}</td><td>${l.actor_email || l.actor_id?.slice(0,8)}</td></tr>`).join("")}</tbody>
            </table>
          </div>`;
      }
    } catch (e) {
      box.innerHTML = `<p style="color:#dc2626;">${e.message}</p>`;
    }
  }

  async function createInst() {
    await api("/api/r8/institutions", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("r8-inst-name").value,
        department: document.getElementById("r8-inst-dept").value,
      }),
    });
    loadTab("institutions");
  }

  function openOnboard(id, name) {
    document.getElementById("r8-onboard-box").innerHTML = `
      <div class="card" style="padding:10px;margin-top:8px;">
        <h6>Batch Onboard Residents → ${name}</h6>
        <textarea id="r8-batch-txt" class="form-control" rows="4" placeholder="One per line: email@hospital.edu, PGY-2, READER"></textarea>
        <button class="btn btn-sm btn-primary" style="margin-top:6px;" onclick="R8Admin.submitBatch('${id}')">Run Batch Onboarding</button>
      </div>`;
  }

  async function submitBatch(id) {
    const lines = document.getElementById("r8-batch-txt").value.split("\n").map(l => l.trim()).filter(Boolean);
    const residents = lines.map(l => {
      const [email, cohort_label = "PGY-1", role = "READER"] = l.split(",").map(s => s.trim());
      return { email, cohort_label, role };
    });
    const res = await api("/api/r8/institutions/batch-onboard", {
      method: "POST",
      body: JSON.stringify({ institution_id: id, residents }),
    });
    alert(`Onboarded ${res.onboarded} resident(s)`);
    loadTab("institutions");
  }

  return { renderHub, loadTab, createInst, openOnboard, submitBatch };
})();

(() => {
  const mountR8 = () => {
    const shell = document.getElementById("app-shell");
    if (!shell || shell.classList.contains("hidden")) return;
    let root = document.getElementById("r8-admin-root");
    if (!root) {
      root = document.createElement("div");
      root.id = "r8-admin-root";
      root.style.cssText = "margin:10px auto 96px auto;max-width:960px;padding:0 14px;";
      const r5 = document.getElementById("r5-ecosystem-root");
      if (r5 && r5.parentNode) r5.parentNode.insertAdjacentElement("afterend", root);
      else (shell.querySelector("main, .main-content, .content, #view-home") || shell).appendChild(root);
    }
    if (!root.dataset.r8Mounted) {
      root.dataset.r8Mounted = "1";
      window.R8Admin.renderHub("r8-admin-root");
    }
  };
  setInterval(mountR8, 900);
  document.addEventListener("DOMContentLoaded", mountR8);
})();
