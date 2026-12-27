
  async function switchTab(tab) {
    state.tab = tab; state.activeCollection = null;
    if (["bookmarks", "incorrect", "difficult", "notes", "due", "recent"].includes(tab)) {
      state.bucketItems = (await callApi(`/api/learning/items/${tab}`)).items || [];
    } else if (tab === "collections") {
      state.collections = await callApi("/api/learning/collections");
    } else if (tab === "saved-exams") {
      state.savedExams = await callApi("/api/learning/saved-exams");
    }
    renderHubView();
  }

  function renderItemCards(items) {
    if (!items.length) return `<div class="empty-state">No MCQs in this section yet.</div>`;
    return `<div style="display:grid;gap:12px;">${items.map((m) => `
      <div class="card">
        <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
          <span class="badge">${esc(m.category_name)} • ${esc(m.difficulty)}</span>
          <div style="display:flex;gap:6px;">
            <button type="button" class="btn btn-sm btn-toggle-diff" data-id="${esc(m.id)}">${m.spaced_repetition && m.spaced_repetition.is_difficult ? "★ Difficult" : "☆ Difficult"}</button>
            <button type="button" class="btn btn-sm btn-edit-note" data-id="${esc(m.id)}" data-note="${esc(m.note_text || "")}">Note</button>
          </div>
        </div>
        <div style="font-weight:600;margin-bottom:6px;">${esc(m.question_text)}</div>
        <div class="muted" style="font-size:0.9rem;">Answer: <strong>${esc(m.correct_option)}</strong> — ${esc((m.options || {})[m.correct_option] || "")}</div>
        ${m.note_text ? `<div style="margin-top:8px;padding:8px;border-radius:6px;background:var(--surface-alt,#f1f5f9);font-size:0.9rem;">📝 ${esc(m.note_text)}</div>` : ""}
      </div>`).join("")}</div>`;
  }

  function renderHubView() {
    const root = document.getElementById("view-root"), d = state.dashboard;
    if (!d) return;
    const c = d.counts, p = d.preferences;
    const tabs = [
      ["overview", "Schedule & History"], ["due", `Due (${c.due_revision})`], ["bookmarks", `Bookmarks (${c.bookmarks})`],
      ["incorrect", `Incorrect (${c.incorrect})`], ["difficult", `Difficult (${c.difficult})`], ["notes", `Notes (${c.notes})`],
      ["collections", `Collections (${c.collections})`], ["recent", `Recent (${c.recent_attempted})`], ["saved-exams", `Saved Exams (${c.saved_exams})`],
    ];
    let body = "";
    if (state.tab === "overview") {
      body = `<div style="display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));">
        <div class="card"><h3>My Revision Schedule</h3>${(d.revision_schedule || []).length ? d.revision_schedule.map((r) => `<div style="padding:8px 0;border-bottom:1px solid var(--border,#e2e8f0);"><div style="font-weight:600;font-size:0.92rem;">${esc(r.question_text.slice(0, 90))}…</div><div class="muted" style="font-size:0.82rem;">${esc(r.category_name)} • ${r.is_due ? "<strong style='color:#dc2626;'>Due Now</strong>" : new Date(r.next_review_at).toLocaleDateString()} (${r.interval_days}d)</div></div>`).join("") : `<p class="muted">Review MCQs to populate your schedule.</p>`}</div>
        <div class="card"><h3>Spaced Repetition Intervals</h3><form id="form-sr-prefs" style="display:grid;gap:10px;margin-top:8px;">
          <label>Incorrect (days) <input type="number" id="pref-inc" min="1" max="365" value="${p.incorrect_interval_days}" /></label>
          <label>Correct &amp; Uncertain (days) <input type="number" id="pref-unc" min="1" max="365" value="${p.uncertain_interval_days}" /></label>
          <label>Correct &amp; Confident (days) <input type="number" id="pref-con" min="1" max="365" value="${p.confident_interval_days}" /></label>
          <label>Daily Goal <input type="number" id="pref-goal" min="1" max="500" value="${p.daily_goal_mcqs}" /></label>
          <button type="submit" class="btn btn-primary">Save Intervals</button></form></div>
        <div class="card"><h3>My Learning History</h3>${(d.learning_history || []).length ? d.learning_history.map((h) => `<div style="padding:8px 0;border-bottom:1px solid var(--border,#e2e8f0);"><div style="font-weight:600;font-size:0.92rem;">${esc(h.title || "Exam")}</div><div class="muted" style="font-size:0.82rem;">${esc(h.status)} • ${h.score_percent}% (${h.correct_count}/${h.total_questions})</div></div>`).join("") : `<p class="muted">No exam sessions yet.</p>`}</div>
      </div>`;
    } else if (state.tab === "collections") {
      body = `<div class="card" style="margin-bottom:14px;"><h3>New Collection</h3><form id="form-new-col" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;"><input type="text" id="col-name" placeholder="Collection name" required style="flex:1;" /><input type="text" id="col-desc" placeholder="Description" style="flex:1;" /><button type="submit" class="btn btn-primary">Create</button></form></div>` +
        (state.activeCollection ? `<div class="card" style="margin-bottom:12px;display:flex;justify-content:space-between;"><h3>${esc(state.activeCollection.collection.name)}</h3><button type="button" class="btn btn-sm" id="btn-close-col">Back</button></div>${renderItemCards(state.activeCollection.items || [])}` :
          `<div style="display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));">${state.collections.length ? state.collections.map((col) => `<div class="card"><h4>${esc(col.name)}</h4><p class="muted">${esc(col.description || "")}</p><div style="display:flex;justify-content:space-between;margin-top:10px;"><span class="badge">${col.item_count} MCQs</span><div><button type="button" class="btn btn-sm btn-open-col" data-id="${esc(col.id)}">Open</button> <button type="button" class="btn btn-sm btn-danger btn-del-col" data-id="${esc(col.id)}">Del</button></div></div></div>`).join("") : `<div class="empty-state">No collections yet.</div>`}</div>`);
    } else if (state.tab === "saved-exams") {
      body = `<div class="card" style="margin-bottom:14px;"><h3>Save Exam Template</h3><form id="form-new-saved-exam" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;"><input type="text" id="se-title" placeholder="Exam title" required style="flex:1;" /><input type="number" id="se-count" min="1" max="200" value="20" style="width:80px;" /><input type="number" id="se-mins" min="1" max="300" placeholder="Mins" style="width:80px;" /><button type="submit" class="btn btn-primary">Save</button></form></div>
        <div style="display:grid;gap:12px;">${state.savedExams.length ? state.savedExams.map((se) => `<div class="card" style="display:flex;justify-content:space-between;align-items:center;"><div><strong>${esc(se.title)}</strong><div class="muted">${se.question_count} MCQs ${se.duration_minutes ? "• " + se.duration_minutes + "m" : ""}</div></div><button type="button" class="btn btn-danger btn-sm btn-del-se" data-id="${esc(se.id)}">Delete</button></div>`).join("") : `<div class="empty-state">No saved exams yet.</div>`}</div>`;
    } else {
      body = renderItemCards(state.bucketItems);
    }
    root.innerHTML = `<div class="card" style="margin-bottom:16px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;"><div><h2 style="margin-bottom:4px;">Personal Learning Centre</h2><p class="muted">${c.due_revision} due • ${c.mastered} mastered</p></div><button type="button" class="btn btn-primary btn-lg" id="btn-start-due-rev">Start Due Revision (${c.due_revision})</button></div><div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px;">${tabs.map(([id, lbl]) => `<button type="button" class="btn btn-sm ${state.tab === id ? "btn-primary" : ""}" data-lhub-tab="${id}">${lbl}</button>`).join("")}</div>${body}`;

    document.getElementById("btn-start-due-rev").onclick = startDueRevision;
    document.querySelectorAll("[data-lhub-tab]").forEach((b) => (b.onclick = () => switchTab(b.dataset.lhubTab)));
    const pf = document.getElementById("form-sr-prefs");
    if (pf) pf.onsubmit = async (e) => { e.preventDefault(); await callApi("/api/learning/preferences", { method: "PUT", body: JSON.stringify({ incorrect_interval_days: +document.getElementById("pref-inc").value, uncertain_interval_days: +document.getElementById("pref-unc").value, confident_interval_days: +document.getElementById("pref-con").value, daily_goal_mcqs: +document.getElementById("pref-goal").value }) }); notify("Intervals saved", "success"); await loadDashboard(); renderHubView(); };
    const cf = document.getElementById("form-new-col");
    if (cf) cf.onsubmit = async (e) => { e.preventDefault(); await callApi("/api/learning/collections", { method: "POST", body: JSON.stringify({ name: document.getElementById("col-name").value, description: document.getElementById("col-desc").value }) }); notify("Collection created", "success"); await loadDashboard(); await switchTab("collections"); };
    document.querySelectorAll(".btn-open-col").forEach((b) => (b.onclick = async () => { state.activeCollection = await callApi(`/api/learning/collections/${encodeURIComponent(b.dataset.id)}/items`); renderHubView(); }));
    const cc = document.getElementById("btn-close-col"); if (cc) cc.onclick = () => { state.activeCollection = null; renderHubView(); };
    document.querySelectorAll(".btn-del-col").forEach((b) => (b.onclick = async () => { await callApi(`/api/learning/collections/${encodeURIComponent(b.dataset.id)}`, { method: "DELETE" }); await loadDashboard(); await switchTab("collections"); }));
    const sf = document.getElementById("form-new-saved-exam");
    if (sf) sf.onsubmit = async (e) => { e.preventDefault(); const m = document.getElementById("se-mins").value; await callApi("/api/learning/saved-exams", { method: "POST", body: JSON.stringify({ title: document.getElementById("se-title").value, question_count: +document.getElementById("se-count").value, duration_minutes: m ? +m : null }) }); notify("Saved exam template", "success"); await loadDashboard(); await switchTab("saved-exams"); };
    document.querySelectorAll(".btn-del-se").forEach((b) => (b.onclick = async () => { await callApi(`/api/learning/saved-exams/${encodeURIComponent(b.dataset.id)}`, { method: "DELETE" }); await loadDashboard(); await switchTab("saved-exams"); }));
    document.querySelectorAll(".btn-toggle-diff").forEach((b) => (b.onclick = async () => { await callApi(`/api/learning/difficult/${encodeURIComponent(b.dataset.id)}/toggle`, { method: "POST" }); await loadDashboard(); await switchTab(state.tab); }));
    document.querySelectorAll(".btn-edit-note").forEach((b) => (b.onclick = async () => { const t = window.prompt("Private note:", b.dataset.note || ""); if (t === null) return; await callApi(`/api/learning/notes/${encodeURIComponent(b.dataset.id)}`, { method: "PUT", body: JSON.stringify({ note_text: t }) }); notify("Note saved", "success"); await loadDashboard(); await switchTab(state.tab); }));
  }

  async function renderLearningHub() {
    const root = document.getElementById("view-root"), t = document.getElementById("topbar-title");
    if (t) t.textContent = "Personal Learning Centre";
    if (!root) return;
    root.innerHTML = `<div class="empty-state">Loading Personal Learning Centre…</div>`;
    try { await loadDashboard(); renderHubView(); } catch (e) { root.innerHTML = `<div class="alert alert-danger">${esc(e.message)}</div>`; }
  }
  window.renderLearningHub = renderLearningHub;
})();
