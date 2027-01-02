/* ==========================================================================
   ROM – RANA'S Ortho MCQs — Single-Page Application Logic
   ========================================================================== */

(() => {
  "use strict";

  const ROLE_LABELS = {
    super_admin: "Super Admin",
    authorized_editor: "Authorized Editor",
    reader: "Reader",
  };

  const ROUTE_TITLES = {
    "/": "Overview",
    "/practice": "Practice Mode",
    "/exam": "Mock Exam",
    "/bank": "MCQ Bank",
    "/upload": "PDF / OCR Import",
    "/sources": "Sources & References",
    "/analytics": "Analytics & History",
    "/admin": "Admin & RBAC",
  };
  const HOME_ONLY_SECTION_IDS = [
    "rom-premium-home",
    "rom-inc2-root",
    "r7-specialized-root",
    "r5-ecosystem-root",
    "r8-admin-root",
  ];

  const state = {
    user: null,
    categories: [],
    topics: [],
    sources: [],
    route: "/",
    dbHealthy: true,
    deferredInstallPrompt: null,
    // Practice session
    practice: {
      active: false,
      items: [],
      idx: 0,
      answers: {}, // mcq_id -> { selected, is_correct }
      config: {
        category_ids: [],
        source_id: "",
        source_section_id: "",
        difficulty: "",
        count: 10,
        mode: "all",
      },
    },
    // Mock exam session
    exam: {
      active: false,
      attemptId: null,
      title: "",
      mode: "mock",
      examType: "full_mock",
      questions: [],
      index: 0,
      remainingSec: 0,
      elapsedSec: 0,
      timerHandle: null,
      submitting: false,
      startedAt: null,
      result: null,
      config: {
        exam_type: "full_mock",
        title: "",
        category_ids: [],
        topics: [],
        question_count: 20,
        duration_minutes: 30,
        difficulty: "",
        negative_marking_enabled: false,
        negative_marking_value: 0.25,
        include_attempted: true,
      },
    },
    // Bank filters
    bank: {
      page: 1,
      category_id: "",
      difficulty: "",
      topic_id: "",
      subtopic: "",
      reference_search: "",
      exam_source: "",
      exam_year: "",
      publication_status: "",
      sort_by: "date",
      sort_order: "desc",
      status: "",
      search: "",
      bookmarked_only: false,
    },
    // PDF staging
    pdfStaging: null,
  };
  let pendingRouteNavigation = null;

  function updateHomeOnlySectionVisibility() {
    const hasActiveQuestion =
      state.practice.active &&
      state.practice.idx >= 0 &&
      state.practice.idx < state.practice.items.length;
    const showHomeSections = state.route === "/" && !hasActiveQuestion;
    HOME_ONLY_SECTION_IDS.forEach((id) => {
      const section = document.getElementById(id);
      if (section) section.classList.toggle("hidden", !showHomeSections);
    });
  }

  // ---------- Utilities ----------

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function sourceSectionCategoryCode(name) {
    const key = String(name || "").toLowerCase().replace(/&/g, " and ").replace(/[^a-z0-9]+/g, " ").trim();
    return ({
      trauma: "TRM",
      spine: "SPN",
      "shoulder and elbow": "SHL",
      "knee and sports": "KNE",
      pediatrics: "PED",
      paediatrics: "PED",
      recon: "JNT",
      hand: "HND",
      "hand and wrist": "HND",
      "foot and ankle": "FNA",
      pathology: "ONC",
      oncology: "ONC",
      "basic science": "BSC",
      anatomy: "BSC",
      "total joint preservation and arthroplasty": "JNT",
      "sports medicine": "SPT",
    })[key] || "";
  }

  function sourceSectionCategory(name) {
    const categoryCode = sourceSectionCategoryCode(name);
    const candidates = categoryCode === "JNT" ? ["JNT", "ARP"] : [categoryCode];
    return candidates
      .map((code) => state.categories.find((category) => category.short_code === code))
      .find(Boolean);
  }

  function clinicalImage(url, label, zoom = true) {
    if (!url || !/^https?:\/\//i.test(url)) return "";
    return `<figure class="clinical-image-wrap"><img class="clinical-image" src="${esc(url)}" alt="${esc(label)}" ${zoom ? "data-image-zoom" : ""} /></figure>`;
  }

  function imageControl(field, label, url) {
    return `
      <div class="field image-control" data-image-control="${field}" data-image-url="${esc(url || "")}">
        <label>${label}</label>
        <input type="file" accept="image/png,image/jpeg,image/webp" data-image-input />
        <div class="image-control-preview">
          ${url ? `${clinicalImage(url, label, false)}<button type="button" class="btn btn-secondary btn-sm" data-image-remove>Remove image</button>` : ""}
        </div>
      </div>`;
  }

  function bindImageControls(root) {
    $$("[data-image-input]", root).forEach((input) =>
      input.addEventListener("change", async () => {
        const file = input.files?.[0];
        if (!file) return;
        const control = input.closest("[data-image-control]");
        const formData = new FormData();
        formData.append("file", file);
        input.disabled = true;
        try {
          const result = await api("/api/mcqs/upload-image", { method: "POST", body: formData });
          control.dataset.imageUrl = result.url;
          $(".image-control-preview", control).innerHTML =
            `${clinicalImage(result.url, $("label", control).textContent, false)}<button type="button" class="btn btn-secondary btn-sm" data-image-remove>Remove image</button>`;
          toast("Image uploaded.", "success");
        } catch (err) {
          toast(err.message, "error");
        } finally {
          input.disabled = false;
          input.value = "";
        }
      })
    );
    $$("[data-image-remove]", root).forEach((button) =>
      button.addEventListener("click", () => {
        const control = button.closest("[data-image-control]");
        control.dataset.imageUrl = "";
        $(".image-control-preview", control).innerHTML = "";
      })
    );
  }

  function isEditorOrAdmin() {
    return state.user && (state.user.role === "super_admin" || state.user.role === "authorized_editor");
  }
  function isSuperAdmin() {
    return state.user && state.user.role === "super_admin";
  }

  function formatTime(sec) {
    const s = Math.max(0, Math.floor(sec));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = s % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${pad(h)}:${pad(m)}:${pad(r)}` : `${pad(m)}:${pad(r)}`;
  }

  function formatDate(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
      });
    } catch {
      return iso;
    }
  }

  function toast(msg, type = "info") {
    const wrap = $("#toast-container");
    const el = document.createElement("div");
    el.className = `toast ${type === "success" ? "toast-success" : type === "error" ? "toast-error" : ""}`;
    el.textContent = msg;
    wrap.appendChild(el);
    setTimeout(() => el.remove(), 3600);
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (opts.body && !(opts.body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
      opts.body = typeof opts.body === "string" ? opts.body : JSON.stringify(opts.body);
    }
    const res = await fetch(path, Object.assign({ credentials: "include" }, opts, { headers }));
    let data = null;
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      data = await res.json();
    } else if (!res.ok) {
      data = { detail: await res.text() };
    }
    if (!res.ok) {
      const detail = data && (data.detail || data.message);
      let msg = detail;
      if (detail && typeof detail === "object" && detail.message) {
        msg = detail.message;
        if (detail.existing_mcq) {
          const existing = detail.existing_mcq;
          msg += ` (ID: ${existing.id}; category: ${existing.category_name || existing.category_id})`;
        }
      }
      const errorMessage =
        typeof msg === "string" ? msg : msg ? JSON.stringify(msg) : `Request failed (${res.status})`;
      throw new Error(errorMessage);
    }
    return data;
  }

  // ---------- Modal ----------

  function openModal(title, htmlContent) {
    $("#modal-title").textContent = title;
    $("#modal-body").innerHTML = htmlContent;
    $("#modal-backdrop").classList.remove("hidden");
  }
  function closeModal() {
    $("#modal-backdrop").classList.add("hidden");
    $("#modal-body").innerHTML = "";
  }

  // ---------- Theme & PWA ----------

  function initTheme() {
    const saved = localStorage.getItem("rom_theme") || "light";
    document.documentElement.setAttribute("data-theme", saved);
    updateThemeIcon(saved);
  }
  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("rom_theme", next);
    updateThemeIcon(next);
  }
  function updateThemeIcon(theme) {
    const svg = $("#theme-icon");
    if (!svg) return;
    svg.innerHTML =
      theme === "dark"
        ? '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/>'
        : '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79Z"/>';
  }

  function initPWA() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      state.deferredInstallPrompt = e;
      const b1 = $("#install-pwa-btn");
      const b2 = $("#install-pwa-auth-btn");
      if (b1) b1.classList.remove("hidden");
      if (b2) b2.style.display = "inline-block";
    });
    const doInstall = async () => {
      if (!state.deferredInstallPrompt) return;
      state.deferredInstallPrompt.prompt();
      await state.deferredInstallPrompt.userChoice;
      state.deferredInstallPrompt = null;
      $("#install-pwa-btn")?.classList.add("hidden");
      const b2 = $("#install-pwa-auth-btn");
      if (b2) b2.style.display = "none";
    };
    $("#install-pwa-btn")?.addEventListener("click", doInstall);
    $("#install-pwa-auth-btn")?.addEventListener("click", doInstall);
  }

  // ---------- Health & Auth Bootstrap ----------

  async function checkHealth() {
    try {
      const h = await api("/api/health");
      const connected = h.database && h.database.connected;
      state.dbHealthy = connected;

      const authBadge = $("#auth-db-status");
      if (authBadge) {
        authBadge.innerHTML = connected
          ? `<span class="status-dot ok"></span> PostgreSQL Connected`
          : `<span class="status-dot err"></span> PostgreSQL Disconnected`;
      }
      const warnBanner = $("#db-warning-banner");
      if (warnBanner) {
        if (!connected) {
          warnBanner.textContent = `Database unavailable: ${h.database?.error || "Set DATABASE_URL to your PostgreSQL/Supabase connection string."}`;
          warnBanner.classList.remove("hidden");
        } else {
          warnBanner.classList.add("hidden");
        }
      }
      const pill = $("#db-pill");
      if (pill) {
        pill.textContent = connected ? "PostgreSQL" : "DB Offline";
        pill.classList.toggle("degraded", !connected);
      }
      return connected;
    } catch {
      return false;
    }
  }

  function showAuthScreen(defaultTab = "login") {
    $("#app-shell").classList.add("hidden");
    $("#auth-screen").classList.remove("hidden");
    switchAuthTab(defaultTab);
  }

  function switchAuthTab(tab) {
    $$(".auth-tab").forEach((b) => b.classList.toggle("active", b.dataset.authTab === tab));
    $("#form-login").classList.toggle("hidden", tab !== "login");
    $("#form-register").classList.toggle("hidden", tab !== "register");
    $("#form-setup").classList.toggle("hidden", tab !== "setup");
  }

  async function checkSetupStatus() {
    try {
      const s = await api("/api/auth/setup-status");
      const setupTab = $("#tab-setup");
      if (s.needs_super_admin_setup) {
        setupTab.classList.remove("hidden");
        switchAuthTab("setup");
      } else {
        setupTab.classList.add("hidden");
      }
    } catch {
      // ignore if DB unreachable yet
    }
  }

  function applyUserChrome() {
    const u = state.user;
    if (!u) return;
    $("#sidebar-user-name").textContent = u.full_name;
    $("#sidebar-user-role").textContent = ROLE_LABELS[u.role] || u.role;
    $("#user-avatar").textContent = (u.full_name || "R").trim().charAt(0).toUpperCase();

    $$(".role-editor-only").forEach((el) => el.classList.toggle("hidden", !isEditorOrAdmin()));
    $$(".role-admin-only").forEach((el) => el.classList.toggle("hidden", !isSuperAdmin()));
  }

  async function loadCategories() {
    state.categories = await api("/api/categories");
  }

  async function loadSources() {
    state.sources = await api("/api/sources");
    return state.sources;
  }

  async function enterApp(initialRoute) {
    applyUserChrome();
    $("#auth-screen").classList.add("hidden");
    $("#app-shell").classList.remove("hidden");
    try {
      await loadCategories();
    } catch (err) {
      toast(err.message, "error");
    }
    const target = ROUTE_TITLES[initialRoute] ? initialRoute : "/";
    if (target === "/") {
      window.history.replaceState({ romRoute: "/" }, "", "/");
    } else {
      window.history.replaceState({ romRoute: "/" }, "", "/");
      window.history.pushState({ romRoute: target, romTopLevel: true }, "", target);
    }
    navigate(target, false);
  }

  async function handleLogout() {
    stopExamTimer();
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    state.user = null;
    state.practice.active = false;
    state.exam.active = false;
    state.exam.result = null;
    window.history.replaceState({}, "", "/login");
    showAuthScreen("login");
    toast("Signed out.");
  }

  // ---------- Routing ----------

  function closeRouteSession(route) {
    if (route === "/practice") state.practice.active = false;
    if (route === "/exam") {
      stopExamTimer();
      state.exam.active = false;
      state.exam.result = null;
    }
  }

  function pushSubsessionHistory(route, sessionType) {
    if (window.history.state?.romSubsession === sessionType) return;
    window.history.pushState(
      { romRoute: route, romTopLevel: true, romSubsession: sessionType },
      "",
      route
    );
  }

  function navigate(route, push = true) {
    if (route === "/learn" || route === "/learning") route = "/sources";
    if ((route === "/upload" && !isEditorOrAdmin()) || (route === "/admin" && !isSuperAdmin())) {
      toast("You do not have permission to access that section.", "error");
      route = "/";
    }
    const previousRoute = state.route;
    if (
      push &&
      previousRoute !== "/" &&
      window.location.pathname !== route &&
      window.history.state?.romSubsession
    ) {
      pendingRouteNavigation = route;
      window.history.go(route === "/" ? -2 : -1);
      return;
    }
    if (previousRoute !== route) closeRouteSession(previousRoute);
    state.route = route;
    if (push && window.location.pathname !== route) {
      const historyState = { romRoute: route, romTopLevel: true };
      if (route === "/") {
        window.history.replaceState(historyState, "", route);
      } else if (previousRoute === "/") {
        window.history.pushState(historyState, "", route);
      } else {
        window.history.replaceState(historyState, "", route);
      }
    }
    $("#topbar-title").textContent = ROUTE_TITLES[route] || "ROM Ortho";
    $$(".nav-item[data-route], .bnav-item[data-route]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.route === route);
    });
    if (route !== "/exam") {
      // keep timer running in background if exam active
    }
    renderCurrentRoute();
    updateHomeOnlySectionVisibility();
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function renderCurrentRoute() {
    switch (state.route) {
      case "/":
        renderOverview();
        break;
      case "/practice":
        renderPractice();
        break;
      case "/exam":
        renderExam();
        break;
      case "/bank":
        renderBank();
        break;
      case "/upload":
        renderUpload();
        break;
      case "/sources":
        renderSources();
        break;
      case "/analytics":
        renderAnalytics();
        break;
      case "/admin":
        renderAdmin();
        break;
      default:
        renderOverview();
    }
  }

  // ---------- View: Overview ----------

  async function renderOverview() {
    const root = $("#view-root");
    root.innerHTML = `<div class="empty-state">Loading orthopaedic overview…</div>`;
    try {
      const [overview, cats] = await Promise.all([api("/api/analytics/overview"), api("/api/categories")]);
      state.categories = cats;

      const firstName = (state.user.full_name || "Doctor").split(" ")[0];
      root.innerHTML = `
        <section class="hero-strip">
          <div>
            <h2>Welcome back, ${esc(firstName)}</h2>
            <p>High-yield revision across ${overview.total_categories} orthopaedic specialties with ${overview.total_published_mcqs} published MCQs ready for Practice and Timed Mock Exams.</p>
          </div>
          <div class="hero-actions">
            <button type="button" class="btn btn-accent" id="hero-practice-btn">Start Practice</button>
            <button type="button" class="btn btn-secondary" id="hero-exam-btn">Timed Mock Exam</button>
            ${isEditorOrAdmin() ? `<button type="button" class="btn btn-secondary" id="hero-upload-btn">Upload PDF / OCR</button>` : ""}
          </div>
        </section>

        <section class="kpi-grid">
          <div class="kpi-card">
            <div class="kpi-label">MCQs Practiced</div>
            <div class="kpi-value">${overview.practiced_count}</div>
            <div class="kpi-sub">Across all categories</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Practice Accuracy</div>
            <div class="kpi-value">${overview.accuracy_percent}%</div>
            <div class="kpi-sub">Overall mastery rate</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Mock Exams Taken</div>
            <div class="kpi-value">${overview.mock_exams_taken}</div>
            <div class="kpi-sub">Avg score: ${overview.avg_exam_score}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Saved Bookmarks</div>
            <div class="kpi-value">${overview.bookmarks_count}</div>
            <div class="kpi-sub">Ready for quick review</div>
          </div>
        </section>

        <div class="section-header">
          <h3>15 Orthopaedic Categories</h3>
        </div>

        <section class="category-grid">
          ${cats
            .map(
              (c) => `
            <button type="button" class="cat-card" data-cat-practice="${c.id}">
              <div class="cat-top">
                <span class="cat-code">${esc(c.short_code)}</span>
                <span class="cat-count">${c.mcq_count} MCQ${c.mcq_count === 1 ? "" : "s"}</span>
              </div>
              <div class="cat-name">${esc(c.name)}</div>
              <div class="cat-desc">${esc(c.description)}</div>
              <div>
                <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:4px;" class="muted">
                  <span>${c.attempted_count} practiced</span>
                  <span>${c.accuracy_percent}%</span>
                </div>
                <div class="progress-track">
                  <div class="progress-fill" style="width:${c.accuracy_percent}%;"></div>
                </div>
              </div>
            </button>`
            )
            .join("")}
        </section>
      `;

      $("#hero-practice-btn").addEventListener("click", () => {
        state.practice.active = false;
        state.practice.config.category_ids = [];
        state.practice.config.mode = "all";
        navigate("/practice");
      });
      $("#hero-exam-btn").addEventListener("click", () => {
        state.exam.active = false;
        state.exam.result = null;
        navigate("/exam");
      });
      $("#hero-upload-btn")?.addEventListener("click", () => navigate("/upload"));

      $$("[data-cat-practice]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.practice.config.category_ids = [Number(btn.dataset.catPractice)];
          state.practice.config.mode = "all";
          state.practice.active = false;
          navigate("/practice");
          startPracticeSession();
        });
      });
    } catch (err) {
      root.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  // ---------- View: Practice Mode ----------

  function renderPractice() {
    if (state.practice.active) {
      renderPracticeRunner();
      return;
    }
    const root = $("#view-root");
    const cfg = state.practice.config;
    root.innerHTML = `
      <div class="card setup-card">
        <div class="section-header">
          <div>
            <h2>Configure Practice Session</h2>
            <p class="muted" style="font-size:13.5px;margin-top:4px;">Instant feedback, detailed explanations, keyboard shortcuts (A–D, Arrow Right).</p>
          </div>
        </div>

        <div class="field">
          <label>Session Mode</label>
          <div class="chip-grid" id="p-mode-chips">
            ${[
              ["all", "All Published MCQs"],
              ["bookmarked", "Bookmarked Only"],
              ["incorrect", "Missed / Incorrect Review"],
              ["revision", "Revision Due"],
            ]
              .map(
                ([val, label]) =>
                  `<button type="button" class="chip ${cfg.mode === val ? "selected" : ""}" data-pmode="${val}" aria-pressed="${cfg.mode === val}">${label}</button>`
              )
              .join("")}
          </div>
        </div>

        <div class="form-grid-2">
          <div class="field">
            <label for="p-count">Question Count</label>
            <select id="p-count">
              ${[5, 10, 15, 20, 30, 50]
                .map((n) => `<option value="${n}" ${cfg.count === n ? "selected" : ""}>${n} Questions</option>`)
                .join("")}
            </select>
          </div>
          <div class="field">
            <label for="p-diff">Difficulty</label>
            <select id="p-diff">
              <option value="">All Difficulties</option>
              <option value="easy" ${cfg.difficulty === "easy" ? "selected" : ""}>Easy</option>
              <option value="medium" ${cfg.difficulty === "medium" ? "selected" : ""}>Medium</option>
              <option value="hard" ${cfg.difficulty === "hard" ? "selected" : ""}>Hard</option>
            </select>
          </div>
        </div>

        <div class="field">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <label>Filter Categories (leave unselected for all 15)</label>
            <button type="button" class="btn-link" id="p-clear-cats">Clear selection</button>
          </div>
          <div class="chip-grid" id="p-cat-chips">
            ${state.categories
              .map(
                (c) =>
                  `<button type="button" class="chip ${cfg.category_ids.includes(c.id) ? "selected" : ""}" data-pcat="${c.id}">${esc(c.short_code)} · ${esc(c.name)}</button>`
              )
              .join("")}
          </div>
        </div>

        <div style="display:flex;justify-content:flex-end;margin-top:10px;">
          <button type="button" class="btn btn-primary btn-lg" id="btn-start-practice">Begin Practice Session</button>
        </div>
      </div>
    `;

    $$("#p-mode-chips .chip").forEach((b) =>
      b.addEventListener("click", () => {
        cfg.mode = b.dataset.pmode;
        renderPractice();
      })
    );
    $$("#p-cat-chips .chip").forEach((b) =>
      b.addEventListener("click", () => {
        const id = Number(b.dataset.pcat);
        if (cfg.category_ids.includes(id)) {
          cfg.category_ids = cfg.category_ids.filter((x) => x !== id);
        } else {
          cfg.category_ids.push(id);
        }
        b.classList.toggle("selected");
      })
    );
    $("#p-clear-cats").addEventListener("click", () => {
      cfg.category_ids = [];
      renderPractice();
    });
    $("#btn-start-practice").addEventListener("click", () => {
      cfg.count = Number($("#p-count").value);
      cfg.difficulty = $("#p-diff").value;
      startPracticeSession();
    });
  }

  window.ROMStartCategoryPractice = function(categoryId, mode) {
    if (typeof navigate === "function") navigate("/practice");
    state.practice.active = false;
    state.practice.config.category_ids = categoryId ? [String(categoryId)] : [];
    if (mode) state.practice.config.mode = mode;
    startPracticeSession();
  };

  async function startPracticeSession() {
    pushSubsessionHistory("/practice", "practice");
    const cfg = state.practice.config;
    const params = new URLSearchParams({ count: String(cfg.count), mode: cfg.mode });
    if (cfg.mode !== "revision" && cfg.category_ids.length) {
      params.set("category_ids", cfg.category_ids.join(","));
    }
    if (cfg.mode !== "revision" && cfg.source_id) params.set("source_id", cfg.source_id);
    if (cfg.mode !== "revision" && cfg.source_section_id) params.set("source_section_id", cfg.source_section_id);
    if (cfg.difficulty) params.set("difficulty", cfg.difficulty);

    try {
      const data = await api(`/api/mcqs/practice-session?${params.toString()}`);
      if (!data.items.length) {
        toast("No MCQs matched your practice filter.", "error");
        state.practice.active = false;
        renderPractice();
        return;
      }
      state.practice.items = data.items;
      state.practice.idx = 0;
      state.practice.answers = {};
      state.practice.active = true;
      updateHomeOnlySectionVisibility();
      renderPracticeRunner();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderPracticeRunner() {
    const root = $("#view-root");
    const p = state.practice;
    if (p.idx >= p.items.length) {
      const total = p.items.length;
      const correct = Object.values(p.answers).filter((a) => a.is_correct).length;
      const pct = total ? Math.round((correct / total) * 100) : 0;
      root.innerHTML = `
        <div class="card setup-card">
          <div class="score-hero">
            <div class="score-ring ${pct >= 60 ? "pass" : "fail"}">
              <strong>${pct}%</strong>
              <span>${correct}/${total}</span>
            </div>
            <div>
              <h2>Practice Session Complete</h2>
              <p class="muted" style="margin-top:6px;">You answered ${correct} out of ${total} questions correctly. Results have been saved to your PostgreSQL mastery profile.</p>
              <div style="display:flex;gap:10px;margin-top:16px;flex-wrap:wrap;">
                <button type="button" class="btn btn-primary" id="p-new-btn">New Practice Set</button>
                <button type="button" class="btn btn-secondary" id="p-review-btn">Review Questions</button>
                <button type="button" class="btn btn-secondary" id="p-home-btn">Back to Overview</button>
              </div>
            </div>
          </div>
        </div>
      `;
      $("#p-new-btn").addEventListener("click", () => {
        p.active = false;
        renderPractice();
      });
      $("#p-review-btn").addEventListener("click", () => {
        p.idx = 0;
        renderPracticeRunner();
      });
      $("#p-home-btn").addEventListener("click", () => navigate("/"));
      return;
    }

    const q = p.items[p.idx];
    const ans = p.answers[q.id];
    const pctDone = Math.round(((p.idx + 1) / p.items.length) * 100);
    const optKeys = Object.keys(q.options || {}).sort();

    root.innerHTML = `
      <div class="runner-single">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:10px;">
          <button type="button" class="btn btn-secondary btn-sm" id="p-exit-btn">← End Session</button>
          <span class="mono muted" style="font-size:13px;">Question ${p.idx + 1} / ${p.items.length}</span>
        </div>
        <div class="progress-track" style="margin-bottom:16px;">
          <div class="progress-fill" style="width:${pctDone}%;"></div>
        </div>

        <article class="question-card">
          <div class="q-meta-bar">
            <div class="q-meta-left">
              <span class="cat-code">${esc(q.category_code)}</span>
              <span class="badge badge-neutral">${esc(q.category_name)}</span>
              <span class="badge badge-${esc(q.difficulty)}">${esc(q.difficulty)}</span>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end;">
              <button type="button" class="btn btn-sm ${q.is_bookmarked ? "btn-accent" : "btn-secondary"}" id="p-bookmark-btn">
                ${q.is_bookmarked ? "★ Saved" : "☆ Bookmark"}
              </button>
              <button type="button" class="btn btn-sm btn-secondary" id="p-revision-btn">
                ${q.in_revision || p.config.mode === "revision" ? "✓ In Revision (Remove)" : "↻ Add to Revision"}
              </button>
            </div>
          </div>

          <div class="q-stem">${esc(q.question_text)}</div>
          ${clinicalImage(q.question_image_url, "Question image: X-ray or clinical photo")}

          <div class="options-list">
            ${optKeys
              .map((key) => {
                let cls = "option-btn";
                if (ans) {
                  if (key === q.correct_option) cls += " correct";
                  else if (key === ans.selected) cls += " wrong";
                }
                return `
                  <button type="button" class="${cls}" data-opt="${esc(key)}" ${ans ? "disabled" : ""}>
                    <span class="opt-letter">${esc(key)}</span>
                    <span>${esc(q.options[key])}</span>
                  </button>`;
              })
              .join("")}
          </div>

          ${
            ans
              ? `
            <div class="explanation-box">
              <strong>${ans.is_correct ? "✓ Correct" : `✗ Incorrect — Correct Answer: ${esc(q.correct_option)}`}</strong>
              <div>${esc(q.explanation || "No additional explanation provided for this question.")}</div>
              ${clinicalImage(q.explanation_image_url, "Explanation image")}
              ${q.reference ? `<div class="explanation-ref">Reference: ${esc(q.reference)}</div>` : ""}
              ${Object.entries(q.option_explanations || {}).filter(([, text]) => text).map(([key, text]) => `<div class="option-rationale"><strong>${esc(key)} rationale:</strong> ${esc(text)}</div>`).join("")}
            </div>
            <div data-ai-mcq="${esc(q.id)}"></div>`
              : ""
          }

          <div class="q-footer">
            <button type="button" class="btn btn-secondary" id="p-prev-btn" ${p.idx === 0 ? "disabled" : ""}>← Previous</button>
            <button type="button" class="btn btn-primary" id="p-next-btn">${p.idx === p.items.length - 1 ? "Finish Summary" : "Next Question →"}</button>
          </div>
        </article>
      </div>
    `;

    $("#p-exit-btn").addEventListener("click", () => {
      window.history.back();
    });
    $("#p-prev-btn").addEventListener("click", () => {
      if (p.idx > 0) {
        p.idx--;
        renderPracticeRunner();
      }
    });
    $("#p-next-btn").addEventListener("click", () => {
      p.idx++;
      renderPracticeRunner();
    });
    $("#p-bookmark-btn").addEventListener("click", async () => {
      try {
        const res = await api(`/api/mcqs/${q.id}/bookmark`, { method: "POST" });
        q.is_bookmarked = res.bookmarked;
        renderPracticeRunner();
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("#p-revision-btn").addEventListener("click", async (event) => {
      const activeMcqId = state.practice.items[state.practice.idx]?.id;
      if (!activeMcqId) {
        toast("Could not identify the active MCQ.", "error");
        return;
      }
      const button = event.currentTarget;
      const removing = q.in_revision || state.practice.config.mode === "revision";
      button.disabled = true;
      try {
        await api(`/api/dashboard/revision-queue/${encodeURIComponent(activeMcqId)}`, {
          method: removing ? "DELETE" : "POST",
        });
        q.in_revision = !removing;
        button.textContent = removing ? "↻ Add to Revision" : "✓ In Revision (Remove)";
        if (window.ROMDashboardV2) await window.ROMDashboardV2.refresh();
      } catch (err) {
        button.disabled = false;
        toast("Could not save to Revision: " + err.message, "error");
        return;
      }
      button.disabled = false;
    });
    $$(".option-btn[data-opt]").forEach((btn) => {
      btn.addEventListener("click", () => choosePracticeOption(btn.dataset.opt));
    });
  }

  async function choosePracticeOption(optKey) {
    const p = state.practice;
    const q = p.items[p.idx];
    if (!q || p.answers[q.id]) return;

    const isCorrect = optKey === q.correct_option;
    p.answers[q.id] = { selected: optKey, is_correct: isCorrect };
    renderPracticeRunner();
    try {
      await api("/api/mcqs/practice-answer", {
        method: "POST",
        body: { mcq_id: q.id, selected_option: optKey },
      });
    } catch (err) {
      toast("Could not save answer: " + err.message, "error");
    }
  }

  // ---------- View: Mock Exam Mode ----------

  function stopExamTimer() {
    if (state.exam.timerHandle) {
      clearInterval(state.exam.timerHandle);
      state.exam.timerHandle = null;
    }
  }

  function startExamTimer() {
    stopExamTimer();
    state.exam.timerHandle = setInterval(() => {
      state.exam.elapsedSec += 1;
      state.exam.remainingSec = Math.max(0, state.exam.remainingSec - 1);
      const timerEl = $("#exam-timer");
      if (timerEl) {
        timerEl.textContent = formatTime(state.exam.remainingSec);
        timerEl.classList.toggle("warn", state.exam.remainingSec <= 300 && state.exam.remainingSec > 60);
        timerEl.classList.toggle("danger", state.exam.remainingSec <= 60);
      }
      if (state.exam.remainingSec <= 0) {
        stopExamTimer();
        toast("Time is up. Your examination is being submitted.", "info");
        submitActiveExam(true);
      }
    }, 1000);
  }

  function loadSavedExamConfig() {
    try {
      const saved = JSON.parse(localStorage.getItem("rom_exam_settings") || "null");
      if (saved && typeof saved === "object") {
        state.exam.config = { ...state.exam.config, ...saved };
        if (!Array.isArray(state.exam.config.category_ids)) state.exam.config.category_ids = [];
        if (!Array.isArray(state.exam.config.topics)) state.exam.config.topics = [];
      }
    } catch {
      localStorage.removeItem("rom_exam_settings");
    }
  }

  function saveExamConfig() {
    localStorage.setItem("rom_exam_settings", JSON.stringify(state.exam.config));
  }

  async function renderExam() {
    if (state.exam.result) {
      renderExamResult(state.exam.result);
      return;
    }
    if (state.exam.active) {
      renderExamRunner();
      return;
    }
    loadSavedExamConfig();
    const cfg = state.exam.config;
    const root = $("#view-root");
    let filters;
    try {
      filters = await api("/api/exams/filters");
    } catch (err) {
      root.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
      return;
    }
    if (state.route !== "/exam" || state.exam.active) return;
    const examModes = [
      ["practice", "Practice mode · instant feedback"],
      ["timed", "Timed examination"],
      ["full_mock", "Full mock examination"],
      ["subject", "Subject-specific"],
      ["topic", "Topic-specific"],
      ["incorrect", "Incorrect MCQs"],
      ["bookmarked", "Bookmarked MCQs"],
      ["random", "Random mixed"],
      ["image_based", "Image-based"],
      ["clinical_case", "Clinical case"],
    ];
    root.innerHTML = `
      <div class="exam-config-layout">
        <section class="card exam-config-card">
          <div class="exam-config-heading">
            <span class="eyebrow">PROFESSIONAL EXAMINATION ENGINE</span>
            <h2>Build your examination</h2>
            <p class="muted">Configure a focused revision session or a formal exam. Formal modes keep answers hidden until submission.</p>
          </div>

          <div class="form-grid-2">
            <div class="field">
              <label for="e-title">Examination name</label>
              <input class="input" id="e-title" maxlength="160" placeholder="e.g. FRCS Trauma Revision" value="${esc(cfg.title)}" />
            </div>
            <div class="field">
              <label for="e-mode">Examination mode</label>
              <select id="e-mode">${examModes
                .map(([value, label]) => `<option value="${value}" ${cfg.exam_type === value ? "selected" : ""}>${label}</option>`)
                .join("")}</select>
            </div>
          </div>

          <div class="form-grid-2">
            <div class="field">
              <label for="e-count">Question count</label>
              <input class="input" id="e-count" type="number" min="1" max="200" value="${cfg.question_count}" />
            </div>
            <div class="field">
              <label for="e-duration">Time limit (minutes)</label>
              <input class="input" id="e-duration" type="number" min="1" max="300" value="${cfg.duration_minutes}" />
            </div>
          </div>

          <div class="form-grid-2">
            <div class="field">
              <label for="e-diff">Difficulty</label>
              <select id="e-diff">
                <option value="">All difficulty levels</option>
                <option value="easy" ${cfg.difficulty === "easy" ? "selected" : ""}>Easy</option>
                <option value="medium" ${cfg.difficulty === "medium" ? "selected" : ""}>Medium</option>
                <option value="hard" ${cfg.difficulty === "hard" ? "selected" : ""}>Hard</option>
              </select>
            </div>
            <div class="field">
              <label for="e-topics">Topics · Ctrl/Cmd-click to select multiple</label>
              <select id="e-topics" multiple size="4">${filters.topics
                .map((topic) => `<option value="${esc(topic)}" ${cfg.topics.includes(topic) ? "selected" : ""}>${esc(topic)}</option>`)
                .join("")}</select>
            </div>
          </div>

          <div class="field">
            <div class="exam-filter-title">
              <label>Subjects <span class="muted">(none selected = mixed subjects)</span></label>
              <button type="button" class="btn-link" id="e-clear-cats">Clear</button>
            </div>
            <div class="chip-grid" id="e-cat-chips">${filters.categories
              .map(
                (category) =>
                  `<button type="button" class="chip ${cfg.category_ids.includes(category.id) ? "selected" : ""}" data-ecat="${category.id}">${esc(category.short_code)} · ${esc(category.name)}</button>`
              )
              .join("")}</div>
          </div>

          <div class="exam-settings-grid">
            <label class="exam-setting">
              <input type="checkbox" id="e-include-attempted" ${cfg.include_attempted ? "checked" : ""} />
              <span><strong>Include previously attempted MCQs</strong><small>Turn off to only use unseen questions.</small></span>
            </label>
            <label class="exam-setting">
              <input type="checkbox" id="e-negative" ${cfg.negative_marking_enabled ? "checked" : ""} />
              <span><strong>Enable negative marking</strong><small>Deduct points for incorrect answers.</small></span>
            </label>
            <div class="field" id="e-negative-value-wrap">
              <label for="e-negative-value">Deduction per incorrect answer</label>
              <select id="e-negative-value">
                ${[0.25, 0.33, 0.5, 1].map((value) => `<option value="${value}" ${Number(cfg.negative_marking_value) === value ? "selected" : ""}>${value} point${value === 1 ? "" : "s"}</option>`).join("")}
              </select>
            </div>
          </div>

          <div class="exam-config-actions">
            <p class="muted">Question sequence and answer choice order are randomized for every attempt.</p>
            <button type="button" class="btn btn-primary btn-lg" id="btn-start-exam">Start examination</button>
          </div>
        </section>
        <aside class="card exam-history-card">
          <span class="eyebrow">YOUR PROGRESS</span>
          <h3>Recent examinations</h3>
          <div id="exam-history-preview" class="exam-history-preview"><span class="muted">Loading history…</span></div>
          <button type="button" class="btn btn-secondary btn-block" id="e-view-history">View full history &amp; analytics</button>
        </aside>
      </div>
    `;

    $$("#e-cat-chips .chip").forEach((b) =>
      b.addEventListener("click", () => {
        const id = Number(b.dataset.ecat);
        if (cfg.category_ids.includes(id)) cfg.category_ids = cfg.category_ids.filter((x) => x !== id);
        else cfg.category_ids.push(id);
        b.classList.toggle("selected");
        saveExamConfig();
      })
    );
    $("#e-clear-cats").addEventListener("click", () => {
      cfg.category_ids = [];
      renderExam();
    });
    $("#e-mode").addEventListener("change", () => {
      cfg.exam_type = $("#e-mode").value;
      if (cfg.exam_type === "practice") {
        cfg.negative_marking_enabled = false;
        $("#e-negative").checked = false;
        $("#e-negative-value-wrap").classList.add("hidden");
      }
      saveExamConfig();
      $("#e-duration").disabled = cfg.exam_type === "practice";
      $("#e-negative").disabled = cfg.exam_type === "practice";
    });
    $("#e-negative").addEventListener("change", () => {
      $("#e-negative-value-wrap").classList.toggle("hidden", !$("#e-negative").checked);
    });
    $("#e-negative-value-wrap").classList.toggle("hidden", !cfg.negative_marking_enabled);
    $("#e-duration").disabled = cfg.exam_type === "practice";
    $("#e-negative").disabled = cfg.exam_type === "practice";
    $("#e-view-history").addEventListener("click", () => navigate("/analytics"));
    api("/api/exams/history")
      .then((history) => {
        const preview = $("#exam-history-preview");
        if (!preview) return;
        preview.innerHTML = history.length
          ? history.slice(0, 5).map((item) => `
            <button type="button" class="exam-history-item" data-exam-review="${esc(item.id)}">
              <span><strong>${esc(item.title)}</strong><small>${formatDate(item.started_at)} · ${esc(item.exam_type || "exam")}</small></span>
              <b>${item.status === "completed" ? `${item.score_percent}%` : "In progress"}</b>
            </button>`).join("")
          : `<p class="muted">Your completed attempts will appear here.</p>`;
        $$("[data-exam-review]", preview).forEach((button) =>
          button.addEventListener("click", () => openExamReview(button.dataset.examReview))
        );
      })
      .catch((err) => {
        const preview = $("#exam-history-preview");
        if (preview) preview.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
      });
    $("#btn-start-exam").addEventListener("click", async () => {
      cfg.exam_type = $("#e-mode").value;
      cfg.title = $("#e-title").value.trim();
      cfg.question_count = Number($("#e-count").value);
      cfg.duration_minutes = Number($("#e-duration").value);
      cfg.difficulty = $("#e-diff").value;
      cfg.topics = Array.from($("#e-topics").selectedOptions, (option) => option.value);
      cfg.include_attempted = $("#e-include-attempted").checked;
      cfg.negative_marking_enabled = $("#e-negative").checked;
      cfg.negative_marking_value = Number($("#e-negative-value").value);
      if (cfg.exam_type === "subject" && !cfg.category_ids.length) {
        toast("Choose at least one subject for a subject-specific exam.", "error");
        return;
      }
      if (cfg.exam_type === "topic" && !cfg.topics.length) {
        toast("Choose at least one topic for a topic-specific exam.", "error");
        return;
      }
      if (cfg.exam_type === "practice") cfg.negative_marking_enabled = false;
      if (!Number.isInteger(cfg.question_count) || cfg.question_count < 1 || cfg.question_count > 200) {
        toast("Choose between 1 and 200 questions.", "error");
        return;
      }
      if (cfg.exam_type !== "practice" && (!Number.isInteger(cfg.duration_minutes) || cfg.duration_minutes < 1 || cfg.duration_minutes > 300)) {
        toast("Choose a time limit between 1 and 300 minutes.", "error");
        return;
      }
      saveExamConfig();
      try {
        const body = {
          mode: cfg.exam_type === "practice" ? "practice" : "mock",
          exam_type: cfg.exam_type,
          title: cfg.title || null,
          category_ids: cfg.category_ids,
          topics: cfg.topics,
          question_count: cfg.question_count,
          duration_minutes: cfg.exam_type === "practice" ? null : cfg.duration_minutes,
          negative_marking_enabled: cfg.negative_marking_enabled,
          negative_marking_value: cfg.negative_marking_value,
          include_attempted: cfg.include_attempted,
        };
        if (cfg.difficulty) body.difficulty = cfg.difficulty;
        const data = await api("/api/exams/start", { method: "POST", body });
        state.exam.attemptId = data.attempt_id;
        state.exam.title = data.title;
        state.exam.mode = data.mode;
        state.exam.examType = data.exam_type;
        state.exam.questions = data.questions;
        state.exam.index = 0;
        state.exam.remainingSec = data.duration_minutes ? data.duration_minutes * 60 : 0;
        state.exam.elapsedSec = 0;
        state.exam.startedAt = Date.parse(data.started_at);
        state.exam.submitting = false;
        pushSubsessionHistory("/exam", "exam");
        state.exam.active = true;
        state.exam.result = null;
        if (data.duration_minutes) startExamTimer();
        renderExamRunner();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  async function openExamReview(attemptId) {
    try {
      const result = await api(`/api/exams/${attemptId}`);
      if (result.status === "in_progress") {
        state.exam.attemptId = result.attempt_id;
        state.exam.title = result.title;
        state.exam.mode = result.mode;
        state.exam.examType = result.exam_type;
        state.exam.questions = result.questions;
        state.exam.index = 0;
        state.exam.remainingSec = result.remaining_seconds || 0;
        state.exam.elapsedSec = result.elapsed_seconds || 0;
        state.exam.startedAt = Date.parse(result.started_at);
        pushSubsessionHistory("/exam", "exam");
        state.exam.active = true;
        state.exam.result = null;
        if (result.remaining_seconds !== null) startExamTimer();
        renderExamRunner();
      } else {
        state.exam.result = result;
        state.exam.active = false;
        navigate("/exam");
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderExamRunner() {
    const e = state.exam;
    const q = e.questions[e.index];
    if (!q) return;
    const optKeys = q.option_order?.length ? q.option_order : Object.keys(q.options || {}).sort();
    const answeredCount = e.questions.filter((x) => !!x.selected_option).length;
    const progress = e.questions.length ? Math.round((answeredCount / e.questions.length) * 100) : 0;
    const practice = e.mode === "practice";

    const root = $("#view-root");
    root.innerHTML = `
      <div class="exam-runner">
        <header class="exam-runner-header">
          <div><span class="eyebrow">${esc((e.examType || "full_mock").replaceAll("_", " ").toUpperCase())}</span><h2>${esc(e.title)}</h2></div>
          <div class="exam-header-stats">
            ${e.remainingSec > 0 ? `<div class="timer-box ${e.remainingSec <= 60 ? "danger" : e.remainingSec <= 300 ? "warn" : ""}" id="exam-timer">${formatTime(e.remainingSec)}</div>` : `<span class="badge badge-info">Practice mode</span>`}
            <div class="exam-progress-copy"><strong>${answeredCount}/${e.questions.length}</strong><span>answered</span></div>
          </div>
          <div class="exam-progress-track"><div class="exam-progress-fill" style="width:${progress}%"></div></div>
        </header>
        <div class="runner-layout">
        <article class="question-card">
          <div class="q-meta-bar">
            <div class="q-meta-left">
              <span class="mono muted" style="font-size:13px;">Q${e.index + 1} of ${e.questions.length}</span>
              <span class="cat-code">${esc(q.category_code)}</span>
              <span class="badge badge-neutral">${esc(q.category_name)}</span>
            </div>
            <button type="button" class="btn btn-sm ${q.is_flagged ? "btn-accent" : "btn-secondary"}" id="e-flag-btn">
              ${q.is_flagged ? "Marked for review" : "Mark for review"}
            </button>
          </div>

          <div class="q-stem">${esc(q.question_text)}</div>
          ${clinicalImage(q.question_image_url, "Question image: X-ray or clinical photo")}

          <div class="options-list">
            ${optKeys
              .map(
                (key) => `
              <button type="button" class="option-btn ${q.selected_option === key ? "selected" : ""}" data-eopt="${esc(key)}">
                <span class="opt-letter">${esc(key)}</span>
                <span>${esc(q.options[key])}</span>
              </button>`
              )
              .join("")}
          </div>
          ${practice && q.feedback ? `<div class="alert ${q.feedback.is_correct ? "alert-success" : "alert-danger"}"><strong>${q.feedback.is_correct ? "Correct" : "Not quite"}</strong><div>${esc(q.feedback.explanation || "")}</div>${clinicalImage(q.feedback.explanation_image_url, "Explanation image")}${q.feedback.reference ? `<small>${esc(q.feedback.reference)}</small>` : ""}${Object.entries(q.feedback.option_explanations || {}).filter(([, text]) => text).map(([key, text]) => `<div class="option-rationale"><strong>${esc(key)} rationale:</strong> ${esc(text)}</div>`).join("")}</div><div data-ai-mcq="${esc(q.id)}"></div>` : ""}
          ${q.selected_option ? `<button type="button" class="btn-link" id="e-clear-answer">Clear selected answer</button>` : ""}

          <div class="q-footer">
            <button type="button" class="btn btn-secondary" id="e-prev-btn" ${e.index === 0 ? "disabled" : ""}>← Previous</button>
            <span class="muted" style="font-size:12.5px;">Question ${e.index + 1} of ${e.questions.length}</span>
            <button type="button" class="btn btn-primary" id="e-next-btn">${e.index === e.questions.length - 1 ? "Review Palette" : "Next →"}</button>
          </div>
        </article>

        <aside class="card exam-navigator">
          <div style="font-size:12.5px;font-weight:700;color:var(--text-secondary);">Question Navigator</div>
          <div class="palette-grid">
            ${e.questions
              .map((item, idx) => {
                const cls = [
                  "pal-btn",
                  item.selected_option ? "answered" : "unanswered",
                  item.is_flagged ? "flagged" : "",
                  idx === e.index ? "current" : "",
                ]
                  .filter(Boolean)
                  .join(" ");
                return `<button type="button" class="${cls}" data-ejump="${idx}">${idx + 1}</button>`;
              })
              .join("")}
          </div>
          <div class="legend-row">
            <span><i class="legend-dot answered-dot"></i> Answered</span>
            <span><i class="legend-dot"></i> Unanswered</span>
            <span><i class="legend-dot flagged-dot"></i> Marked</span>
          </div>
          <button type="button" class="btn btn-primary btn-block" id="e-submit-btn">Submit examination</button>
        </aside>
      </div>
      </div>
    `;

    $$("[data-eopt]").forEach((b) =>
      b.addEventListener("click", async () => {
        const chosen = b.dataset.eopt;
        q.selected_option = chosen;
        try {
          const response = await api(`/api/exams/${e.attemptId}/answer`, {
            method: "PATCH",
            body: { mcq_id: q.id, selected_option: chosen },
          });
          if (practice) q.feedback = response;
          renderExamRunner();
        } catch (err) {
          toast(err.message, "error");
          if (err.message.toLowerCase().includes("expired")) openExamReview(e.attemptId);
        }
      })
    );
    $("#e-clear-answer")?.addEventListener("click", async () => {
      try {
        await api(`/api/exams/${e.attemptId}/answer`, {
          method: "PATCH",
          body: { mcq_id: q.id, selected_option: null },
        });
        q.selected_option = null;
        q.feedback = null;
        renderExamRunner();
      } catch (err) {
        toast(err.message, "error");
        if (err.message.toLowerCase().includes("expired")) openExamReview(e.attemptId);
      }
    });
    $("#e-flag-btn").addEventListener("click", async () => {
      try {
        await api(`/api/exams/${e.attemptId}/answer`, {
          method: "PATCH",
          body: { mcq_id: q.id, is_flagged: !q.is_flagged },
        });
        q.is_flagged = !q.is_flagged;
        renderExamRunner();
      } catch (err) {
        toast(err.message, "error");
        if (err.message.toLowerCase().includes("expired")) openExamReview(e.attemptId);
      }
    });
    $("#e-prev-btn").addEventListener("click", () => {
      if (e.index > 0) {
        e.index--;
        renderExamRunner();
      }
    });
    $("#e-next-btn").addEventListener("click", () => {
      if (e.index < e.questions.length - 1) {
        e.index++;
        renderExamRunner();
      } else {
        toast("Review the question palette, then submit when ready.", "info");
      }
    });
    $$("[data-ejump]").forEach((b) =>
      b.addEventListener("click", () => {
        e.index = Number(b.dataset.ejump);
        renderExamRunner();
      })
    );
    $("#e-submit-btn").addEventListener("click", showSubmitConfirmation);
  }

  function showSubmitConfirmation() {
    const unanswered = state.exam.questions.length - state.exam.questions.filter((question) => question.selected_option).length;
    openModal(
      "Submit examination?",
      `<div class="exam-submit-summary"><p>${unanswered ? `You have <strong>${unanswered} unanswered question${unanswered === 1 ? "" : "s"}</strong>.` : "All questions have an answer."}</p><p class="muted">After submission, answers cannot be changed and your result with full review will be available.</p><div class="exam-modal-actions"><button type="button" class="btn btn-secondary" id="exam-submit-cancel">Continue exam</button><button type="button" class="btn btn-primary" id="exam-submit-confirm">Submit now</button></div></div>`
    );
    $("#exam-submit-cancel").addEventListener("click", closeModal);
    $("#exam-submit-confirm").addEventListener("click", () => {
      closeModal();
      submitActiveExam();
    });
  }

  async function submitActiveExam(timeExpired = false) {
    if (state.exam.submitting || !state.exam.attemptId) return;
    state.exam.submitting = true;
    stopExamTimer();
    try {
      const result = await api(`/api/exams/${state.exam.attemptId}/submit`, {
        method: "POST",
        body: { time_spent_seconds: state.exam.elapsedSec },
      });
      state.exam.active = false;
      state.exam.result = result;
      renderExamResult(result);
    } catch (err) {
      state.exam.submitting = false;
      toast(err.message, "error");
      if (!timeExpired && state.exam.remainingSec > 0) startExamTimer();
    }
  }

  function renderExamResult(res) {
    const root = $("#view-root");
    const breakdown = res.subject_breakdown?.length ? res.subject_breakdown : res.category_breakdown || [];
    root.innerHTML = `
      <div class="card" style="margin-bottom:20px;">
        <div class="score-hero">
          <div class="score-ring ${res.passed ? "pass" : "fail"}">
            <strong>${res.score_percent}%</strong>
            <span>${res.passed ? "PASS" : "REVIEW"}</span>
          </div>
          <div style="flex:1;">
            <h2>${esc(res.title)}</h2>
            <p class="muted" style="margin-top:6px;">
              Score ${Number(res.total_score || 0).toFixed(2)} points · ${res.correct_count} correct · ${res.incorrect_count || 0} incorrect · ${res.unattempted_count ?? Math.max(res.total_questions - res.answered_count, 0)} unattempted
            </p>
            <p class="muted" style="margin-top:4px;">Time ${formatTime(res.time_spent_seconds)} · Average ${Number(res.average_time_per_question_seconds || 0).toFixed(1)} sec/question</p>
            <div style="display:flex;gap:10px;margin-top:14px;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary" id="er-new-btn">Create another examination</button>
              <button type="button" class="btn btn-secondary" id="er-stats-btn">View All History</button>
            </div>
          </div>
        </div>

        <h3 style="margin-bottom:10px;">Subject performance</h3>
        ${breakdown
          .map((cb) => {
            const cls = cb.accuracy_percent >= 70 ? "good" : cb.accuracy_percent >= 50 ? "mid" : "low";
            return `
              <div class="bar-row">
                <div><strong>${esc(cb.short_code || "")}</strong> · ${esc(cb.name || cb.category_name)}</div>
                <div class="bar-track"><div class="bar-fill ${cls}" style="width:${cb.accuracy_percent}%;"></div></div>
                <div class="mono" style="text-align:right;">${cb.correct}/${cb.total}</div>
              </div>`;
          })
          .join("")}
        ${(res.topic_breakdown || []).length ? `<h3 style="margin:18px 0 10px;">Topic performance</h3>${res.topic_breakdown.map((topic) => `<div class="bar-row"><div>${esc(topic.topic)}</div><div class="bar-track"><div class="bar-fill ${topic.accuracy_percent >= 70 ? "good" : topic.accuracy_percent >= 50 ? "mid" : "low"}" style="width:${topic.accuracy_percent}%;"></div></div><div class="mono" style="text-align:right;">${topic.correct}/${topic.total}</div></div>`).join("")}` : ""}
      </div>

      <div class="section-header"><h3>Full Answer Review</h3></div>
      <div class="mcq-list">
        ${(res.review || [])
          .map(
            (item, i) => `
          <div class="mcq-item-card">
            <div class="mcq-item-top">
              <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                <span class="mono muted">Q${i + 1}</span>
                <span class="cat-code">${esc(item.category_code)}</span>
                <span class="badge ${item.is_correct ? "badge-easy" : item.selected_option ? "badge-hard" : "badge-neutral"}">${item.is_correct ? "Correct" : item.selected_option ? "Incorrect" : "Unattempted"}</span>
              </div>
              <span class="muted" style="font-size:12.5px;">Your answer: <strong>${esc(item.selected_option || "—")}</strong> · Correct: <strong>${esc(item.correct_option)}</strong></span>
            </div>
            <div class="mcq-item-stem">${esc(item.question_text)}</div>
            ${clinicalImage(item.question_image_url, "Question image: X-ray or clinical photo")}
            <div class="mcq-mini-opts">
              ${(item.option_order?.length ? item.option_order : Object.keys(item.options || {}).sort())
                .map(
                  (k) =>
                    `<div class="${k === item.correct_option ? "is-ans" : ""}"><strong>${esc(k)}.</strong> ${esc(item.options[k])}${item.option_explanations?.[k] ? `<small class="option-rationale">${esc(item.option_explanations[k])}</small>` : ""}</div>`
                )
                .join("")}
            </div>
            ${(item.explanation || item.explanation_image_url || item.reference) ? `<div class="explanation-box" style="margin-top:12px;"><strong>Explanation</strong>${esc(item.explanation || "")}${clinicalImage(item.explanation_image_url, "Explanation image")}${item.reference ? `<div class="explanation-ref">${esc(item.reference)}</div>` : ""}</div>` : ""}
            <div data-ai-mcq="${esc(item.mcq_id)}"></div>
          </div>`
          )
          .join("")}
      </div>
    `;
    $("#er-new-btn").addEventListener("click", () => {
      state.exam.result = null;
      state.exam.active = false;
      renderExam();
    });
    $("#er-stats-btn").addEventListener("click", () => navigate("/analytics"));
  }

  // ---------- View: Sources & References ----------

  async function renderSources() {
    const root = $("#view-root");
    root.innerHTML = `<div class="empty-state">Loading Sources &amp; References…</div>`;
    try {
      await loadSources();
      root.innerHTML = `
        <section class="hero-strip">
          <div>
            <h2>Sources &amp; References</h2>
            <p>Explore questions by educational source and source sub-section.</p>
          </div>
        </section>
        ${isSuperAdmin() ? `
          <details class="card" style="margin:16px 0;">
            <summary style="cursor:pointer;font-weight:700;">+ Add Source / Sub-Section</summary>
            <form id="source-create-form" class="form-grid-2" style="margin-top:14px;">
              <div class="field"><label for="source-name">Source name</label><input id="source-name" required maxlength="160" /></div>
              <div class="field"><label for="source-code">Code (optional)</label><input id="source-code" maxlength="40" /></div>
              <div class="field" style="grid-column:1/-1;"><label for="source-description">Description (optional)</label><textarea id="source-description"></textarea></div>
              <button type="submit" class="btn btn-primary">Add Source</button>
            </form>
            <form id="source-section-create-form" class="form-grid-2" style="margin-top:18px;">
              <div class="field"><label for="source-section-parent">Source</label><select id="source-section-parent" required>${state.sources.map((source) => `<option value="${esc(source.id)}">${esc(source.name)}</option>`).join("")}</select></div>
              <div class="field"><label for="source-section-name">Sub-section name</label><input id="source-section-name" required maxlength="160" /></div>
              <div class="field"><label for="source-section-order">Display order</label><input id="source-section-order" type="number" min="0" value="0" /></div>
              <button type="submit" class="btn btn-secondary">Add Sub-Section</button>
            </form>
          </details>` : ""}
        <div class="source-catalog">
          ${state.sources.length ? state.sources.map((source) => `
            <details class="card" style="margin-bottom:14px;">
              <summary style="cursor:pointer;">
                <strong>${esc(source.name)}</strong>
                <span class="muted"> · ${source.total_mcqs} MCQs · ${source.practiced_count} practiced · ${source.accuracy_percent}% accuracy</span>
                ${isSuperAdmin() ? `<span style="float:right;display:flex;gap:6px;"><button type="button" class="btn btn-secondary btn-sm" data-source-edit="${esc(source.id)}">Edit</button><button type="button" class="btn btn-danger btn-sm" data-source-delete="${esc(source.id)}">Delete</button></span>` : ""}
              </summary>
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:14px 0;">
                <p class="muted">${esc(source.description || "")}</p>
                <button type="button" class="btn btn-primary btn-sm" data-source-practice="${esc(source.id)}">Practice All ${esc(source.name)}</button>
              </div>
              <div class="mcq-list">
                ${source.sections.map((section) => `
                  <div class="mcq-item-card" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
                    <div><strong>${esc(section.name)}</strong><div class="muted">${section.total_mcqs} MCQs · ${section.practiced_count} practiced · ${section.accuracy_percent}% accuracy</div></div>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;">
                      <button type="button" class="btn btn-secondary btn-sm" data-section-practice="${esc(section.id)}" data-section-source="${esc(source.id)}">Practice</button>
                      ${isSuperAdmin() ? `<button type="button" class="btn btn-secondary btn-sm" data-section-edit="${esc(section.id)}">Edit</button><button type="button" class="btn btn-danger btn-sm" data-section-delete="${esc(section.id)}">Delete</button>` : ""}
                    </div>
                  </div>`).join("") || `<p class="muted">No active sub-sections.</p>`}
              </div>
            </details>`).join("") : `<div class="card empty-state"><h3>No active sources</h3></div>`}
        </div>
      `;

      $("#source-create-form")?.addEventListener("submit", async (event) => {
        event.preventDefault();
        try {
          await api("/api/sources", {
            method: "POST",
            body: {
              name: $("#source-name").value.trim(),
              code: $("#source-code").value.trim() || null,
              description: $("#source-description").value.trim() || null,
            },
          });
          toast("Source added.", "success");
          renderSources();
        } catch (err) {
          toast(err.message, "error");
        }
      });
      $("#source-section-create-form")?.addEventListener("submit", async (event) => {
        event.preventDefault();
        const sourceId = $("#source-section-parent").value;
        if (!sourceId) return toast("Add a source before adding a sub-section.", "error");
        try {
          await api(`/api/sources/${sourceId}/sections`, {
            method: "POST",
            body: {
              name: $("#source-section-name").value.trim(),
              sort_order: Number($("#source-section-order").value) || 0,
            },
          });
          toast("Sub-section added.", "success");
          renderSources();
        } catch (err) {
          toast(err.message, "error");
        }
      });
      $$("[data-source-practice]").forEach((button) => button.addEventListener("click", () => {
        startSourcePractice(button.dataset.sourcePractice, "");
      }));
      $$("[data-section-practice]").forEach((button) => button.addEventListener("click", () => {
        startSourcePractice(button.dataset.sectionSource, button.dataset.sectionPractice);
      }));
      $$("[data-source-edit]").forEach((button) => button.addEventListener("click", async (event) => {
        event.preventDefault();
        event.stopPropagation();
        const source = state.sources.find((item) => item.id === button.dataset.sourceEdit);
        const name = window.prompt("Source name", source?.name || "");
        if (name === null) return;
        try {
          await api(`/api/sources/${button.dataset.sourceEdit}`, { method: "PATCH", body: { name: name.trim() } });
          renderSources();
        } catch (err) {
          toast(err.message, "error");
        }
      }));
      $$("[data-source-delete]").forEach((button) => button.addEventListener("click", async (event) => {
        event.preventDefault();
        event.stopPropagation();
        if (!window.confirm("Delete this source and all of its sub-sections? MCQ source links will be cleared.")) return;
        try {
          await api(`/api/sources/${button.dataset.sourceDelete}`, { method: "DELETE" });
          toast("Source deleted.", "success");
          renderSources();
        } catch (err) {
          toast(err.message, "error");
        }
      }));
      $$("[data-section-edit]").forEach((button) => button.addEventListener("click", async () => {
        const section = state.sources.flatMap((source) => source.sections).find((item) => item.id === button.dataset.sectionEdit);
        const name = window.prompt("Sub-section name", section?.name || "");
        if (name === null) return;
        try {
          await api(`/api/sources/sections/${button.dataset.sectionEdit}`, {
            method: "PATCH",
            body: { name: name.trim() },
          });
          renderSources();
        } catch (err) {
          toast(err.message, "error");
        }
      }));
      $$("[data-section-delete]").forEach((button) => button.addEventListener("click", async () => {
        if (!window.confirm("Delete this sub-section? Linked MCQs will keep their source but lose the sub-section.")) return;
        try {
          await api(`/api/sources/sections/${button.dataset.sectionDelete}`, { method: "DELETE" });
          toast("Sub-section deleted.", "success");
          renderSources();
        } catch (err) {
          toast(err.message, "error");
        }
      }));
    } catch (err) {
      root.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  function startSourcePractice(sourceId, sourceSectionId) {
    state.practice.active = false;
    state.practice.config.mode = "all";
    state.practice.config.category_ids = [];
    state.practice.config.source_id = sourceId;
    state.practice.config.source_section_id = sourceSectionId;
    state.practice.config.count = 10;
    navigate("/practice");
    startPracticeSession();
  }

  // ---------- View: MCQ Bank ----------

  async function renderBank() {
    const root = $("#view-root");
    const b = state.bank;
    try {
      state.topics = await api("/api/categories/topics");
    } catch (err) {
      state.topics = [];
    }
    try {
      await loadSources();
    } catch (err) {
      state.sources = [];
      toast(`Could not load sources: ${err.message}`, "error");
    }
    root.innerHTML = `
      <div class="card" style="margin-bottom:16px;">
        <div class="section-header">
          <h3>Orthopaedic MCQ Bank</h3>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${
              isEditorOrAdmin()
                ? `<a class="btn btn-secondary btn-sm" href="/api/mcqs/export/csv${b.category_id ? `?category_id=${b.category_id}` : ""}" target="_blank">Export CSV</a>
                   ${isSuperAdmin() ? `<button type="button" class="btn btn-danger btn-sm" id="btn-remove-duplicates">Remove Duplicate MCQs</button>` : ""}
                   <button type="button" class="btn btn-primary btn-sm" id="btn-new-mcq">+ New MCQ</button>`
                : ""
            }
          </div>
        </div>
        <div class="filter-bar">
          <input type="search" class="input" id="bank-search" placeholder="Full-text search: diagnosis, classification, stem, reference…" value="${esc(b.search)}" />
          <select class="input" id="bank-cat">
            <option value="">All Subjects</option>
            ${state.categories
              .map((c) => `<option value="${c.id}" ${String(b.category_id) === String(c.id) ? "selected" : ""}>${esc(c.short_code)} · ${esc(c.name)}</option>`)
              .join("")}
          </select>
          <select class="input" id="bank-diff">
            <option value="">All Difficulties</option>
            <option value="easy" ${b.difficulty === "easy" ? "selected" : ""}>Easy</option>
            <option value="medium" ${b.difficulty === "medium" ? "selected" : ""}>Medium</option>
            <option value="hard" ${b.difficulty === "hard" ? "selected" : ""}>Hard</option>
          </select>
          <select class="input" id="bank-topic">
            <option value="">All topics</option>
            ${state.topics.filter((topic) => topic.parent_id === null).map((topic) => `<option value="${topic.id}" ${String(b.topic_id) === String(topic.id) ? "selected" : ""}>${esc(topic.name)}</option>`).join("")}
          </select>
          <input type="search" class="input" id="bank-subtopic" placeholder="Subtopic" value="${esc(b.subtopic)}" />
          <input type="search" class="input" id="bank-reference" placeholder="Book / reference" value="${esc(b.reference_search)}" />
          <input type="search" class="input" id="bank-source" placeholder="Exam source" value="${esc(b.exam_source)}" />
          <input type="number" class="input" id="bank-year" min="1900" max="2200" placeholder="Exam year" value="${esc(b.exam_year)}" />
          <select class="input" id="bank-sort">
            <option value="date-desc" ${b.sort_by === "date" && b.sort_order === "desc" ? "selected" : ""}>Newest first</option>
            <option value="date-asc" ${b.sort_by === "date" && b.sort_order === "asc" ? "selected" : ""}>Oldest first</option>
            <option value="updated-desc" ${b.sort_by === "updated" && b.sort_order === "desc" ? "selected" : ""}>Recently updated</option>
            <option value="difficulty-asc" ${b.sort_by === "difficulty" && b.sort_order === "asc" ? "selected" : ""}>Difficulty: easy first</option>
            <option value="difficulty-desc" ${b.sort_by === "difficulty" && b.sort_order === "desc" ? "selected" : ""}>Difficulty: hard first</option>
          </select>
          ${isEditorOrAdmin() ? `<select class="input" id="bank-publication"><option value="">All publication states</option>${["draft", "pending", "published"].map((item) => `<option value="${item}" ${b.publication_status === item ? "selected" : ""}>${item.charAt(0).toUpperCase() + item.slice(1)}</option>`).join("")}</select>` : ""}
          <label style="display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:600;color:var(--text-secondary);cursor:pointer;">
            <input type="checkbox" id="bank-bm" ${b.bookmarked_only ? "checked" : ""} /> Saved
          </label>
          <button type="button" class="btn btn-secondary btn-sm" id="bank-apply">Filter</button>
        </div>
      </div>
      ${isEditorOrAdmin() ? `<div class="card review-queue-panel"><div class="section-header"><div><h3>Publication review queue</h3><p class="muted">Pending submissions require approval before students can see them.</p></div><button type="button" class="btn btn-secondary btn-sm" id="bank-refresh-review">Refresh queue</button></div><div id="bank-review-queue"><span class="muted">Loading pending questions…</span></div></div>` : ""}
      ${isEditorOrAdmin() ? `<div data-ai-editorial></div>` : ""}
      <div id="bank-results"><div class="empty-state">Loading MCQs…</div></div>
    `;

    const applyFilter = () => {
      b.search = $("#bank-search").value.trim();
      b.category_id = $("#bank-cat").value;
      b.difficulty = $("#bank-diff").value;
      b.topic_id = $("#bank-topic").value;
      b.subtopic = $("#bank-subtopic").value.trim();
      b.reference_search = $("#bank-reference").value.trim();
      b.exam_source = $("#bank-source").value.trim();
      b.exam_year = $("#bank-year").value;
      b.publication_status = $("#bank-publication")?.value || "";
      [b.sort_by, b.sort_order] = $("#bank-sort").value.split("-");
      b.bookmarked_only = $("#bank-bm").checked;
      b.page = 1;
      loadBankResults();
    };

    $("#bank-apply").addEventListener("click", applyFilter);
    $("#bank-search").addEventListener("keydown", (e) => {
      if (e.key === "Enter") applyFilter();
    });
    $("#bank-cat").addEventListener("change", applyFilter);
    $("#bank-diff").addEventListener("change", applyFilter);
    $("#bank-topic").addEventListener("change", applyFilter);
    $("#bank-bm").addEventListener("change", applyFilter);
    $("#bank-sort").addEventListener("change", applyFilter);
    $("#bank-publication")?.addEventListener("change", applyFilter);
    $("#bank-refresh-review")?.addEventListener("click", loadReviewQueue);
    $("#btn-new-mcq")?.addEventListener("click", () => openMcqModal(null));
    $("#btn-remove-duplicates")?.addEventListener("click", async () => {
      if (!window.confirm("Permanently remove duplicate MCQs? The most complete record in each group will be kept.")) return;
      try {
        const result = await api("/api/mcqs/remove-duplicates", { method: "POST" });
        toast(`Removed ${result.removed_count} duplicate MCQ(s).`, "success");
        loadBankResults();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    loadBankResults();
    if (isEditorOrAdmin()) loadReviewQueue();
  }

  // R6: refresh the bank after an editor approves an AI suggestion.
  document.addEventListener("r6:mcq-updated", () => {
    if (state.route !== "/bank" || !$("#bank-results")) return;
    loadBankResults();
    loadReviewQueue();
  });

  async function loadReviewQueue() {
    const wrap = $("#bank-review-queue");
    if (!wrap) return;
    try {
      const items = await api("/api/mcqs/governance/review-queue");
      wrap.innerHTML = items.length ? items.map((item) => `
        <article class="review-queue-item">
          <div><span class="badge badge-medium">Pending</span><span class="cat-code">${esc(item.category_code)}</span><h4>${esc(item.question_text)}</h4><p class="muted">${esc(item.exam_source || item.reference_book || "No source metadata")} ${item.exam_year ? `· ${item.exam_year}` : ""} · Submitted ${formatDate(item.submitted_at)}</p></div>
          <div class="review-queue-actions"><button type="button" class="btn btn-primary btn-sm" data-review-approve="${esc(item.id)}">Approve &amp; publish</button><button type="button" class="btn btn-secondary btn-sm" data-review-reject="${esc(item.id)}">Return as draft</button></div>
        </article>`).join("") : `<p class="muted">No pending submissions.</p>`;
      $$("[data-review-approve]", wrap).forEach((button) => button.addEventListener("click", () => reviewQuestion(button.dataset.reviewApprove, true)));
      $$("[data-review-reject]", wrap).forEach((button) => button.addEventListener("click", () => reviewQuestion(button.dataset.reviewReject, false)));
    } catch (err) {
      wrap.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
    }
  }

  async function reviewQuestion(id, approved) {
    const notes = approved ? "" : window.prompt("Add a note for the author (optional):") || "";
    try {
      await api(`/api/mcqs/${id}/review`, { method: "POST", body: { approved, notes } });
      toast(approved ? "Question approved and published." : "Question returned as a draft.", "success");
      loadReviewQueue();
      loadBankResults();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function loadBankResults() {
    const b = state.bank;
    const params = new URLSearchParams({ page: String(b.page), page_size: "15" });
    if (b.category_id) params.set("category_id", b.category_id);
    if (b.difficulty) params.set("difficulty", b.difficulty);
    if (b.topic_id) params.set("topic_id", b.topic_id);
    if (b.subtopic) params.set("subtopic", b.subtopic);
    if (b.reference_search) params.set("reference_search", b.reference_search);
    if (b.exam_source) params.set("exam_source", b.exam_source);
    if (b.exam_year) params.set("exam_year", b.exam_year);
    if (b.publication_status) params.set("publication_status", b.publication_status);
    params.set("sort_by", b.sort_by || "date");
    params.set("sort_order", b.sort_order || "desc");
    if (b.search) params.set("search", b.search);
    if (b.bookmarked_only) params.set("bookmarked_only", "true");

    const wrap = $("#bank-results");
    try {
      const data = await api(`/api/mcqs?${params.toString()}`);
      if (!data.items.length) {
        wrap.innerHTML = `<div class="card empty-state"><h3>No MCQs found</h3><p>Try adjusting your filters or adding new questions.</p></div>`;
        return;
      }

      wrap.innerHTML = `
        <div class="muted" style="font-size:13px;margin-bottom:10px;">Showing ${data.items.length} of ${data.total} MCQs</div>
        <div class="mcq-list">
          ${data.items
            .map(
              (m) => `
            <div class="mcq-item-card">
              <div class="mcq-item-top">
                <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                  <span class="cat-code">${esc(m.category_code)}</span>
                  <span class="badge badge-${esc(m.difficulty)}">${esc(m.difficulty)}</span>
                  ${m.publication_status && m.publication_status !== "published" ? `<span class="badge ${m.publication_status === "pending" ? "badge-medium" : "badge-neutral"}">${esc(m.publication_status)}</span>` : ""}
                </div>
                <div style="display:flex;gap:6px;">
                  <button type="button" class="btn btn-sm ${m.is_bookmarked ? "btn-accent" : "btn-secondary"}" data-bm="${m.id}">${m.is_bookmarked ? "★" : "☆"}</button>
                  ${!isEditorOrAdmin() ? `<button type="button" class="btn btn-sm btn-secondary" data-report="${m.id}">Report</button>` : ""}
                  ${
                    isEditorOrAdmin()
                      ? `<button type="button" class="btn btn-sm btn-secondary" data-ai-check="${m.id}">AI check</button>
                         <button type="button" class="btn btn-sm btn-secondary" data-versions="${m.id}">Versions</button>
                         <button type="button" class="btn btn-sm btn-secondary" data-edit="${m.id}">Edit</button>
                         <button type="button" class="btn btn-sm btn-danger" data-del="${m.id}">Delete</button>`
                      : ""
                  }
                </div>
              </div>
              <div class="mcq-item-stem">${esc(m.question_text)}</div>
              ${clinicalImage(m.question_image_url, "Question image: X-ray or clinical photo")}
              <div class="mcq-mini-opts">
                ${Object.keys(m.options || {})
                  .sort()
                  .map(
                    (k) => `<div class="${k === m.correct_option ? "is-ans" : ""}"><strong>${esc(k)}.</strong> ${esc(m.options[k])}${m.option_explanations?.[k] ? `<small class="option-rationale">${esc(m.option_explanations[k])}</small>` : ""}</div>`
                  )
                  .join("")}
              </div>
              <div class="mcq-metadata-line">${[
                m.source_name && `Source: ${m.source_name}`,
                m.source_section_name && `Sub-section: ${m.source_section_name}`,
                m.reference_detail && `Reference detail: ${m.reference_detail}`,
                m.subtopic && `Subtopic: ${m.subtopic}`,
                m.reference_book && `${m.reference_book}${m.book_edition ? ` (${m.book_edition})` : ""}${m.chapter_page ? ` · ${m.chapter_page}` : ""}`,
                m.exam_source && `${m.exam_source}${m.exam_year ? ` ${m.exam_year}` : ""}`,
                m.author && `Author: ${m.author}`,
                m.reviewer && `Reviewer: ${m.reviewer}`,
              ].filter(Boolean).map(esc).join(" <span>·</span> ")}</div>
              ${
                m.explanation || m.explanation_image_url
                  ? `<div class="explanation-box" style="margin-top:10px;"><strong>Explanation:</strong> ${esc(m.explanation || "")}${clinicalImage(m.explanation_image_url, "Explanation image")}</div>`
                  : ""
              }
              <div data-ai-mcq="${esc(m.id)}"></div>
            </div>`
            )
            .join("")}
        </div>
        ${
          data.pages > 1
            ? `<div class="pagination">
                 <button type="button" class="btn btn-secondary btn-sm" id="pg-prev" ${b.page <= 1 ? "disabled" : ""}>← Prev</button>
                 <span class="mono muted" style="font-size:13px;">Page ${data.page} / ${data.pages}</span>
                 <button type="button" class="btn btn-secondary btn-sm" id="pg-next" ${b.page >= data.pages ? "disabled" : ""}>Next →</button>
               </div>`
            : ""
        }
      `;

      $$("[data-bm]", wrap).forEach((btn) =>
        btn.addEventListener("click", async () => {
          const res = await api(`/api/mcqs/${btn.dataset.bm}/bookmark`, { method: "POST" });
          btn.textContent = res.bookmarked ? "★" : "☆";
          btn.classList.toggle("btn-accent", res.bookmarked);
          btn.classList.toggle("btn-secondary", !res.bookmarked);
        })
      );
      $$("[data-edit]", wrap).forEach((btn) =>
        btn.addEventListener("click", () => {
          const found = data.items.find((x) => x.id === btn.dataset.edit);
          if (found) openMcqModal(found);
        })
      );
      $$("[data-report]", wrap).forEach((btn) =>
        btn.addEventListener("click", () => openReportModal(btn.dataset.report))
      );
      $$("[data-versions]", wrap).forEach((btn) =>
        btn.addEventListener("click", () => showMcqVersions(btn.dataset.versions))
      );
      $$("[data-del]", wrap).forEach((btn) =>
        btn.addEventListener("click", async () => {
          if (!window.confirm("Delete this MCQ permanently from PostgreSQL?")) return;
          try {
            await api(`/api/mcqs/${btn.dataset.del}`, { method: "DELETE" });
            toast("MCQ deleted.", "success");
            loadBankResults();
          } catch (err) {
            toast(err.message, "error");
          }
        })
      );
      $("#pg-prev")?.addEventListener("click", () => {
        b.page--;
        loadBankResults();
      });
      $("#pg-next")?.addEventListener("click", () => {
        b.page++;
        loadBankResults();
      });
    } catch (err) {
      wrap.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  function openReportModal(mcqId) {
    openModal("Report a question", `
      <form id="mcq-report-form">
        <div class="field"><label for="report-reason">What needs attention?</label><select id="report-reason"><option value="incorrect_answer">Incorrect answer</option><option value="unclear">Unclear question</option><option value="duplicate">Duplicate question</option><option value="outdated">Outdated information</option><option value="other">Other</option></select></div>
        <div class="field"><label for="report-details">Details</label><textarea id="report-details" maxlength="2000" placeholder="Describe the issue so an editor can review it."></textarea></div>
        <div class="exam-modal-actions"><button type="button" class="btn btn-secondary" id="report-cancel">Cancel</button><button type="submit" class="btn btn-primary">Send report</button></div>
      </form>`);
    $("#report-cancel").addEventListener("click", closeModal);
    $("#mcq-report-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await api(`/api/mcqs/${mcqId}/reports`, {
          method: "POST",
          body: { reason: $("#report-reason").value, details: $("#report-details").value.trim() || null },
        });
        closeModal();
        toast("Report sent to the editorial team.", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  async function showMcqVersions(mcqId) {
    try {
      const versions = await api(`/api/mcqs/${mcqId}/versions`);
      openModal("Question version history", versions.length
        ? `<div class="version-history">${versions.map((version) => `<article><strong>Version ${version.version_number}</strong><span class="muted">${formatDate(version.created_at)}</span><p>${esc(version.snapshot.question_text || "")}</p><small>${esc(version.snapshot.publication_status || version.snapshot.status || "")} · ${esc(version.snapshot.reference_book || version.snapshot.reference || "No reference")}</small></article>`).join("")}</div>`
        : `<p class="muted">No saved versions.</p>`);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function openMcqModal(mcq) {
    const isEdit = !!mcq;
    const opts = (mcq && mcq.options) || { A: "", B: "", C: "", D: "", E: "" };
    openModal(
      isEdit ? "Edit Orthopaedic MCQ" : "Create New Orthopaedic MCQ",
      `
      <form id="mcq-modal-form">
        <div class="field">
          <label for="m-cat">Orthopaedic Category</label>
          <select id="m-cat">
            <option value="" ${!mcq?.category_id ? "selected" : ""}>Auto-map from sub-section</option>
            ${state.categories
              .map((c) => `<option value="${c.id}" ${mcq && mcq.category_id === c.id ? "selected" : ""}>${esc(c.short_code)} · ${esc(c.name)}</option>`)
              .join("")}
          </select>
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="m-source">Source</label>
            <select id="m-source">
              <option value="">No source</option>
              ${state.sources.map((source) => `<option value="${esc(source.id)}" ${mcq?.source_id === source.id ? "selected" : ""}>${esc(source.name)}</option>`).join("")}
            </select>
          </div>
          <div class="field">
            <label for="m-source-section">Source sub-section</label>
            <select id="m-source-section">
              <option value="">No sub-section</option>
              ${state.sources.flatMap((source) => source.sections.map((section) => ({ ...section, source_name: source.name }))).map((section) => `<option value="${esc(section.id)}" data-source-id="${esc(section.source_id)}" ${mcq?.source_section_id === section.id ? "selected" : ""}>${esc(section.source_name)} · ${esc(section.name)}</option>`).join("")}
            </select>
          </div>
        </div>
        <div class="field">
          <label for="m-stem">Question Stem</label>
          <textarea id="m-stem" required minlength="8" placeholder="Enter clinical vignette / question stem…">${esc(mcq ? mcq.question_text : "")}</textarea>
        </div>
        <div class="form-grid-2">
          <div class="field"><label for="m-topic">Topic</label><select id="m-topic"><option value="">No topic</option>${state.topics.filter((topic) => topic.parent_id === null).map((topic) => `<option value="${topic.id}" ${String(mcq?.topic_id || "") === String(topic.id) ? "selected" : ""}>${esc(topic.name)}</option>`).join("")}</select></div>
          <div class="field"><label for="m-subtopic">Subtopic</label><input id="m-subtopic" maxlength="160" value="${esc(mcq?.subtopic || "")}" placeholder="Optional subtopic label" /></div>
        </div>
        ${
          !isEdit
            ? `<label style="display:inline-flex;align-items:center;gap:8px;margin:0 0 14px;font-size:13px;font-weight:600;color:var(--text-secondary);cursor:pointer;">
                 <input type="checkbox" id="m-allow-duplicate" /> Allow creating this question even if it is a duplicate
               </label>`
            : ""
        }
        ${imageControl("question_image_url", "Question Image (X-ray / Clinical Photo)", mcq?.question_image_url)}
        <div class="form-grid-2">
          ${["A", "B", "C", "D", "E"]
            .map(
              (k) => `
            <div class="field">
              <label for="m-opt-${k}">Option ${k}${k === "E" ? " (Optional)" : ""}</label>
              <input type="text" id="m-opt-${k}" value="${esc(opts[k] || "")}" ${k === "A" || k === "B" ? "required" : ""} />
              <input type="text" id="m-opt-exp-${k}" class="option-rationale-input" maxlength="2000" value="${esc(mcq?.option_explanations?.[k] || "")}" placeholder="Option ${k} rationale (optional)" />
            </div>`
            )
            .join("")}
          <div class="field">
            <label for="m-correct">Correct Option</label>
            <select id="m-correct" required>
              ${["A", "B", "C", "D", "E"]
                .map((k) => `<option value="${k}" ${mcq && mcq.correct_option === k ? "selected" : ""}>${k}</option>`)
                .join("")}
            </select>
          </div>
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="m-diff">Difficulty</label>
            <select id="m-diff">
              <option value="easy" ${mcq && mcq.difficulty === "easy" ? "selected" : ""}>Easy</option>
              <option value="medium" ${!mcq || mcq.difficulty === "medium" ? "selected" : ""}>Medium</option>
              <option value="hard" ${mcq && mcq.difficulty === "hard" ? "selected" : ""}>Hard</option>
            </select>
          </div>
          <div class="field">
            <label for="m-publication-status">Publication state</label>
            <select id="m-publication-status">
              <option value="draft" ${mcq?.publication_status === "draft" || (mcq?.publication_status === null && mcq?.status === "draft") ? "selected" : ""}>Draft</option>
              <option value="pending" ${(!mcq && !isSuperAdmin()) || mcq?.publication_status === "pending" ? "selected" : ""}>Pending approval</option>
              <option value="published" ${(isSuperAdmin() && (!mcq || mcq.publication_status === "published" || mcq.status === "published")) ? "selected" : ""} ${!isSuperAdmin() ? "disabled" : ""}>Published</option>
            </select>
          </div>
        </div>
        <div class="field">
          <label for="m-exp">Explanation</label>
          <textarea id="m-exp" placeholder="Clinical rationale and key teaching point…">${esc(mcq ? mcq.explanation : "")}</textarea>
        </div>
        ${imageControl("explanation_image_url", "Explanation Image", mcq?.explanation_image_url)}
        <div class="field">
          <label for="m-ref">Reference (Optional)</label>
          <input type="text" id="m-ref" value="${esc(mcq ? mcq.reference || "" : "")}" placeholder="e.g. Miller's Review of Orthopaedics" />
        </div>
        <details class="metadata-editor">
          <summary>Publication, exam source &amp; authorship metadata</summary>
          <div class="form-grid-2">
            <div class="field"><label for="m-reference-book">Reference book</label><input id="m-reference-book" maxlength="255" value="${esc(mcq?.reference_book || "")}" /></div>
            <div class="field"><label for="m-reference-detail">Reference detail</label><input id="m-reference-detail" maxlength="255" value="${esc(mcq?.reference_detail || "")}" /></div>
            <div class="field"><label for="m-book-edition">Book edition</label><input id="m-book-edition" maxlength="80" value="${esc(mcq?.book_edition || "")}" /></div>
            <div class="field"><label for="m-chapter-page">Chapter / page</label><input id="m-chapter-page" maxlength="120" value="${esc(mcq?.chapter_page || "")}" /></div>
            <div class="field"><label for="m-exam-source">Exam source</label><input id="m-exam-source" maxlength="160" value="${esc(mcq?.exam_source || "")}" /></div>
            <div class="field"><label for="m-exam-year">Exam year</label><input id="m-exam-year" type="number" min="1900" max="2200" value="${esc(mcq?.exam_year || "")}" /></div>
            <div class="field"><label for="m-author">Author</label><input id="m-author" maxlength="160" value="${esc(mcq?.author || state.user?.full_name || "")}" /></div>
          </div>
        </details>
        <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:8px;">
          <button type="button" class="btn btn-secondary" id="m-cancel">Cancel</button>
          <button type="submit" class="btn btn-primary">${isEdit ? "Save Changes" : "Create MCQ"}</button>
        </div>
      </form>`
    );

    bindImageControls($("#mcq-modal-form"));
    const filterSourceSections = () => {
      const sourceId = $("#m-source").value;
      const sectionSelect = $("#m-source-section");
      const selectedSection = sectionSelect.value;
      $$("#m-source-section option[data-source-id]").forEach((option) => {
        option.hidden = !sourceId || option.dataset.sourceId !== sourceId;
      });
      if (selectedSection && sectionSelect.selectedOptions[0]?.hidden) sectionSelect.value = "";
    };
    $("#m-source").addEventListener("change", filterSourceSections);
    $("#m-source-section").addEventListener("change", () => {
      const section = state.sources.flatMap((source) => source.sections).find((item) => item.id === $("#m-source-section").value);
      const category = sourceSectionCategory(section?.name);
      if (category) {
        if ($("#m-cat").value !== String(category.id)) $("#m-topic").value = "";
        $("#m-cat").value = String(category.id);
      }
    });
    filterSourceSections();
    $("#m-cancel").addEventListener("click", closeModal);
    $("#mcq-modal-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const options = {};
      ["A", "B", "C", "D", "E"].forEach((k) => {
        const v = $(`#m-opt-${k}`).value.trim();
        if (v) options[k] = v;
      });
      const payload = {
        category_id: $("#m-cat").value ? Number($("#m-cat").value) : null,
        source_id: $("#m-source").value || null,
        source_section_id: $("#m-source-section").value || null,
        reference_detail: $("#m-reference-detail").value.trim() || null,
        question_text: $("#m-stem").value.trim(),
        options,
        correct_option: $("#m-correct").value,
        difficulty: $("#m-diff").value,
        status: $("#m-publication-status").value === "published" ? "published" : "draft",
        publication_status: $("#m-publication-status").value,
        explanation: $("#m-exp").value.trim(),
        reference: $("#m-ref").value.trim() || null,
        option_a_explanation: $("#m-opt-exp-A").value.trim() || null,
        option_b_explanation: $("#m-opt-exp-B").value.trim() || null,
        option_c_explanation: $("#m-opt-exp-C").value.trim() || null,
        option_d_explanation: $("#m-opt-exp-D").value.trim() || null,
        option_e_explanation: $("#m-opt-exp-E").value.trim() || null,
        topic_id: $("#m-topic").value ? Number($("#m-topic").value) : null,
        subtopic: $("#m-subtopic").value.trim() || null,
        reference_book: $("#m-reference-book").value.trim() || null,
        book_edition: $("#m-book-edition").value.trim() || null,
        chapter_page: $("#m-chapter-page").value.trim() || null,
        exam_source: $("#m-exam-source").value.trim() || null,
        exam_year: $("#m-exam-year").value ? Number($("#m-exam-year").value) : null,
        author: $("#m-author").value.trim() || null,
        question_image_url: $('[data-image-control="question_image_url"]').dataset.imageUrl || null,
        explanation_image_url: $('[data-image-control="explanation_image_url"]').dataset.imageUrl || null,
      };
      if (!isEdit) payload.allow_duplicate = $("#m-allow-duplicate").checked;
      try {
        if (isEdit) {
          await api(`/api/mcqs/${mcq.id}`, { method: "PUT", body: payload });
          toast("MCQ updated.", "success");
        } else {
          await api("/api/mcqs", { method: "POST", body: payload });
          toast("MCQ created.", "success");
        }
        closeModal();
        loadBankResults();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  // ---------- View: PDF / OCR Importer ----------

  async function renderUpload() {
    const root = $("#view-root");
    try {
      state.topics = await api("/api/categories/topics");
    } catch (err) {
      state.topics = [];
      toast(`Could not load topic taxonomy: ${err.message}`, "error");
    }
    try {
      await loadSources();
    } catch (err) {
      state.sources = [];
      toast(`Could not load sources: ${err.message}`, "error");
    }
    root.innerHTML = `
      <div class="card" style="margin-bottom:20px;">
        <div class="section-header">
          <div>
            <h2>Hybrid PDF &amp; OCR MCQ Extractor</h2>
            <p class="muted" style="font-size:13.5px;margin-top:4px;">Extracts text with <strong>pypdf</strong> first and automatically switches to <strong>Tesseract OCR</strong> (+ poppler-utils) for scanned pages.</p>
          </div>
          <span class="badge badge-teal" id="ocr-cap-badge">Checking OCR…</span>
        </div>

        <div class="dropzone" id="pdf-dropzone">
          <svg viewBox="0 0 24 24" class="dropzone-icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 16V4m0 0-4 4m4-4 4 4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>
          </svg>
          <h3>Drop your Orthopaedic MCQ PDF here</h3>
          <p class="muted" style="font-size:13.5px;">or click to browse (.pdf, digital or scanned exam papers)</p>
          <input type="file" id="pdf-file-input" accept="application/pdf,.pdf" hidden />
        </div>

        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:14px;flex-wrap:wrap;">
          <label style="display:inline-flex;align-items:center;gap:8px;font-size:13.5px;font-weight:600;color:var(--text-secondary);cursor:pointer;">
            <input type="checkbox" id="force-ocr-check" /> Force Tesseract OCR on all pages (best for scanned PDFs)
          </label>
          <span class="muted" id="pdf-status-text" style="font-size:13px;"></span>
        </div>
      </div>

      <div id="pdf-staging-area"></div>

      <div class="card">
        <h3 style="margin-bottom:12px;">Recent PDF Upload History</h3>
        <div id="pdf-history-wrap" class="table-wrap"><p class="muted">Loading history…</p></div>
      </div>
    `;

    api("/api/pdf/capabilities")
      .then((cap) => {
        const badge = $("#ocr-cap-badge");
        if (badge) {
          badge.textContent = cap.ocr_available
            ? "pypdf + Tesseract OCR Ready"
            : "pypdf Ready (Install tesseract-ocr for scanned PDFs)";
          badge.className = `badge ${cap.ocr_available ? "badge-easy" : "badge-medium"}`;
        }
      })
      .catch(() => {});

    const dz = $("#pdf-dropzone");
    const input = $("#pdf-file-input");
    dz.addEventListener("click", () => input.click());
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      const file = e.dataTransfer?.files?.[0];
      if (file) uploadPdfForExtraction(file);
    });
    input.addEventListener("change", () => {
      if (input.files?.[0]) uploadPdfForExtraction(input.files[0]);
      input.value = "";
    });

    if (state.pdfStaging) renderPdfStaging();
    loadPdfHistory();
  }

  async function uploadPdfForExtraction(file) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      toast("Please choose a valid .pdf file.", "error");
      return;
    }
    const statusEl = $("#pdf-status-text");
    statusEl.textContent = `Extracting "${file.name}"… please wait.`;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("force_ocr", $("#force-ocr-check").checked ? "true" : "false");

    try {
      const data = await api("/api/pdf/extract", { method: "POST", body: fd });
      state.pdfStaging = data;
      statusEl.textContent = `Done: ${data.detected_mcq_count} MCQ(s) detected via ${data.extraction_method}.`;
      toast(`Extracted ${data.detected_mcq_count} MCQ(s) from ${data.filename}!`, "success");
      renderPdfStaging();
      loadPdfHistory();
    } catch (err) {
      statusEl.textContent = "";
      toast(err.message, "error");
    }
  }

  function renderPdfStaging() {
    const area = $("#pdf-staging-area");
    const st = state.pdfStaging;
    if (!area || !st) return;

    area.innerHTML = `
      <div class="card" style="margin-bottom:20px;">
        <div class="section-header">
          <div>
            <h3>Extraction Review: ${esc(st.filename)}</h3>
            <p class="muted" style="font-size:13px;margin-top:3px;">
              Method: <strong>${esc(st.extraction_method)}</strong> · Pages: ${st.total_pages} (pypdf: ${st.pypdf_pages}, OCR: ${st.ocr_pages}) · Detected MCQs: ${st.detected_mcq_count}
            </p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn btn-secondary btn-sm" id="btn-toggle-raw">View Raw Text</button>
            ${
              st.parsed_mcqs.length
                ? `<button type="button" class="btn btn-accent btn-sm" id="btn-import-selected">Import Selected to Bank</button>`
                : ""
            }
          </div>
        </div>
        ${(st.warnings || []).map((w) => `<div class="alert alert-warning">${esc(w)}</div>`).join("")}
        <pre id="raw-text-preview" class="hidden" style="background:var(--bg-subtle);padding:14px;border-radius:8px;max-height:260px;overflow:auto;font-family:var(--font-mono);font-size:12px;white-space:pre-wrap;margin-bottom:14px;">${esc(st.raw_text_preview || "No text extracted.")}</pre>
        ${st.parsed_mcqs.length ? `<div data-ai-staging></div>` : ""}
        ${
          st.parsed_mcqs.length
            ? st.parsed_mcqs
                .map(
                  (m, idx) => `
              <div class="staging-card" data-sidx="${idx}" data-answer-detected="${Boolean(m.answer_detected)}">
                <div class="staging-head">
                  <label style="display:inline-flex;align-items:center;gap:8px;font-weight:700;cursor:pointer;">
                    <input type="checkbox" class="st-keep" ${m.is_duplicate ? "" : "checked"} /> Question #${m.question_number || idx + 1}
                    ${m.answer_detected ? `<span class="badge badge-easy">Key: ${esc(m.correct_option)}</span>` : `<span class="badge badge-medium">Verify Key</span>`}
                    ${m.is_duplicate ? `<span class="badge badge-hard">Duplicate</span>` : ""}
                  </label>
                  <select class="input st-cat" style="max-width:260px;padding:6px 10px;">
                    <option value="" ${m.suggested_category_id == null ? "selected" : ""}>Auto-map from sub-section / choose category</option>
                    ${state.categories
                      .map((c) => `<option value="${c.id}" ${c.id === m.suggested_category_id ? "selected" : ""}>${esc(c.short_code)} · ${esc(c.name)}</option>`)
                      .join("")}
                  </select>
                  <select class="input st-source" style="max-width:220px;padding:6px 10px;">
                    <option value="">No source</option>
                    ${state.sources.map((source) => `<option value="${esc(source.id)}">${esc(source.name)}</option>`).join("")}
                  </select>
                  <select class="input st-source-section" style="max-width:260px;padding:6px 10px;">
                    <option value="">No sub-section</option>
                    ${state.sources.flatMap((source) => source.sections.map((section) => ({ ...section, source_name: source.name }))).map((section) => `<option value="${esc(section.id)}" data-source-id="${esc(section.source_id)}">${esc(section.source_name)} · ${esc(section.name)}</option>`).join("")}
                  </select>
                  <select class="input st-topic" style="max-width:260px;padding:6px 10px;">
                    <option value="">No topic</option>
                    ${state.topics.filter((topic) => topic.category_id === m.suggested_category_id).map((topic) => `<option value="${topic.id}">${topic.parent_id ? "↳ " : ""}${esc(topic.name)}</option>`).join("")}
                  </select>
                </div>
                ${(m.validation_warnings || []).map((warning) => `<div class="alert alert-warning">${esc(warning)}</div>`).join("")}
                <div class="field">
                  <label>Stem</label>
                  <textarea class="st-stem">${esc(m.question_text)}</textarea>
                </div>
                <div class="form-grid-2">
                  <div class="field"><label>Subtopic</label><input class="st-subtopic" maxlength="160" value="${esc(m.subtopic || "")}" /></div>
                  <div class="field"><label>Reference book</label><input class="st-reference-book" maxlength="255" value="${esc(m.reference_book || "")}" /></div>
                  <div class="field"><label>Book edition</label><input class="st-book-edition" maxlength="80" value="${esc(m.book_edition || "")}" /></div>
                  <div class="field"><label>Chapter / page</label><input class="st-chapter-page" maxlength="120" value="${esc(m.chapter_page || "")}" /></div>
                  <div class="field"><label>Reference detail</label><input class="st-reference-detail" maxlength="255" value="${esc(m.reference_detail || "")}" /></div>
                  <div class="field"><label>Exam source</label><input class="st-exam-source" maxlength="160" value="${esc(m.exam_source || "")}" /></div>
                  <div class="field"><label>Exam year</label><input class="st-exam-year" type="number" min="1900" max="2200" value="${esc(m.exam_year || "")}" /></div>
                  <div class="field"><label>Author</label><input class="st-author" maxlength="160" value="${esc(m.author || state.user?.full_name || "")}" /></div>
                </div>
                ${imageControl("question_image_url", "Question Image (X-ray / Clinical Photo)", m.question_image_url)}
                <div class="form-grid-2">
                  ${Object.keys(m.options || {})
                    .sort()
                    .map(
                      (k) => `
                    <div class="field">
                      <label>Option ${esc(k)}</label>
                      <input type="text" class="st-opt" data-k="${esc(k)}" value="${esc(m.options[k])}" />
                      <input type="text" class="st-opt-exp" data-k="${esc(k)}" maxlength="2000" placeholder="Option ${esc(k)} rationale (optional)" value="${esc(m[`option_${k.toLowerCase()}_explanation`] || "")}" />
                    </div>`
                    )
                    .join("")}
                  <div class="field">
                    <label>Correct Option</label>
                    <select class="st-correct">
                      ${Object.keys(m.options || {})
                        .sort()
                        .map((k) => `<option value="${esc(k)}" ${k === m.correct_option ? "selected" : ""}>${esc(k)}</option>`)
                        .join("")}
                    </select>
                  </div>
                </div>
                <div class="field">
                  <label>Explanation (Optional)</label>
                  <textarea class="st-exp" style="min-height:56px;">${esc(m.explanation || "")}</textarea>
                </div>
                ${imageControl("explanation_image_url", "Explanation Image", m.explanation_image_url)}
              </div>`
                )
                .join("")
            : `<div class="empty-state"><p>No structured MCQs were automatically parsed. Inspect the raw text above or add questions manually in the MCQ Bank.</p></div>`
        }
      </div>
    `;

    bindImageControls(area);
    $$(".staging-card", area).forEach((card) => {
      const sourceSelect = $(".st-source", card);
      const sectionSelect = $(".st-source-section", card);
      const filterSections = () => {
        $$(".st-source-section option[data-source-id]", card).forEach((option) => {
          option.hidden = !sourceSelect.value || option.dataset.sourceId !== sourceSelect.value;
        });
        if (sectionSelect.selectedOptions[0]?.hidden) sectionSelect.value = "";
      };
      sourceSelect.addEventListener("change", filterSections);
      sectionSelect.addEventListener("change", () => {
        const section = state.sources.flatMap((source) => source.sections).find((item) => item.id === sectionSelect.value);
        const category = sourceSectionCategory(section?.name);
        if (category) {
          $(".st-cat", card).value = String(category.id);
          $(".st-cat", card).dispatchEvent(new Event("change"));
        }
      });
      filterSections();
      $(".st-cat", card).addEventListener("change", (event) => {
        const categoryId = Number(event.target.value);
        const topicSelect = $(".st-topic", card);
        topicSelect.value = "";
        topicSelect.innerHTML = `<option value="">No topic</option>${state.topics.filter((topic) => topic.category_id === categoryId).map((topic) => `<option value="${topic.id}">${topic.parent_id ? "↳ " : ""}${esc(topic.name)}</option>`).join("")}`;
      });
    });
    $("#btn-toggle-raw").addEventListener("click", () => {
      $("#raw-text-preview").classList.toggle("hidden");
    });

    $("#btn-import-selected")?.addEventListener("click", async () => {
      const items = [];
      let missingCategoryRow = null;
      $$(".staging-card", area).forEach((card) => {
        const selected = $(".st-keep", card).checked;
        if (selected && !$(".st-cat", card).value && !$(".st-source-section", card).value && missingCategoryRow === null) {
          missingCategoryRow = Number(card.dataset.sidx) + 1;
        }
        const options = {};
        $$(".st-opt", card).forEach((inp) => {
          const val = inp.value.trim();
          if (val) options[inp.dataset.k] = val;
        });
        items.push({
          category_id: $(".st-cat", card).value ? Number($(".st-cat", card).value) : null,
          source_id: $(".st-source", card).value || null,
          source_section_id: $(".st-source-section", card).value || null,
          reference_detail: $(".st-reference-detail", card).value.trim() || null,
          topic_id: $(".st-topic", card).value ? Number($(".st-topic", card).value) : null,
          question_text: $(".st-stem", card).value.trim(),
          options,
          correct_option: $(".st-correct", card).value,
          explanation: $(".st-exp", card).value.trim(),
          subtopic: $(".st-subtopic", card).value.trim() || null,
          reference_book: $(".st-reference-book", card).value.trim() || null,
          book_edition: $(".st-book-edition", card).value.trim() || null,
          chapter_page: $(".st-chapter-page", card).value.trim() || null,
          exam_source: $(".st-exam-source", card).value.trim() || null,
          exam_year: $(".st-exam-year", card).value ? Number($(".st-exam-year", card).value) : null,
          author: $(".st-author", card).value.trim() || null,
          option_a_explanation: $('.st-opt-exp[data-k="A"]', card)?.value.trim() || null,
          option_b_explanation: $('.st-opt-exp[data-k="B"]', card)?.value.trim() || null,
          option_c_explanation: $('.st-opt-exp[data-k="C"]', card)?.value.trim() || null,
          option_d_explanation: $('.st-opt-exp[data-k="D"]', card)?.value.trim() || null,
          option_e_explanation: $('.st-opt-exp[data-k="E"]', card)?.value.trim() || null,
          question_image_url: $('[data-image-control="question_image_url"]', card).dataset.imageUrl || null,
          explanation_image_url: $('[data-image-control="explanation_image_url"]', card).dataset.imageUrl || null,
          difficulty: "medium",
          status: "published",
          selected,
          allow_duplicate: selected && Boolean(st.parsed_mcqs[Number(card.dataset.sidx)]?.is_duplicate),
        });
      });
      if (!items.length) {
        toast("Select at least one MCQ to import.", "error");
        return;
      }
      if (missingCategoryRow !== null) {
        toast(`Choose a category for selected MCQ row ${missingCategoryRow} before importing.`, "error");
        return;
      }
      try {
        const res = await api("/api/pdf/import", {
          method: "POST",
          body: { upload_id: st.upload_id, items },
        });
        toast(`Imported ${res.imported_count} MCQ(s); skipped ${res.skipped_duplicates} duplicate(s).`, "success");
        state.pdfStaging = null;
        area.innerHTML = "";
        loadPdfHistory();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  async function loadPdfHistory() {
    const wrap = $("#pdf-history-wrap");
    if (!wrap) return;
    try {
      const rows = await api("/api/pdf/uploads");
      if (!rows.length) {
        wrap.innerHTML = `<p class="muted">No PDFs uploaded yet.</p>`;
        return;
      }
      wrap.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Filename</th>
              <th>Method</th>
              <th>Pages</th>
              <th>Detected / Imported</th>
              <th>Status</th>
              <th>Uploaded</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map(
                (r) => `
              <tr>
                <td><strong>${esc(r.filename)}</strong></td>
                <td>${esc(r.extraction_method)}</td>
                <td class="mono">${r.total_pages} <span class="muted">(OCR: ${r.ocr_pages})</span></td>
                <td class="mono">${r.detected_mcq_count} / ${r.imported_mcq_count}</td>
                <td><span class="badge ${r.status === "completed" ? "badge-easy" : r.status === "failed" ? "badge-hard" : "badge-info"}">${esc(r.status)}</span></td>
                <td class="muted">${formatDate(r.created_at)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      `;
    } catch (err) {
      wrap.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  // ---------- View: Analytics & History ----------

  async function renderAnalytics() {
    const root = $("#view-root");
    root.innerHTML = `<div class="empty-state">Loading analytics…</div>`;
    try {
      const [overview, history] = await Promise.all([
        api("/api/analytics/overview"),
        api("/api/exams/history"),
      ]);

      root.innerHTML = `
        <div class="kpi-grid">
          <div class="kpi-card">
            <div class="kpi-label">Total Practiced</div>
            <div class="kpi-value">${overview.practiced_count}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Overall Accuracy</div>
            <div class="kpi-value">${overview.accuracy_percent}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Completed Mock Exams</div>
            <div class="kpi-value">${overview.mock_exams_taken}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Average Exam Score</div>
            <div class="kpi-value">${overview.avg_exam_score}%</div>
          </div>
        </div>

        <div class="card" style="margin-bottom:20px;">
          <h3 style="margin-bottom:12px;">Accuracy by Orthopaedic Category (All 15)</h3>
          ${(overview.category_performance || [])
            .map((c) => {
              const cls = c.attempted === 0 ? "" : c.accuracy_percent >= 70 ? "good" : c.accuracy_percent >= 50 ? "mid" : "low";
              return `
                <div class="bar-row">
                  <div><strong>${esc(c.short_code)}</strong> · ${esc(c.name)}</div>
                  <div class="bar-track"><div class="bar-fill ${cls}" style="width:${c.accuracy_percent}%;"></div></div>
                  <div class="mono" style="text-align:right;">${c.attempted ? `${c.accuracy_percent}%` : "—"}</div>
                </div>`;
            })
            .join("")}
        </div>

        <div class="card">
          <h3 style="margin-bottom:12px;">Mock Exam Attempt History</h3>
          ${
            history.length
              ? `
            <div class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr><th>Exam</th><th>Status</th><th>Score</th><th>Time Spent</th><th>Date</th><th></th></tr>
                </thead>
                <tbody>
                  ${history
                    .map(
                      (h) => `
                    <tr>
                      <td><strong>${esc(h.title)}</strong></td>
                      <td><span class="badge ${h.status === "completed" ? "badge-easy" : "badge-info"}">${esc(h.status)}</span></td>
                      <td class="mono">${h.correct_count}/${h.total_questions} (${h.score_percent}%)</td>
                      <td class="mono">${formatTime(h.time_spent_seconds)}</td>
                      <td class="muted">${formatDate(h.started_at)}</td>
                      <td>${h.status === "completed" ? `<button type="button" class="btn btn-sm btn-secondary" data-view-exam="${h.id}">Review</button>` : ""}</td>
                    </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
              : `<p class="muted">You haven't taken a mock exam yet. Launch one from the Mock Exam tab!</p>`
          }
        </div>
      `;

      $$("[data-view-exam]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          try {
            const res = await api(`/api/exams/${btn.dataset.viewExam}`);
            state.exam.result = res;
            state.exam.active = false;
            navigate("/exam");
          } catch (err) {
            toast(err.message, "error");
          }
        })
      );
    } catch (err) {
      root.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  // ---------- View: Admin & RBAC ----------

  async function renderAdmin() {
    const root = $("#view-root");
    root.innerHTML = `<div class="empty-state">Loading user directory &amp; audit logs…</div>`;
    try {
      const [users, logs] = await Promise.all([api("/api/admin/users"), api("/api/admin/audit-logs")]);
      root.innerHTML = `
        <div class="card" style="margin-bottom:20px;">
          <div class="section-header">
            <div>
              <h3>User Accounts &amp; RBAC Roles</h3>
              <p class="muted" style="font-size:13px;">Super Admin can promote Readers to Authorized Editors, create accounts, or deactivate access.</p>
            </div>
            <button type="button" class="btn btn-primary btn-sm" id="btn-add-user">+ Add User</button>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Last Login</th><th></th></tr>
              </thead>
              <tbody>
                ${users
                  .map(
                    (u) => `
                  <tr>
                    <td><strong>${esc(u.full_name)}</strong>${u.institution ? `<div class="muted" style="font-size:12px;">${esc(u.institution)}</div>` : ""}</td>
                    <td>${esc(u.email)}</td>
                    <td>
                      <select class="input" data-user-role="${u.id}" style="padding:5px 8px;min-width:150px;">
                        <option value="reader" ${u.role === "reader" ? "selected" : ""}>Reader</option>
                        <option value="authorized_editor" ${u.role === "authorized_editor" ? "selected" : ""}>Authorized Editor</option>
                        <option value="super_admin" ${u.role === "super_admin" ? "selected" : ""}>Super Admin</option>
                      </select>
                    </td>
                    <td>
                      <button type="button" class="btn btn-sm ${u.is_active ? "btn-secondary" : "btn-danger"}" data-user-toggle="${u.id}" data-active="${u.is_active}">
                        ${u.is_active ? "Active" : "Disabled"}
                      </button>
                    </td>
                    <td class="muted">${formatDate(u.last_login_at)}</td>
                    <td>
                      ${u.id !== state.user.id ? `<button type="button" class="btn btn-sm btn-danger" data-user-del="${u.id}">Delete</button>` : `<span class="muted" style="font-size:12px;">You</span>`}
                    </td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card taxonomy-admin-card">
          <div class="section-header"><div><h3>Orthopaedic subjects &amp; taxonomy</h3><p class="muted">Add subjects, topics, and subtopics without removing existing categories.</p></div></div>
          <form id="new-subject-form" class="form-grid-2 taxonomy-create-form">
            <div class="field"><label for="subject-name">New subject</label><input id="subject-name" required minlength="2" maxlength="120" placeholder="e.g. Paediatric Spine" /></div>
            <div class="field"><label for="subject-code">Short code</label><input id="subject-code" required minlength="2" maxlength="12" placeholder="e.g. PSP" /></div>
            <div class="field"><label for="subject-description">Description</label><input id="subject-description" maxlength="4000" /></div>
            <button type="submit" class="btn btn-primary">Add subject</button>
          </form>
          <form id="new-topic-form" class="form-grid-2 taxonomy-create-form">
            <div class="field"><label for="topic-subject">Subject</label><select id="topic-subject" required>${state.categories.map((category) => `<option value="${category.id}">${esc(category.short_code)} · ${esc(category.name)}</option>`).join("")}</select></div>
            <div class="field"><label for="topic-parent">Parent topic (select for subtopic)</label><select id="topic-parent"><option value="">Create top-level topic</option>${state.topics.filter((topic) => topic.parent_id === null).map((topic) => `<option value="${topic.id}">${esc(topic.name)}</option>`).join("")}</select></div>
            <div class="field"><label for="topic-name">Topic / subtopic name</label><input id="topic-name" required minlength="2" maxlength="160" /></div>
            <div class="field"><label for="topic-description">Description</label><input id="topic-description" maxlength="4000" /></div>
            <button type="submit" class="btn btn-secondary">Add topic</button>
          </form>
          <div id="taxonomy-topic-list" class="taxonomy-topic-list">${state.topics.map((topic) => `<span class="taxonomy-chip">${esc(state.categories.find((category) => category.id === topic.category_id)?.short_code || "")} · ${topic.parent_id ? "↳ " : ""}${esc(topic.name)}</span>`).join("") || `<span class="muted">No topics created yet.</span>`}</div>
        </div>

        <div class="card">
          <h3 style="margin-bottom:12px;">Open MCQ Reports</h3>
          <div id="admin-mcq-reports"><p class="muted">Loading reports…</p></div>
        </div>

        <div class="card">
          <h3 style="margin-bottom:12px;">Recent Audit Activity</h3>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Action</th><th>Actor</th><th>Target</th><th>When</th></tr></thead>
              <tbody>
                ${logs
                  .map(
                    (l) => `
                  <tr>
                    <td><span class="badge badge-info">${esc(l.action)}</span></td>
                    <td>${esc(l.actor_email || "system")}</td>
                    <td class="mono muted">${esc(l.target_type || "")} ${esc((l.target_id || "").slice(0, 8))}</td>
                    <td class="muted">${formatDate(l.created_at)}</td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>
      `;

      $("#btn-add-user").addEventListener("click", openCreateUserModal);
      $("#new-subject-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        try {
          await api("/api/categories", { method: "POST", body: {
            name: $("#subject-name").value.trim(),
            short_code: $("#subject-code").value.trim().toUpperCase(),
            description: $("#subject-description").value.trim(),
          } });
          toast("Subject added.", "success");
          state.categories = await api("/api/categories");
          state.topics = await api("/api/categories/topics");
          renderAdmin();
        } catch (err) {
          toast(err.message, "error");
        }
      });
      $("#new-topic-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        try {
          await api("/api/categories/topics", { method: "POST", body: {
            category_id: Number($("#topic-subject").value),
            parent_id: $("#topic-parent").value ? Number($("#topic-parent").value) : null,
            name: $("#topic-name").value.trim(),
            description: $("#topic-description").value.trim(),
          } });
          toast("Topic added.", "success");
          state.topics = await api("/api/categories/topics");
          renderAdmin();
        } catch (err) {
          toast(err.message, "error");
        }
      });
      loadAdminMcqReports();

      $$("[data-user-role]").forEach((sel) =>
        sel.addEventListener("change", async () => {
          try {
            await api(`/api/admin/users/${sel.dataset.userRole}`, {
              method: "PATCH",
              body: { role: sel.value },
            });
            toast("User role updated.", "success");
          } catch (err) {
            toast(err.message, "error");
            renderAdmin();
          }
        })
      );
      $$("[data-user-toggle]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          const isActive = btn.dataset.active === "true";
          try {
            await api(`/api/admin/users/${btn.dataset.userToggle}`, {
              method: "PATCH",
              body: { is_active: !isActive },
            });
            toast(!isActive ? "Account activated." : "Account disabled.", "success");
            renderAdmin();
          } catch (err) {
            toast(err.message, "error");
          }
        })
      );
      $$("[data-user-del]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          if (!window.confirm("Permanently delete this user account?")) return;
          try {
            await api(`/api/admin/users/${btn.dataset.userDel}`, { method: "DELETE" });
            toast("User deleted.", "success");
            renderAdmin();
          } catch (err) {
            toast(err.message, "error");
          }
        })
      );
    } catch (err) {
      root.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  async function loadAdminMcqReports() {
    const wrap = $("#admin-mcq-reports");
    if (!wrap) return;
    try {
      const reports = await api("/api/mcqs/governance/reports");
      wrap.innerHTML = reports.length ? reports.map((report) => `
        <article class="report-review-item">
          <div><strong>${esc(report.reason.replaceAll("_", " "))}</strong><p>${esc(report.details || "No additional details.")}</p><small class="muted">MCQ ${esc(report.mcq_id)} · ${formatDate(report.created_at)}</small></div>
          <button type="button" class="btn btn-secondary btn-sm" data-resolve-report="${esc(report.id)}">Resolve</button>
        </article>`).join("") : `<p class="muted">No open reports.</p>`;
      $$("[data-resolve-report]", wrap).forEach((button) => button.addEventListener("click", async () => {
        const resolution = window.prompt("Add resolution notes:");
        if (!resolution) return;
        try {
          await api(`/api/mcqs/governance/reports/${button.dataset.resolveReport}`, {
            method: "PATCH",
            body: { status: "resolved", resolution },
          });
          toast("Report resolved.", "success");
          loadAdminMcqReports();
        } catch (err) {
          toast(err.message, "error");
        }
      }));
    } catch (err) {
      wrap.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
    }
  }

  function openCreateUserModal() {
    openModal(
      "Create User Account",
      `
      <form id="admin-user-form">
        <div class="field"><label>Full Name</label><input type="text" id="au-name" required minlength="2" /></div>
        <div class="field"><label>Email</label><input type="email" id="au-email" required /></div>
        <div class="field"><label>Temporary Password</label><input type="password" id="au-pass" required minlength="8" /></div>
        <div class="field">
          <label>Role</label>
          <select id="au-role">
            <option value="reader">Reader</option>
            <option value="authorized_editor">Authorized Editor</option>
            <option value="super_admin">Super Admin</option>
          </select>
        </div>
        <div class="field"><label>Institution (Optional)</label><input type="text" id="au-inst" /></div>
        <div style="display:flex;justify-content:flex-end;gap:10px;">
          <button type="button" class="btn btn-secondary" id="au-cancel">Cancel</button>
          <button type="submit" class="btn btn-primary">Create User</button>
        </div>
      </form>`
    );
    $("#au-cancel").addEventListener("click", closeModal);
    $("#admin-user-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/admin/users", {
          method: "POST",
          body: {
            full_name: $("#au-name").value.trim(),
            email: $("#au-email").value.trim(),
            password: $("#au-pass").value,
            role: $("#au-role").value,
            institution: $("#au-inst").value.trim() || null,
          },
        });
        closeModal();
        toast("User created.", "success");
        renderAdmin();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  // ---------- Event Wiring & Init ----------

  function bindStaticEvents() {
    $$(".auth-tab").forEach((b) => b.addEventListener("click", () => switchAuthTab(b.dataset.authTab)));

    $("#form-login").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/login", {
          method: "POST",
          body: { email: $("#login-email").value.trim(), password: $("#login-password").value },
        });
        state.user = res.user;
        toast(`Welcome, ${state.user.full_name}!`, "success");
        enterApp("/");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("#form-register").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/register", {
          method: "POST",
          body: {
            full_name: $("#reg-name").value.trim(),
            email: $("#reg-email").value.trim(),
            institution: $("#reg-institution").value.trim() || null,
            password: $("#reg-password").value,
          },
        });
        state.user = res.user;
        toast("Reader account created!", "success");
        enterApp("/");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("#form-setup").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/setup-admin", {
          method: "POST",
          body: {
            full_name: $("#setup-name").value.trim(),
            email: $("#setup-email").value.trim(),
            password: $("#setup-password").value,
          },
        });
        state.user = res.user;
        toast("Super Admin initialized!", "success");
        enterApp("/");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $$(".nav-item[data-route], .bnav-item[data-route]").forEach((btn) =>
      btn.addEventListener("click", () => navigate(btn.dataset.route))
    );

    $("#btn-logout").addEventListener("click", handleLogout);
    $("#btn-logout-mobile").addEventListener("click", handleLogout);
    $("#btn-theme-toggle").addEventListener("click", toggleTheme);

    $("#modal-close").addEventListener("click", closeModal);
    $("#modal-backdrop").addEventListener("click", (e) => {
      if (e.target.id === "modal-backdrop") closeModal();
    });
    document.addEventListener("click", (e) => {
      const image = e.target.closest("[data-image-zoom]");
      if (!image) return;
      openModal("Clinical Image", `<img class="lightbox-image" src="${esc(image.src)}" alt="${esc(image.alt)}" />`);
    });

    window.addEventListener("popstate", () => {
      if (!state.user) return;
      if (pendingRouteNavigation !== null) {
        const route = pendingRouteNavigation;
        pendingRouteNavigation = null;
        window.history.replaceState(
          { romRoute: route, romTopLevel: true },
          "",
          route
        );
        navigate(route, false);
        return;
      }
      if (state.practice.active) {
        state.practice.active = false;
        window.history.replaceState({ romRoute: "/practice", romTopLevel: true }, "", "/practice");
        navigate("/practice", false);
        return;
      }
      if (state.exam.active) {
        stopExamTimer();
        state.exam.active = false;
        window.history.replaceState({ romRoute: "/exam", romTopLevel: true }, "", "/exam");
        navigate("/exam", false);
        return;
      }
      if (state.route === "/exam" && state.exam.result) {
        state.exam.result = null;
        navigate("/exam", false);
        return;
      }
      const previousRoute = window.history.state?.romRoute || window.location.pathname;
      if (state.route !== "/" && previousRoute !== "/") {
        window.history.replaceState({ romRoute: "/", romTopLevel: true }, "", "/");
        navigate("/", false);
        return;
      }
      navigate(previousRoute, false);
    });

    const appShell = $("#app-shell");
    if (appShell) {
      new MutationObserver(updateHomeOnlySectionVisibility).observe(appShell, {
        childList: true,
        subtree: true,
      });
    }
    updateHomeOnlySectionVisibility();

    // Keyboard shortcuts in Practice Mode
    window.addEventListener("keydown", (e) => {
      if (!state.user || state.route !== "/practice" || !state.practice.active) return;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
      const k = e.key.toUpperCase();
      if (["A", "B", "C", "D", "E"].includes(k)) {
        const q = state.practice.items[state.practice.idx];
        if (q && q.options && q.options[k]) choosePracticeOption(k);
      } else if (e.key === "ArrowRight") {
        state.practice.idx++;
        renderPracticeRunner();
      } else if (e.key === "ArrowLeft" && state.practice.idx > 0) {
        state.practice.idx--;
        renderPracticeRunner();
      }
    });
  }

  async function boot() {
    initTheme();
    initPWA();
    bindStaticEvents();

    const dbOk = await checkHealth();
    const path = window.location.pathname;
    if (!dbOk) {
      showAuthScreen("login");
      return;
    }
    try {
      const session = await api("/api/auth/session");
      if (session.authenticated && session.user) {
        state.user = session.user;
        await enterApp(path === "/login" ? "/" : path);
      } else {
        showAuthScreen("login");
        await checkSetupStatus();
      }
    } catch {
      showAuthScreen("login");
      await checkSetupStatus();
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();