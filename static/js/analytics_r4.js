/* R4 Performance Analytics Dashboard (100% real PostgreSQL metrics) */
(function () {
  "use strict";

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtDuration(sec) {
    const s = Math.max(0, Math.round(Number(sec || 0)));
    if (s < 60) return `${s}s`;
    const mins = Math.floor(s / 60);
    if (mins < 60) return `${mins}m ${s % 60}s`;
    const hrs = Math.floor(mins / 60);
    return `${hrs}h ${mins % 60}m`;
  }

  async function callApi(url) {
    if (typeof window.api === "function") return await window.api(url);
    const token = localStorage.getItem("rom_token") || localStorage.getItem("access_token") || "";
    const headers = { "Content-Type": "application/json" };
    if (token) headers["Authorization"] = "Bearer " + token;
    const res = await fetch(url, { headers });
    if (!res.ok) throw new Error(await res.text());
    return await res.json();
  }

  function barHtml(pct, color = "#2563eb") {
    const clamped = Math.max(0, Math.min(100, Number(pct || 0)));
    return `<div style="height:8px;background:var(--border,#e2e8f0);border-radius:999px;overflow:hidden;margin-top:4px;">
      <div style="width:${clamped}%;height:100%;background:${color};border-radius:999px;"></div>
    </div>`;
  }

  async function renderPerformanceAnalytics() {
    const root = document.getElementById("view-root");
    const titleEl = document.getElementById("topbar-title");
    if (titleEl) titleEl.textContent = "Performance Analytics";
    if (!root) return;

    root.innerHTML = `<div class="empty-state">Loading Performance Analytics…</div>`;
    try {
      const d = await callApi("/api/analytics/performance");
      const ratio = d.ratio || { correct: 0, incorrect: 0, skipped: 0 };
      const st = d.study_time || { total_seconds: 0, avg_response_seconds: 0 };
      const att = d.attempt_distinction || {
        first_attempt: { attempted: 0, correct: 0, accuracy_percent: 0 },
        repeat_attempt: { attempted: 0, correct: 0, accuracy_percent: 0 },
      };
      const imp = d.improvement || { recent_7d_accuracy: 0, prior_7d_accuracy: 0, delta_percent: 0 };
      const deltaSign = imp.delta_percent > 0 ? `+${imp.delta_percent}%` : `${imp.delta_percent}%`;

      root.innerHTML = `
        <div class="kpi-grid" style="margin-bottom:16px;">
          <div class="kpi-card">
            <div class="kpi-label">Total Attempted</div>
            <div class="kpi-value">${d.practiced_count}</div>
            <div class="muted" style="font-size:0.8rem;">${d.unique_mcqs_attempted} unique MCQs</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Overall Accuracy</div>
            <div class="kpi-value">${d.accuracy_percent}%</div>
            <div class="muted" style="font-size:0.8rem;">7d trend: ${deltaSign}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Correct / Wrong / Skipped</div>
            <div class="kpi-value" style="font-size:1.15rem;">${ratio.correct} / ${ratio.incorrect} / ${ratio.skipped}</div>
            <div class="muted" style="font-size:0.8rem;">Real attempt outcomes</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Study &amp; Response Time</div>
            <div class="kpi-value" style="font-size:1.15rem;">${fmtDuration(st.total_seconds)}</div>
            <div class="muted" style="font-size:0.8rem;">Avg ${st.avg_response_seconds}s / MCQ</div>
          </div>
        </div>

        <div style="display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));margin-bottom:16px;">
          <div class="card">
            <h3>First-Attempt vs Repeat-Attempt</h3>
            <div style="margin-top:10px;">
              <div style="display:flex;justify-content:space-between;">
                <span><strong>First Attempt</strong> (${att.first_attempt.correct}/${att.first_attempt.attempted})</span>
                <strong>${att.first_attempt.accuracy_percent}%</strong>
              </div>
              ${barHtml(att.first_attempt.accuracy_percent, "#2563eb")}
            </div>
            <div style="margin-top:12px;">
              <div style="display:flex;justify-content:space-between;">
                <span><strong>Repeat Attempt</strong> (${att.repeat_attempt.correct}/${att.repeat_attempt.attempted})</span>
                <strong>${att.repeat_attempt.accuracy_percent}%</strong>
              </div>
              ${barHtml(att.repeat_attempt.accuracy_percent, "#16a34a")}
            </div>
          </div>

          <div class="card">
            <h3>Strongest &amp; Weakest Subjects</h3>
            <div style="margin-top:8px;">
              <div style="font-weight:600;color:#16a34a;margin-bottom:4px;">Strongest Subjects</div>
              ${(d.strongest_subjects || []).length ? d.strongest_subjects.map((s) => `<div style="font-size:0.9rem;">• ${esc(s.name)}: <strong>${s.accuracy_percent}%</strong> (${s.correct}/${s.attempted})</div>`).join("") : `<div class="muted">No attempts yet</div>`}
            </div>
            <div style="margin-top:10px;">
              <div style="font-weight:600;color:#dc2626;margin-bottom:4px;">Needs Focus (Weakest)</div>
              ${(d.weakest_subjects || []).length ? d.weakest_subjects.map((s) => `<div style="font-size:0.9rem;">• ${esc(s.name)}: <strong>${s.accuracy_percent}%</strong> (${s.correct}/${s.attempted})</div>`).join("") : `<div class="muted">No attempts yet</div>`}
            </div>
          </div>

          <div class="card">
            <h3>Revision Recommendations (R3)</h3>
            ${(d.recommendations || []).map((rec) => `
              <div style="padding:8px 0;border-bottom:1px solid var(--border,#e2e8f0);">
                <div style="font-weight:600;font-size:0.92rem;">${esc(rec.title)}</div>
                <div class="muted" style="font-size:0.82rem;margin:3px 0 6px;">${esc(rec.detail)}</div>
                <button type="button" class="btn btn-sm btn-primary r4-nav-btn" data-route="${esc(rec.action_route)}">${esc(rec.action_label)}</button>
              </div>
            `).join("")}
          </div>
        </div>

        <div style="display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));margin-bottom:16px;">
          <div class="card">
            <h3>Daily Progress (Last 14 Days)</h3>
            <div style="display:flex;align-items:flex-end;gap:4px;height:110px;margin-top:12px;">
              ${(d.daily_trend || []).map((day) => {
                const h = day.attempted ? Math.max(12, day.accuracy_percent) : 4;
                const bg = day.attempted ? (day.accuracy_percent >= 70 ? "#16a34a" : "#2563eb") : "var(--border,#cbd5e1)";
                return `<div title="${esc(day.date)}: ${day.correct}/${day.attempted} (${day.accuracy_percent}%)" style="flex:1;height:${h}%;background:${bg};border-radius:4px 4px 0 0;"></div>`;
              }).join("")}
            </div>
            <div class="muted" style="font-size:0.8rem;margin-top:6px;">Hover/tap bars for daily accuracy • 7d prior: ${imp.prior_7d_accuracy}% → recent 7d: ${imp.recent_7d_accuracy}%</div>
          </div>

          <div class="card">
            <h3>Weekly Progress (Last 8 Weeks)</h3>
            <div style="display:grid;gap:6px;margin-top:8px;">
              ${(d.weekly_trend || []).map((wk) => `
                <div>
                  <div style="display:flex;justify-content:space-between;font-size:0.85rem;">
                    <span>Wk of ${esc(wk.week_start)}</span>
                    <span>${wk.correct}/${wk.attempted} (${wk.accuracy_percent}%)</span>
                  </div>
                  ${barHtml(wk.accuracy_percent, "#0284c7")}
                </div>
              `).join("")}
            </div>
          </div>

          <div class="card">
            <h3>Difficulty-Wise Accuracy</h3>
            <div style="display:grid;gap:10px;margin-top:10px;">
              ${(d.difficulty_performance || []).map((df) => `
                <div>
                  <div style="display:flex;justify-content:space-between;text-transform:capitalize;">
                    <span><strong>${esc(df.difficulty)}</strong> (${df.correct}/${df.attempted})</span>
                    <strong>${df.accuracy_percent}%</strong>
                  </div>
                  ${barHtml(df.accuracy_percent, df.difficulty === "hard" ? "#dc2626" : df.difficulty === "medium" ? "#d97706" : "#16a34a")}
                </div>
              `).join("")}
            </div>
          </div>
        </div>

        <div style="display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));margin-bottom:16px;">
          <div class="card">
            <h3>Subject-Wise Performance (First vs Repeat)</h3>
            <div style="display:grid;gap:10px;margin-top:10px;max-height:360px;overflow:auto;">
              ${(d.category_performance || []).map((cat) => `
                <div>
                  <div style="display:flex;justify-content:space-between;font-size:0.9rem;">
                    <span><strong>${esc(cat.name)}</strong> (${cat.correct}/${cat.attempted})</span>
                    <strong>${cat.accuracy_percent}%</strong>
                  </div>
                  ${barHtml(cat.accuracy_percent, "#2563eb")}
                  <div class="muted" style="font-size:0.78rem;margin-top:2px;">1st Attempt: ${cat.first_attempt_accuracy}% • Repeat: ${cat.repeat_attempt_accuracy}%</div>
                </div>
              `).join("")}
            </div>
          </div>

          <div class="card">
            <h3>Topic-Wise Performance</h3>
            <div style="display:grid;gap:8px;margin-top:10px;max-height:360px;overflow:auto;">
              ${(d.topic_performance || []).length ? d.topic_performance.map((tp) => `
                <div>
                  <div style="display:flex;justify-content:space-between;font-size:0.88rem;">
                    <span><strong>${esc(tp.topic)}</strong> <span class="muted">(${esc(tp.category_name)})</span></span>
                    <span>${tp.correct}/${tp.attempted} (${tp.accuracy_percent}%)</span>
                  </div>
                  ${barHtml(tp.accuracy_percent, "#7c3aed")}
                </div>
              `).join("") : `<p class="muted">Attempt MCQs across topics to populate topic-level accuracy.</p>`}
            </div>
          </div>
        </div>

        <div class="card">
          <h3>Complete Examination History</h3>
          ${(d.recent_exams || []).length ? `
            <div style="overflow-x:auto;margin-top:8px;">
              <table style="width:100%;border-collapse:collapse;font-size:0.9rem;">
                <thead>
                  <tr style="text-align:left;border-bottom:1px solid var(--border,#cbd5e1);">
                    <th style="padding:8px;">Exam</th>
                    <th style="padding:8px;">Mode</th>
                    <th style="padding:8px;">Score</th>
                    <th style="padding:8px;">Correct</th>
                    <th style="padding:8px;">Time</th>
                    <th style="padding:8px;">Status</th>
                  </tr>
                </thead>
                <tbody>
                  ${d.recent_exams.map((ex) => `
                    <tr style="border-bottom:1px solid var(--border,#e2e8f0);">
                      <td style="padding:8px;font-weight:600;">${esc(ex.title || "Exam")}</td>
                      <td style="padding:8px;">${esc(ex.exam_type || ex.mode || "practice")}</td>
                      <td style="padding:8px;"><strong>${ex.score_percent}%</strong></td>
                      <td style="padding:8px;">${ex.correct_count}/${ex.total_questions}</td>
                      <td style="padding:8px;">${fmtDuration(ex.time_spent_seconds)}</td>
                      <td style="padding:8px;">${esc(ex.status)}</td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          ` : `<p class="muted" style="margin-top:8px;">No examinations taken yet.</p>`}
        </div>
      `;

      document.querySelectorAll(".r4-nav-btn").forEach((btn) => {
        btn.onclick = () => {
          if (typeof window.navigateTo === "function") window.navigateTo(btn.dataset.route);
        };
      });
    } catch (err) {
      root.innerHTML = `<div class="alert alert-danger">Failed to load Performance Analytics: ${esc(err.message)}</div>`;
    }
  }

  window.renderPerformanceAnalytics = renderPerformanceAnalytics;
})();
