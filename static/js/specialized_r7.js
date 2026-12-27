window.R7Specialized = (() => {
  const SYNC_KEY = "r7_offline_sync_queue";
  const SESSION_KEY = "r7_active_session";
  const THEME_KEY = "rom_ortho_theme";

  // 1. Dark / Light Mode & Tablet/Mobile Responsive Polish (preserving TWA zoom: 2.2 & .auth-shell)
  function injectResponsiveAndThemeStyles() {
    if (document.getElementById("r7-theme-style")) return;
    const st = document.createElement("style");
    st.id = "r7-theme-style";
    st.textContent = `
      body.dark-mode { background:#0f172a !important; color:#e2e8f0 !important; }
      body.dark-mode .card, body.dark-mode .panel, body.dark-mode .modal-content {
        background:#1e293b !important; color:#f1f5f9 !important; border-color:#334155 !important;
      }
      body.dark-mode input, body.dark-mode select, body.dark-mode textarea {
        background:#0f172a !important; color:#f8fafc !important; border-color:#475569 !important;
      }
      body.dark-mode .btn { background:#334155; color:#f8fafc; border-color:#475569; }
      body.dark-mode .btn-primary { background:#0d9488 !important; border-color:#0d9488 !important; color:#fff !important; }
      @media (min-width: 768px) and (max-width: 1180px) {
        #r7-specialized-root, #r5-ecosystem-root { max-width: 920px !important; padding: 0 20px !important; }
        .r7-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
      }
      @media (max-width: 767px) {
        .r7-grid { display: grid; grid-template-columns: 1fr; gap: 10px; }
      }
      .r7-pill-bar { display:flex; gap:6px; flex-wrap:wrap; align-items:center; margin-bottom:10px; }
      .r7-step-box { border-left:3px solid #0d9488; padding:8px 10px; margin-bottom:8px; background:rgba(13,148,136,0.06); border-radius:4px; }
    `;
    document.head.appendChild(st);
    if (localStorage.getItem(THEME_KEY) === "dark") document.body.classList.add("dark-mode");
  }

  function toggleTheme() {
    const isDark = document.body.classList.toggle("dark-mode");
    localStorage.setItem(THEME_KEY, isDark ? "dark" : "light");
    const btn = document.getElementById("r7-theme-btn");
    if (btn) btn.textContent = isDark ? "☀️ Light" : "🌙 Dark";
  }

  // 2. Service Worker + Offline Background Sync + Session Restoration
  function initOfflineAndLazyImages() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/static/sw.js").catch(() => {});
    }
    const setLazy = (root = document) => {
      root.querySelectorAll("img:not([loading])").forEach(img => {
        img.setAttribute("loading", "lazy");
        img.setAttribute("decoding", "async");
      });
    };
    setLazy();
    new MutationObserver(() => setLazy()).observe(document.body, { childList: true, subtree: true });

    window.addEventListener("online", flushSyncQueue);
    flushSyncQueue();
  }

  async function api(url, opts = {}) {
    const t = localStorage.getItem("token") || localStorage.getItem("access_token") || "";
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(t ? { Authorization: `Bearer ${t}` } : {}) },
      ...opts
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }

  function queueAttempt(attempt) {
    const q = JSON.parse(localStorage.getItem(SYNC_KEY) || "[]");
    q.push(attempt);
    localStorage.setItem(SYNC_KEY, JSON.stringify(q));
    flushSyncQueue();
  }

  async function flushSyncQueue() {
    if (!navigator.onLine) return;
    const q = JSON.parse(localStorage.getItem(SYNC_KEY) || "[]");
    if (!q.length) return;
    try {
      await api("/api/r7/attempts/sync", { method: "POST", body: JSON.stringify(q) });
      localStorage.removeItem(SYNC_KEY);
    } catch (_) {}
  }

  // 3. Four Specialized Orthopaedic Learning Modes UI
  async function renderHub(containerId = "r7-specialized-root") {
    const el = document.getElementById(containerId);
    if (!el) return;
    const isDark = document.body.classList.contains("dark-mode");
    const saved = JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
    el.innerHTML = `
      <div class="card" style="padding:14px;margin-bottom:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
          <strong style="font-size:1.05rem;">Orthopaedic Specialized Challenges</strong>
          <div style="display:flex;gap:6px;align-items:center;">
            <span id="r7-net-badge" style="font-size:0.78rem;padding:2px 8px;border-radius:12px;background:#dcfce7;color:#166534;">${navigator.onLine ? "Online" : "Offline Cached"}</span>
            <button id="r7-theme-btn" type="button" class="btn btn-sm" onclick="R7Specialized.toggleTheme()">${isDark ? "☀️ Light" : "🌙 Dark"}</button>
          </div>
        </div>
        ${saved ? `<div style="padding:6px 10px;margin-bottom:8px;background:#fef3c7;color:#92400e;border-radius:6px;font-size:0.85rem;display:flex;justify-content:space-between;align-items:center;">
          <span>Unfinished session: <strong>${saved.title}</strong></span>
          <button class="btn btn-sm btn-primary" onclick="R7Specialized.restoreSession()">Resume</button>
        </div>` : ""}
        <div class="r7-pill-bar">
          <button class="btn btn-sm" onclick="R7Specialized.loadMode('RADIOLOGY')">🩻 Radiology Challenge</button>
          <button class="btn btn-sm" onclick="R7Specialized.loadMode('SCENARIO')">🩺 Clinical Scenario</button>
          <button class="btn btn-sm" onclick="R7Specialized.loadMode('CLASSIFICATION')">📐 Classifications</button>
          <button class="btn btn-sm" onclick="R7Specialized.loadMode('SURGICAL')">🔪 Surgical Knowledge</button>
        </div>
        <div id="r7-mode-body">Select a specialized orthopaedic challenge above.</div>
      </div>`;
    window.addEventListener("online", () => { const b = document.getElementById("r7-net-badge"); if (b) b.textContent = "Online"; });
    window.addEventListener("offline", () => { const b = document.getElementById("r7-net-badge"); if (b) b.textContent = "Offline Cached"; });
  }

  async function loadMode(mode) {
    const body = document.getElementById("r7-mode-body");
    if (!body) return;
    body.innerHTML = `<p>Loading ${mode} cases...</p>`;
    try {
      const list = await api(`/api/r7/modules?mode=${mode}`);
      window._r7Modules = Object.fromEntries(list.map(m => [m.id, m]));
      body.innerHTML = `<div class="r7-grid">${list.map(m => `
        <div class="card" style="padding:10px;">
          <div style="font-size:0.75rem;opacity:0.75;">${m.category} • ${m.difficulty}</div>
          <strong>${m.title}</strong>
          <div style="margin-top:8px;">
            <button class="btn btn-sm btn-primary" onclick="R7Specialized.openModule('${m.id}')">Start Challenge</button>
          </div>
        </div>`).join("") || "<p>No modules available yet.</p>"}</div><div id="r7-active-runner" style="margin-top:12px;"></div>`;
    } catch (e) {
      body.innerHTML = `<p style="color:#dc2626;">Unable to load modules (${e.message}). Check connection or cached items.</p>`;
    }
  }

  function openModule(id, stepIdx = 0) {
    const m = (window._r7Modules || {})[id];
    const runner = document.getElementById("r7-active-runner");
    if (!m || !runner) return;
    localStorage.setItem(SESSION_KEY, JSON.stringify({ id: m.id, mode: m.mode, title: m.title, stepIdx }));
    const p = m.structured_payload || {};
    let html = `<div class="card" style="padding:12px;"><h5>${m.title}</h5><div style="font-size:0.8rem;opacity:0.8;margin-bottom:8px;">Ref: ${m.reference_book || "Standard Orthopaedic Text"}</div>`;
    if (m.image_url) html += `<img src="${m.image_url}" loading="lazy" style="max-width:100%;max-height:280px;border-radius:6px;margin-bottom:10px;">`;

    if (m.mode === "RADIOLOGY") {
      html += (p.prompts || []).map((pr, i) => `
        <div class="r7-step-box">
          <strong>${pr.step}:</strong> ${pr.question}
          <textarea id="r7-in-${i}" class="form-control" rows="2" placeholder="Enter your diagnosis / classification / plan..." style="margin:6px 0;"></textarea>
          <details><summary style="cursor:pointer;color:#0d9488;">Reveal Structured Answer</summary><p style="margin-top:4px;">${pr.expected}</p></details>
        </div>`).join("");
    } else if (m.mode === "SCENARIO") {
      const stages = p.stages || [];
      const cur = stages[stepIdx] || stages[0];
      html += `<div style="font-size:0.82rem;margin-bottom:6px;">Stage ${stepIdx + 1} of ${stages.length}: <strong>${cur.stage}</strong></div>
        <div class="r7-step-box"><p>${cur.prompt}</p><p><strong>Question:</strong> ${cur.question}</p>
        <textarea class="form-control" rows="2" placeholder="Your clinical reasoning..." style="margin:6px 0;"></textarea>
        <details><summary style="cursor:pointer;color:#0d9488;">Reveal Examiner Key</summary><p style="margin-top:4px;">${cur.answer}</p></details></div>
        <div style="display:flex;gap:8px;">
          ${stepIdx > 0 ? `<button class="btn btn-sm" onclick="R7Specialized.openModule('${id}',${stepIdx - 1})">← Prev Stage</button>` : ""}
          ${stepIdx < stages.length - 1 ? `<button class="btn btn-sm btn-primary" onclick="R7Specialized.openModule('${id}',${stepIdx + 1})">Next Stage →</button>` : ""}
        </div>`;
    } else if (m.mode === "CLASSIFICATION") {
      html += (p.systems || []).map(s => `
        <div class="r7-step-box"><strong>${s.system}:</strong> ${s.prompt}
        <details style="margin-top:4px;"><summary style="cursor:pointer;color:#0d9488;">Reveal Classification</summary><p style="margin-top:4px;">${s.answer}</p></details></div>`).join("");
    } else if (m.mode === "SURGICAL") {
      html += (p.blocks || []).map(b => `
        <div class="r7-step-box"><strong>${b.heading}</strong><p style="margin:4px 0 0 0;">${b.detail}</p></div>`).join("");
    }

    html += `<div style="margin-top:10px;"><button class="btn btn-sm btn-primary" onclick="R7Specialized.completeModule('${m.id}','${m.mode}')">Mark Completed & Sync</button></div></div>`;
    runner.innerHTML = html;
  }

  async function restoreSession() {
    const saved = JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
    if (!saved) return;
    await loadMode(saved.mode);
    openModule(saved.id, saved.stepIdx || 0);
  }

  function completeModule(id, mode) {
    localStorage.removeItem(SESSION_KEY);
    queueAttempt({ module_id: id, mode, score: 1, total_steps: 1, responses: { completed: true } });
    alert("Challenge completed and queued for sync!");
  }

  return { renderHub, loadMode, openModule, restoreSession, completeModule, toggleTheme, injectResponsiveAndThemeStyles, initOfflineAndLazyImages };
})();

(() => {
  window.R7Specialized.injectResponsiveAndThemeStyles();
  window.R7Specialized.initOfflineAndLazyImages();
  const mountR7 = () => {
    const shell = document.getElementById("app-shell");
    if (!shell || shell.classList.contains("hidden")) return;
    let root = document.getElementById("r7-specialized-root");
    if (!root) {
      root = document.createElement("div");
      root.id = "r7-specialized-root";
      root.style.cssText = "margin:14px auto 10px auto;max-width:960px;padding:0 14px;";
      const r5 = document.getElementById("r5-ecosystem-root");
      if (r5 && r5.parentNode) r5.parentNode.insertBefore(root, r5);
      else (shell.querySelector("main, .main-content, .content, #view-home") || shell).appendChild(root);
    }
    if (!root.dataset.r7Mounted) {
      root.dataset.r7Mounted = "1";
      window.R7Specialized.renderHub("r7-specialized-root");
    }
  };
  setInterval(mountR7, 800);
  document.addEventListener("DOMContentLoaded", mountR7);
})();
