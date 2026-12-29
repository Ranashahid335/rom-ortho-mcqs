window.ROMDashboardV2 = (() => {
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

  function localDateParams() {
    const d = new Date();
    const yyyy = d.getFullYear();
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const dd = String(d.getDate()).padStart(2, "0");
    return `local_date=${yyyy}-${mm}-${dd}&tz_offset_minutes=${d.getTimezoneOffset()}`;
  }

  function injectStyles() {
    if (document.getElementById("rom-dash-v2-css")) return;
    const st = document.createElement("style");
    st.id = "rom-dash-v2-css";
    st.textContent = `
      .rom-v2-wrap { max-width:960px; margin:12px auto; padding:0 14px; }
      .rom-v2-grid-2 { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; }
      .rom-v2-grid-4 { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; }
      @media (max-width:767px) {
        .rom-v2-grid-2 { grid-template-columns:1fr; }
        .rom-v2-grid-4 { grid-template-columns:repeat(2,minmax(0,1fr)); }
      }
      .rom-v2-card { border-radius:10px; padding:12px 14px; margin-bottom:10px; }
      .rom-v2-kpi { text-align:center; padding:10px 8px; border-radius:8px; border:1px solid rgba(148,163,184,0.28); }
      .rom-v2-kpi .val { font-size:1.3rem; font-weight:700; color:#0f766e; line-height:1.2; }
      .rom-v2-kpi .lbl { font-size:0.76rem; opacity:0.8; margin-top:3px; }
      .rom-v2-bar { height:8px; background:rgba(148,163,184,0.25); border-radius:99px; overflow:hidden; margin:6px 0; }
      .rom-v2-bar > span { display:block; height:100%; background:#0f766e; border-radius:99px; }
      .rom-cat-acc { border:1px solid rgba(148,163,184,0.28); border-radius:8px; margin-bottom:8px; overflow:hidden; }
      .rom-cat-hdr { padding:10px 12px; display:flex; justify-content:space-between; align-items:center; gap:8px; cursor:pointer; }
      .rom-cat-body { padding:8px 12px 12px 12px; border-top:1px solid rgba(148,163,184,0.2); display:none; }
      .rom-cat-acc.open .rom-cat-body { display:block; }
      .rom-weak-pill { font-size:0.72rem; padding:2px 6px; border-radius:99px; background:#fee2e2; color:#991b1b; font-weight:600; }
    `;
    document.head.appendChild(st);
  }

  function navTo(tabName) {
    const btn = Array.from(document.querySelectorAll("button, a, [data-tab], [data-view]")).find(
      el => el.textContent && el.textContent.trim().toLowerCase() === tabName.toLowerCase()
    );
    if (btn) btn.click();
  }

  async function launchPractice(opts = {}) {
    if (typeof window.ROMStartCategoryPractice === "function") {
      window.ROMStartCategoryPractice(opts.categoryId || "", opts.mode || "all");
    }
  }

  async function updateDailyTarget() {
    const val = prompt("Set daily unique MCQ target (5–200):", "20");
    const num = Number(val);
    if (!num || num < 5 || num > 200) return;
    await api("/api/dashboard/daily-target", { method: "POST", body: JSON.stringify({ daily_target: num }) });
    refresh();
  }

  async function refresh() {
    injectStyles();
    const homeHost = document.getElementById("rom-premium-home");
    const statsHost = document.getElementById("rom-premium-stats");
    if (!homeHost && !statsHost) return;
    try {
      const data = await api(`/api/dashboard/summary?${localDateParams()}`);
      window._romDashData = data;
      if (homeHost) renderHome(homeHost, data);
      if (statsHost) renderStats(statsHost, data);
    } catch (e) {
      if (homeHost) homeHost.innerHTML = `<div class="card rom-v2-card" style="color:#dc2626;">Dashboard load error: ${e.message}</div>`;
    }
  }

  function renderHome(host, d) {
    const dt = d.daily_target;
    const cl = d.continue_learning;
    const rev = d.revision_due;
    const dc = d.daily_challenge;

    host.innerHTML = `
      <div class="rom-v2-grid-2">
        <div class="card rom-v2-card">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong>Daily MCQ Study Target</strong>
            <button class="btn btn-sm" onclick="ROMDashboardV2.updateDailyTarget()">Target: ${dt.target}</button>
          </div>
          <div class="rom-v2-bar"><span style="width:${dt.percent}%"></span></div>
          <div style="font-size:0.84rem;display:flex;justify-content:space-between;">
            <span>Completed: <strong>${dt.completed}</strong> unique</span>
            <span>Remaining: <strong>${dt.remaining}</strong></span>
          </div>
        </div>

        <div class="card rom-v2-card">
          <strong>Continue Learning</strong>
          <p style="font-size:0.85rem;margin:6px 0;">
            ${cl.in_progress_attempt_id
              ? `Unfinished ${cl.in_progress_mode}: <strong>${cl.in_progress_title}</strong>`
              : cl.last_category_name
                ? `Last studied: <strong>${cl.last_category_name}</strong>`
                : "Ready to start your next Orthopaedic practice block."}
          </p>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            ${cl.in_progress_attempt_id
              ? `<button class="btn btn-sm btn-primary" onclick="ROMDashboardV2.navTo('${cl.in_progress_mode === "mock" ? "Exam" : "Practice"}')">Resume Session</button>`
              : `<button class="btn btn-sm btn-primary" onclick="ROMDashboardV2.launchPractice({categoryId:'${cl.last_category_id || ""}'})">Continue Practice</button>`}
            <button class="btn btn-sm" onclick="ROMDashboardV2.navTo('Learn')">Revision Queue (${rev.total})</button>
          </div>
        </div>
      </div>

      <div class="rom-v2-grid-2">
        <div class="card rom-v2-card">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong>Revision Due</strong>
            <button class="btn btn-sm btn-primary" onclick="ROMDashboardV2.launchPractice({mode:'revision'})">Revise Now</button>
          </div>
          <div style="display:flex;gap:12px;margin-top:8px;font-size:0.86rem;">
            <span>Total Due: <strong>${rev.total}</strong></span>
            <span style="color:#dc2626;">Overdue: <strong>${rev.overdue}</strong></span>
            <span>Due Today: <strong>${rev.due_today}</strong></span>
          </div>
        </div>

        ${dc ? `
        <div class="card rom-v2-card">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong>${dc.title}</strong>
            <span style="font-size:0.76rem;padding:2px 8px;border-radius:99px;background:${dc.is_completed ? "#dcfce7" : "#fef3c7"};color:${dc.is_completed ? "#166534" : "#92400e"};">
              ${dc.is_completed ? `Completed (${dc.score}/${dc.question_count})` : `${dc.completed_count}/${dc.question_count} Done`}
            </span>
          </div>
          <div style="font-size:0.82rem;opacity:0.8;margin:4px 0 8px 0;">${dc.question_count} Questions • ${dc.difficulty}</div>
          <button class="btn btn-sm btn-primary" onclick="ROMDashboardV2.launchPractice()">Start Daily Challenge</button>
        </div>` : ""}
      </div>

      <div class="rom-v2-grid-2">
        <div class="card rom-v2-card">
          <strong>Weak Areas (&lt;65% First-Attempt)</strong>
          ${d.weak_areas.length ? d.weak_areas.map(w => `
            <div style="display:flex;justify-content:space-between;align-items:center;padding:5px 0;border-bottom:1px solid rgba(148,163,184,0.18);font-size:0.84rem;">
              <span><strong>${w.topic_name}</strong> (${w.category_name}) — ${w.accuracy}% (${w.incorrect} wrong)</span>
              <button class="btn btn-sm" onclick="ROMDashboardV2.launchPractice({categoryId:'${w.category_id}'})">Practice</button>
            </div>`).join("") : "<p style='font-size:0.84rem;opacity:0.8;margin-top:6px;'>No weak topics flagged yet (minimum 2 attempts per topic).</p>"}
        </div>

        <div class="card rom-v2-card">
          <strong>Personalized Recommendations</strong>
          ${d.recommendations.map(r => `
            <div style="display:flex;justify-content:space-between;align-items:center;padding:5px 0;border-bottom:1px solid rgba(148,163,184,0.18);font-size:0.84rem;">
              <span>${r.label}</span>
              <button class="btn btn-sm btn-primary" onclick="ROMDashboardV2.runRec('${r.action}','${r.category_id || ""}')">Go</button>
            </div>`).join("")}
        </div>
      </div>

      <div class="rom-v2-grid-2">
        <div class="card rom-v2-card">
          <strong>Recent Examination Results</strong>
          ${d.recent_exams.length ? d.recent_exams.map(e => `
            <div style="display:flex;justify-content:space-between;align-items:center;padding:5px 0;border-bottom:1px solid rgba(148,163,184,0.18);font-size:0.83rem;">
              <div><strong>${e.title}</strong> (${e.total_questions} Qs)<br><span style="opacity:0.75;">${e.date ? new Date(e.date).toLocaleDateString() : ""} • ${e.status}</span></div>
              <div style="text-align:right;"><strong>${e.percentage}%</strong><br><button class="btn btn-sm" onclick="ROMDashboardV2.navTo('Exam')">Review</button></div>
            </div>`).join("") : "<p style='font-size:0.84rem;opacity:0.8;margin-top:6px;'>No completed examinations yet.</p>"}
        </div>

        <div class="card rom-v2-card">
          <strong>Recently Attempted MCQs</strong>
          ${d.recent_mcqs.length ? d.recent_mcqs.map(m => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:5px 0;border-bottom:1px solid rgba(148,163,184,0.18);font-size:0.82rem;">
              <div>
                <span>${m.is_correct ? "✅" : "❌"} ${m.question_preview}...</span><br>
                <span style="opacity:0.75;">${m.category_name} • ${m.is_first_attempt ? "1st Attempt" : "Repeat"}</span>
              </div>
              <button class="btn btn-sm" onclick="ROMDashboardV2.navTo('Bank')">Explain</button>
            </div>`).join("") : "<p style='font-size:0.84rem;opacity:0.8;margin-top:6px;'>No MCQs attempted yet.</p>"}
        </div>
      </div>

      <div class="card rom-v2-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <strong>Orthopaedic Categories &amp; Topic Hierarchy</strong>
          <span style="font-size:0.8rem;opacity:0.75;">Tap a category to expand topics</span>
        </div>
        ${d.category_hierarchy.map(c => `
          <div class="rom-cat-acc" id="rom-cat-${c.category_id}">
            <div class="rom-cat-hdr" onclick="this.parentElement.classList.toggle('open')">
              <div>
                <strong>${c.category_name}</strong>
                <div style="font-size:0.78rem;opacity:0.8;">Total: ${c.total_mcqs} | Attempted: ${c.attempted_mcqs} | Unattempted: ${c.unattempted_mcqs} | 1st-Attempt Acc: <strong>${c.first_accuracy}%</strong></div>
              </div>
              <div style="display:flex;gap:6px;align-items:center;">
                <span style="font-size:0.8rem;font-weight:600;color:#0f766e;">${c.progress_percent}%</span>
                <button class="btn btn-sm btn-primary" onclick="event.stopPropagation();ROMDashboardV2.launchPractice({categoryId:'${c.category_id}',categoryName:'${c.category_name.replace(/'/g, "\\'")}'})">Practice</button>
              </div>
            </div>
            <div class="rom-cat-body">
              ${c.topics.map(t => `
                <div style="padding:6px 0;border-bottom:1px dashed rgba(148,163,184,0.25);">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                    <div>
                      <strong>${t.topic_name}</strong> ${t.is_weak ? `<span class="rom-weak-pill">Weak Topic</span>` : ""}
                      <div style="font-size:0.76rem;opacity:0.8;">${t.attempted_mcqs}/${t.total_mcqs} attempted (${t.progress_percent}%) • 1st-Attempt Acc: ${t.first_accuracy}%</div>
                    </div>
                    <button class="btn btn-sm" onclick="ROMDashboardV2.launchPractice({categoryId:'${c.category_id}',categoryName:'${c.category_name.replace(/'/g, "\\'")}'})">Practice Topic</button>
                  </div>
                  ${t.subtopics.length > 1 ? `<div style="margin-left:12px;margin-top:4px;font-size:0.75rem;opacity:0.85;">
                    ${t.subtopics.map(s => `<div>• ${s.subtopic_name}: ${s.attempted_mcqs}/${s.total_mcqs} (${s.first_accuracy}% 1st acc)</div>`).join("")}
                  </div>` : ""}
                </div>`).join("") || "<div style='font-size:0.82rem;opacity:0.75;'>No MCQs categorized here yet.</div>"}
            </div>
          </div>`).join("")}
      </div>`;
  }

  function renderStats(host, d) {
    const s = d.statistics;
    const cards = [
      ["Total MCQs Attempted", s.total_attempts],
      ["Unique MCQs Attempted", s.unique_mcqs_attempted],
      ["First-Attempt Accuracy", `${s.first_attempt_accuracy}%`],
      ["Overall Accuracy", `${s.overall_accuracy}%`],
      ["Mock Exams Completed", s.mock_exams_completed],
      ["Average Exam Score", `${s.average_exam_score}%`],
      ["Saved Bookmarks", s.saved_bookmarks],
      ["Revision Questions Due", s.revision_questions_due],
    ];
    host.innerHTML = `
      <div class="card rom-v2-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <strong>Personal Performance Overview (Real User Records)</strong>
          <button class="btn btn-sm" onclick="ROMDashboardV2.refresh()">Refresh</button>
        </div>
        <div class="rom-v2-grid-4">
          ${cards.map(([lbl, val]) => `<div class="rom-v2-kpi"><div class="val">${val}</div><div class="lbl">${lbl}</div></div>`).join("")}
        </div>
      </div>`;
  }

  function runRec(action, cid) {
    if (action === "practice_category") launchPractice({ categoryId: cid });
    else if (action === "practice_incorrect") launchPractice({ mode: "incorrect" });
    else if (action === "open_learn") navTo("Learn");
    else if (action === "open_exam") navTo("Exam");
    else navTo("Practice");
  }

  return { refresh, updateDailyTarget, navTo, launchPractice, runRec };
})();

(function() {
  function mountAll() {
    try {
      var shell = document.getElementById("app-shell");
      if (!shell || shell.classList.contains("hidden")) return;

      // Find the inner scrollable content container inside #app-shell (NOT #app-shell itself)
      var homePanel = document.getElementById("view-home") || document.getElementById("tab-home");
      if (!homePanel) {
        var catHeading = Array.from(shell.querySelectorAll("h1,h2,h3,strong")).find(function(h) {
          return /Orthopaedic Categories/i.test(h.textContent || "");
        });
        if (catHeading) homePanel = catHeading.closest("section, .view, .tab-pane, main, div");
      }
      if (!homePanel || homePanel === shell) return;

      // Hide the duplicate flat category grid so only our unified expandable Category->Topic tree shows
      Array.from(homePanel.children).forEach(function(ch) {
        if (ch.id !== "rom-premium-home" && /Orthopaedic Categories/i.test(ch.textContent || "") && !/Welcome back/i.test(ch.textContent || "")) {
          ch.style.display = "none";
        }
      });

      // Hide duplicate flat category grid (#category-grid / .category-grid)
      ["category-grid", "categories-grid", "home-categories"].forEach(function(cid) {
        var g = document.getElementById(cid);
        if (g) g.style.display = "none";
      });
      homePanel.querySelectorAll(".category-grid, .categories-list").forEach(function(g) {
        if (!g.closest("#rom-premium-home")) g.style.display = "none";
      });
      homePanel.querySelectorAll("div, section").forEach(function(el) {
        if (!el.closest("#rom-premium-home") && el.children.length >= 2 && /\d+\s+MCQs/i.test(el.textContent || "") && /\d+\s+practiced/i.test(el.textContent || "") && !/Welcome back/i.test(el.textContent || "")) {
          el.style.display = "none";
        }
      });
      if (!document.getElementById("rom-premium-home")) {
        var div = document.createElement("div");
        div.id = "rom-premium-home";
        div.className = "rom-v2-wrap";
        div.style.cssText = "display:block;width:100%;max-width:960px;margin:14px auto;padding:0;box-sizing:border-box;";
        homePanel.appendChild(div);
        window.ROMDashboardV2.refresh();
      }

      // Move R7, R5, R8 out of #app-shell flex row and stack them vertically inside homePanel
      ["r7-specialized-root", "r5-ecosystem-root", "r8-admin-root"].forEach(function(id) {
        var el = document.getElementById(id);
        if (el && el.parentElement === shell) {
          el.style.cssText = "display:block;width:100%;max-width:960px;margin:14px auto;padding:0;box-sizing:border-box;";
          homePanel.appendChild(el);
        }
      });

      var stats = document.getElementById("view-stats");
      if (stats && !document.getElementById("rom-premium-stats")) {
        var sdiv = document.createElement("div");
        sdiv.id = "rom-premium-stats";
        sdiv.className = "rom-v2-wrap";
        sdiv.style.cssText = "display:block;width:100%;max-width:960px;margin:0 auto 12px auto;padding:0;box-sizing:border-box;";
        stats.prepend(sdiv);
        window.ROMDashboardV2.refresh();
      }
    } catch (err) {
      console.error("ROMDashboardV2 mount error:", err);
    }
  }
  setInterval(mountAll, 500);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mountAll);
  else mountAll();
})();


  // Keep Home-only dashboard & modules hidden whenever Practice, Exam, Bank, Learn, or Stats is active
  setInterval(function() {
    var homeView = document.getElementById("view-home");
    var activeNav = document.querySelector(".nav-item.active, .bottom-nav .active, [data-nav].active");
    var isHome = homeView ? !homeView.classList.contains("hidden") : (!activeNav || /home|overview/i.test(activeNav.textContent || ""));
    ["rom-premium-home", "rom-inc2-root", "r7-specialized-root", "r5-ecosystem-root", "r8-admin-root"].forEach(function(id) {
      var el = document.getElementById(id);
      if (el) el.style.display = isHome ? "block" : "none";
    });

    document.querySelectorAll("p, span, div").forEach(function(el) {
      if (el.children.length === 0 && /Click any specialty to launch Practice Mode/i.test((el.textContent || "").trim())) {
        el.style.display = "none";
      }
    });

  }, 250);


  // Single clean collapsible toggle on the "Filter Categories" <label> only (no stray bottom button)
  setInterval(function() {
    document.querySelectorAll("#app-shell label").forEach(function(lbl) {
      if (lbl.dataset.romCatFilterInit || lbl.querySelector("button")) return;
      if (/Filter Categories/i.test((lbl.textContent || "").trim())) {
        var row = lbl.parentElement;
        var pillsWrap = row && row.nextElementSibling;
        if (row && pillsWrap && pillsWrap.querySelectorAll("button").length >= 3) {
          lbl.dataset.romCatFilterInit = "1";
          pillsWrap.style.display = "none";
          var toggleBtn = document.createElement("button");
          toggleBtn.type = "button";
          toggleBtn.className = "btn btn-sm";
          toggleBtn.style.cssText = "margin-left:8px;padding:2px 8px;font-weight:700;";
          toggleBtn.textContent = "▼";
          toggleBtn.onclick = function(e) {
            e.preventDefault();
            var open = pillsWrap.style.display !== "none";
            pillsWrap.style.display = open ? "none" : "flex";
            toggleBtn.textContent = open ? "▼" : "▲";
          };
          row.appendChild(toggleBtn);
        }
      }
    });
  }, 300);

  // Collapse all Home screen cards to heading-only accordions by default
  function collapseHomeCards() {
    var containers = ["rom-premium-home", "rom-inc2-root", "r7-specialized-root", "r5-ecosystem-root", "r8-admin-root"];
    containers.forEach(function(cid) {
      var root = document.getElementById(cid);
      if (!root) return;
      root.querySelectorAll(".card").forEach(function(card) {
        if (card.dataset.romAccordionDone || card.closest(".rom-v2-acc-body")) return;
        // Skip inner sub-cards inside a card that is already an accordion
        if (card.parentElement && card.parentElement.closest(".card")) return;

        var titleEl = card.querySelector("strong, h4, h5, h6");
        if (!titleEl) return;
        var titleText = (titleEl.textContent || "").trim();
        if (!titleText) return;

        card.dataset.romAccordionDone = "1";

        // Wrap existing card children into a collapsible body
        var bodyWrap = document.createElement("div");
        bodyWrap.className = "rom-v2-acc-body";
        bodyWrap.style.cssText = "display:none;margin-top:10px;padding-top:8px;border-top:1px solid rgba(148,163,184,0.22);";
        while (card.firstChild) {
          bodyWrap.appendChild(card.firstChild);
        }

        // Create clean heading-only toggle bar
        var hdr = document.createElement("div");
        hdr.style.cssText = "display:flex;justify-content:space-between;align-items:center;cursor:pointer;padding:2px 0;user-select:none;";
        var lbl = document.createElement("strong");
        lbl.style.fontSize = "0.96rem";
        lbl.textContent = titleText;
        var arrow = document.createElement("span");
        arrow.style.cssText = "font-size:0.9rem;font-weight:700;padding:2px 6px;opacity:0.85;";
        arrow.textContent = "▼";

        hdr.appendChild(lbl);
        hdr.appendChild(arrow);
        hdr.onclick = function() {
          var isOpen = bodyWrap.style.display !== "none";
          bodyWrap.style.display = isOpen ? "none" : "block";
          arrow.textContent = isOpen ? "▼" : "▲";
        };

        card.appendChild(hdr);
        card.appendChild(bodyWrap);
      });
    });
  }
  setInterval(collapseHomeCards, 350);


  // Hide the original flat category cards (BSC, SHL, HND...) so categories never appear twice on Home
  setInterval(function() {
    document.querySelectorAll("#app-shell .card, #app-shell article, #app-shell div").forEach(function(el) {
      if (el.closest("#rom-premium-home") || el.querySelector("#rom-premium-home")) return;
      var txt = (el.textContent || "").trim();
      if (/\b(BSC|SHL|HND|HIP|KNE|FNA|SPN|PED|TRM|ONC|SPT|INF|MET|JNT|RHB)\b/.test(txt) && /\b\d+\s+MCQs\b/.test(txt) && /\b\d+\s+practiced\b/.test(txt) && !/Welcome back/.test(txt)) {
        el.style.display = "none";
      }
    });
  }, 250);


  setInterval(function() {
    document.querySelectorAll("#app-shell *").forEach(function(el) {
      if (el.closest("#rom-premium-home") || el.querySelector("#rom-premium-home")) return;
      if (el.children.length >= 2 && el.children.length <= 6) {
        var t = el.textContent || "";
        if (/\b\d+\s+MCQs\b/.test(t) && /\b\d+\s+practiced\b/.test(t) && t.length < 320) {
          el.style.setProperty("display", "none", "important");
        }
      }
    });
  }, 200);


  setInterval(function() {
    document.querySelectorAll("#app-shell .progress-fill").forEach(function(pf) {
      if (pf.closest("#rom-premium-home")) return;
      var card = pf.closest("div[class]");
      if (card && card.parentElement) {
        card.parentElement.style.setProperty("display", "none", "important");
      }
    });
  }, 200);


  var _wasHome = true;
  setInterval(function() {
    var topTitle = (document.querySelector("header h1, .topbar h1, .page-title, #page-title")?.textContent || "").trim();
    var activeNav = document.querySelector(".bottom-nav .active, nav .active, [aria-current='page']");
    var navTxt = (activeNav ? activeNav.textContent : topTitle).trim();
    var isHome = /home|overview/i.test(navTxt) && !/practice|exam|bank|learn|stats/i.test(topTitle);
    if (isHome && !_wasHome && window.ROMDashboardV2) {
      window.ROMDashboardV2.refresh();
    }
    _wasHome = isHome;
  }, 400);


  setInterval(function() {
    var p = window.location.pathname || "/";
    var inSession = !!Array.from(document.querySelectorAll("button")).find(function(b) {
      return /End Session/i.test(b.textContent || "") && b.offsetParent !== null;
    });
    var isHome = (p === "/" || p === "/index.html") && !inSession;
    ["rom-premium-home", "rom-inc2-root", "r7-specialized-root", "r5-ecosystem-root", "r8-admin-root"].forEach(function(id) {
      var el = document.getElementById(id);
      if (el) el.style.display = isHome ? "block" : "none";
    });
  }, 200);


  window.__ROM_PRACTICE_ITEMS = [];
  (function() {
    var origFetch = window.fetch;
    window.fetch = async function(input, init) {
      var res = await origFetch.apply(this, arguments);
      try {
        var url = typeof input === "string" ? input : (input && input.url) || "";
        if (url.includes("/api/mcqs/practice")) {
          var clone = res.clone();
          clone.json().then(function(data) {
            if (data && Array.isArray(data.items)) {
              window.__ROM_PRACTICE_ITEMS = data.items;
            }
          }).catch(function() {});
        }
      } catch (e) {}
      return res;
    };
  })();

  window.ROMQueueRevision = async function(btn) {
    try {
      var items = window.__ROM_PRACTICE_ITEMS || [];
      var idx = 0;
      var counterEl = Array.from(document.querySelectorAll("*")).find(function(el) {
        return el.children.length === 0 && /^Question\s+\d+\s*\/\s*\d+$/i.test((el.textContent || "").trim());
      });
      if (counterEl) {
        var m = (counterEl.textContent || "").match(/Question\s+(\d+)/i);
        if (m) idx = Math.max(0, parseInt(m[1], 10) - 1);
      }
      var mcqId = (items[idx] && items[idx].id) || (items[0] && items[0].id) || "";
      if (!mcqId) return alert("No active MCQ found—please start a Practice session first.");
      var tok = localStorage.getItem("token") || localStorage.getItem("access_token") || "";
      var resp = await fetch(`/api/dashboard/revision-queue/${encodeURIComponent(mcqId)}`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...(tok ? { Authorization: `Bearer ${tok}` } : {}) }
      });
      if (!resp.ok) throw new Error(await resp.text());
      if (btn) {
        btn.textContent = "✓ Added to Revision";
        btn.style.background = "#dcfce7";
        btn.style.color = "#166534";
      }
      if (window.ROMDashboardV2) window.ROMDashboardV2.refresh();
    } catch (e) {
      alert("Could not save to Revision: " + e.message);
    }
  };

  setInterval(function() {
    var p = window.location.pathname || "/";
    var inSession = !!Array.from(document.querySelectorAll("button")).find(function(b) {
      return /End Session/i.test(b.textContent || "") && b.offsetParent !== null;
    });
    var isHome = (p === "/" || p === "/index.html") && !inSession;
    ["rom-premium-home", "rom-inc2-root", "r7-specialized-root", "r5-ecosystem-root", "r8-admin-root"].forEach(function(id) {
      var el = document.getElementById(id);
      if (el) el.style.display = isHome ? "block" : "none";
    });

    document.querySelectorAll("button").forEach(function(b) {
      if (/^Bookmarked Only$/i.test((b.textContent || "").trim()) && b.parentElement) {
        var wrap = b.parentElement;
        var rp = wrap.querySelector(".rom-rev-mode-pill");
        if (!rp) {
          rp = document.createElement("button");
          rp.type = "button";
          rp.className = "chip rom-rev-mode-pill";
          rp.textContent = "Revision Due";
          rp.onclick = function(e) {
            e.preventDefault();
            e.stopPropagation();
            wrap.querySelectorAll("button").forEach(function(x) { x.classList.remove("active"); });
            rp.classList.add("active");
            if (typeof window.ROMStartCategoryPractice === "function") {
              window.ROMStartCategoryPractice("", "revision");
            }
          };
          b.insertAdjacentElement("afterend", rp);
        }
        // Keep Revision Due deselected whenever any sibling mode pill is active
        var anySibActive = Array.from(wrap.querySelectorAll("button")).some(function(x) {
          return x !== rp && x.classList.contains("active");
        });
        if (anySibActive) rp.classList.remove("active");
      }
    });

    document.querySelectorAll("button").forEach(function(b) {
      if (b.closest("#p-mode-chips") || b.classList.contains("chip")) return;
      var txt = (b.textContent || "").trim();
      if ((/^☆\s*Bookmark$/i.test(txt) || /^★\s*Bookmarked$/i.test(txt)) &&
          b.parentElement && !b.parentElement.querySelector(".rom-rev-btn")) {
        var rb = document.createElement("button");
        rb.type = "button";
        rb.className = b.className + " rom-rev-btn";
        rb.style.marginLeft = "8px";
        rb.textContent = "↻ Add to Revision";
        rb.onclick = function(e) { e.stopPropagation(); window.ROMQueueRevision(rb); };
        b.insertAdjacentElement("afterend", rb);
      }
    });
  }, 250);
