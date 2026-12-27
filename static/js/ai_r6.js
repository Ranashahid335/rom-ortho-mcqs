/* R6 — AI Orthopaedic Learning Assistant.
   Fills the [data-ai-mcq], [data-ai-editorial] and [data-ai-staging] slots rendered by app.js.
   Nothing here writes to an MCQ without the editor's explicit approval. */
(() => {
  "use strict";

  let statusPromise = null;
  const cache = new Map(); // mcq id -> { open, result, error, busy }

  const esc = (v) =>
    String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const multiline = (v) => `<div style="white-space:pre-wrap;overflow-wrap:anywhere;">${esc(v)}</div>`;

  async function api(path, body) {
    const res = await fetch(path, {
      credentials: "same-origin",
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`);
    }
    return data;
  }

  function getStatus() {
    if (!statusPromise) {
      statusPromise = api("/api/ai/status").catch((err) => {
        statusPromise = null;
        throw err;
      });
    }
    return statusPromise;
  }

  const badge = `<span class="badge badge-info">AI-Generated Educational Aid</span>`;
  const notConfigured = `<div class="alert alert-warning">AI features are off: the server has no OPENAI_API_KEY.</div>`;

  // ---------- Resident study tools ----------

  function renderResult(r) {
    const sections = r.sections.map((s) =>
      `<div style="margin-top:10px;"><strong>${esc(s.heading)}</strong>${multiline(s.body)}</div>`).join("");
    const options = r.options.map((o) => `
      <div style="margin-top:10px;">
        <strong>${esc(o.key)}. ${esc(o.text)}</strong>
        <span class="badge ${o.is_correct ? "badge-easy" : "badge-hard"}">${o.is_correct ? "Correct (verified key)" : "Incorrect"}</span>
        ${multiline(o.analysis)}
      </div>`).join("");
    const questions = r.questions.map((q, i) => `
      <div style="margin-top:12px;">
        <strong>Practice ${i + 1} (unverified)</strong>${multiline(q.stem)}
        ${Object.entries(q.options).map(([k, v]) => `<div>${esc(k)}. ${esc(v)}</div>`).join("")}
        <details><summary>Show answer</summary><strong>${esc(q.answer)}</strong>${multiline(q.rationale)}</details>
      </div>`).join("");
    const refs = [
      r.recorded_reference ? `<div>Recorded on this question: ${esc(r.recorded_reference)}</div>` : "",
      r.suggested_references.length
        ? `<div>Suggested by AI, check before citing: ${r.suggested_references.map(esc).join("; ")}</div>`
        : "",
    ].join("");
    return `
      <div style="margin-top:12px;">
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">${badge}<strong>${esc(r.title)}</strong></div>
        ${r.concern ? `<div class="alert alert-warning" style="margin-top:8px;">AI raised a concern. The verified answer (${esc(r.verified_answer)}) stands until an editor reviews it. ${esc(r.concern)}</div>` : ""}
        ${sections}${options}${questions}
        <div class="explanation-ref">${refs || "No trusted reference available for this response."}</div>
        <div class="explanation-ref">${esc(r.disclaimer)}</div>
      </div>`;
  }

  async function renderStudy(slot) {
    const id = slot.dataset.aiMcq;
    const entry = cache.get(id) || { open: false, result: null, error: "", busy: false };
    cache.set(id, entry);
    let status;
    try {
      status = await getStatus();
    } catch {
      return;
    }
    slot.innerHTML = `
      <div style="margin-top:10px;">
        <button type="button" class="btn btn-secondary btn-sm" data-ai-toggle aria-expanded="${entry.open}">AI study assistant</button>
        ${entry.open ? `
          <div class="card" style="margin-top:8px;padding:12px;">
            ${status.configured ? `
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                ${status.tools.map((t) => `<button type="button" class="btn btn-secondary btn-sm" data-ai-tool="${esc(t.id)}" ${entry.busy ? "disabled" : ""}>${esc(t.label)}</button>`).join("")}
              </div>` : notConfigured}
            ${entry.busy ? `<p class="muted" role="status" style="margin-top:10px;">Generating…</p>` : ""}
            ${entry.error ? `<div class="alert alert-danger" style="margin-top:10px;">${esc(entry.error)}</div>` : ""}
            ${entry.result ? renderResult(entry.result) : ""}
          </div>` : ""}
      </div>`;
    slot.querySelector("[data-ai-toggle]").onclick = () => {
      entry.open = !entry.open;
      renderStudy(slot);
    };
    slot.querySelectorAll("[data-ai-tool]").forEach((button) => {
      button.onclick = async () => {
        Object.assign(entry, { busy: true, error: "", result: null });
        repaint(id);
        try {
          entry.result = await api("/api/ai/study", { mcq_id: id, tool: button.dataset.aiTool });
        } catch (err) {
          entry.error = err.message;
        }
        entry.busy = false;
        repaint(id);
      };
    });
  }

  // app.js may have re-rendered while a request was running, so find the slot again.
  function repaint(id) {
    document.querySelectorAll("[data-ai-mcq]").forEach((slot) => {
      if (slot.dataset.aiMcq === id) renderStudy(slot);
    });
  }

  // ---------- Editorial tools ----------

  const FLAG_LABELS = {
    ambiguous: "Possibly ambiguous",
    wrong_key: "Possibly wrong answer key",
    missing_reference: "Missing textbook reference",
    other: "Other issue",
  };
  const FIELD_LABELS = {
    question_text: "Question stem",
    options: "Options",
    correct_option: "Verified answer key",
    explanation: "Explanation",
    reference: "Reference",
  };

  const showValue = (field, value) =>
    field === "options"
      ? Object.entries(value || {}).map(([k, v]) => `<div>${esc(k)}. ${esc(v)}</div>`).join("")
      : multiline(value || "(empty)");

  function editorFor(field, value, current) {
    const style = 'class="input" style="width:100%;"';
    if (field === "options") {
      return Object.entries(value).map(([k, v]) =>
        `<label style="display:flex;gap:6px;align-items:center;margin-top:4px;">${esc(k)} <input ${style} data-option="${esc(k)}" value="${esc(v)}" /></label>`).join("");
    }
    if (field === "correct_option") {
      return `<select ${style} data-value>${Object.keys(current.options).sort().map((k) =>
        `<option ${k === value ? "selected" : ""}>${esc(k)}</option>`).join("")}</select>`;
    }
    return `<textarea ${style} rows="3" data-value>${esc(value)}</textarea>`;
  }

  function suggestionCard(s) {
    const changes = Object.entries(s.proposed_changes);
    return `
      <article class="card" data-suggestion="${esc(s.id)}" style="margin-top:10px;padding:12px;">
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${badge}${s.flags.map((f) => `<span class="badge badge-medium">${esc(FLAG_LABELS[f] || f)}</span>`).join("")}
          ${s.stale ? `<span class="badge badge-hard">MCQ changed since check</span>` : ""}
        </div>
        <div style="margin-top:8px;font-weight:600;">${esc(s.current.question_text)}</div>
        <div class="muted">Current key: ${esc(s.current.correct_option)} · ${esc(s.current.publication_status)}</div>
        ${s.rationale ? `<div style="margin-top:6px;">${multiline(s.rationale)}</div>` : ""}
        ${s.reference_suggestions.length ? `<div class="explanation-ref">Suggested references, check before citing: ${s.reference_suggestions.map(esc).join("; ")}</div>` : ""}
        ${changes.map(([field, value]) => `
          <div data-field="${esc(field)}" style="margin-top:10px;border-top:1px solid var(--border);padding-top:8px;">
            <label style="font-weight:600;"><input type="checkbox" data-apply /> Save new ${esc(FIELD_LABELS[field])}</label>
            <div class="muted">Current: ${showValue(field, s.current[field])}</div>
            <div>Proposed (editable): ${editorFor(field, value, s.current)}</div>
          </div>`).join("")}
        ${changes.length ? `
          <label style="display:block;margin-top:10px;"><input type="checkbox" data-confirm /> I checked this against a trusted source and approve the ticked changes.</label>
          ${s.proposed_changes.correct_option ? `<label style="display:block;margin-top:4px;"><input type="checkbox" data-confirm-key /> I confirm changing the verified answer key.</label>` : ""}
        ` : `<p class="muted">No change proposed. Edit the MCQ in the bank if needed, then dismiss.</p>`}
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;">
          ${changes.length ? `<button type="button" class="btn btn-primary btn-sm" data-approve ${s.stale ? "disabled" : ""}>Approve &amp; save</button>` : ""}
          <button type="button" class="btn btn-secondary btn-sm" data-reject>Dismiss</button>
        </div>
        <div data-message role="status"></div>
      </article>`;
  }

  async function renderEditorial(slot) {
    let status;
    try {
      status = await getStatus();
    } catch {
      return;
    }
    slot.innerHTML = `
      <div class="card" style="margin-bottom:16px;">
        <div class="section-header">
          <div><h3>AI editorial quality tools</h3><p class="muted">AI only flags. Nothing changes until you approve it.</p></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn btn-secondary btn-sm" data-run ${status.configured ? "" : "disabled"}>Check 5 unchecked MCQs</button>
            <button type="button" class="btn btn-secondary btn-sm" data-missing>Missing references</button>
            <button type="button" class="btn btn-secondary btn-sm" data-load>Show AI flags</button>
          </div>
        </div>
        ${status.configured ? "" : notConfigured}
        <div data-output></div>
        <div class="explanation-ref">${esc(status.disclaimer)}</div>
      </div>`;
    const output = slot.querySelector("[data-output]");
    slot.querySelector("[data-load]").onclick = () => loadSuggestions(output);
    slot.querySelector("[data-run]").onclick = (event) => runCheck([], event.currentTarget, output);
    slot.querySelector("[data-missing]").onclick = async () => {
      try {
        const data = await api("/api/ai/editorial/missing-references");
        output.innerHTML = `<p><strong>${data.total} MCQ(s) have no textbook reference.</strong>${data.total > data.items.length ? ` Showing the newest ${data.items.length}.` : ""}</p>
          <ul style="max-height:260px;overflow:auto;padding-left:18px;">${data.items.map((m) => `<li>${esc(m.question_text)}</li>`).join("")}</ul>`;
      } catch (err) {
        output.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
      }
    };
  }

  async function runCheck(ids, button, output) {
    const label = button.textContent;
    button.disabled = true;
    button.textContent = "Checking…";
    try {
      const r = await api("/api/ai/editorial/check", { mcq_ids: ids });
      await loadSuggestions(output, r.checked
        ? `Checked ${r.checked} MCQ(s), flagged ${r.flagged}.`
        : "Every MCQ has already been checked. Use “AI check” on a question to re-run it.");
    } catch (err) {
      output.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
    button.disabled = false;
    button.textContent = label;
  }

  async function loadSuggestions(output, notice = "") {
    let items;
    try {
      items = await api("/api/ai/editorial/suggestions");
    } catch (err) {
      output.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
      return;
    }
    output.innerHTML = `${notice ? `<div class="alert alert-info">${esc(notice)}</div>` : ""}
      ${items.length ? items.map(suggestionCard).join("") : `<p class="muted">No AI flags waiting for review.</p>`}`;
    items.forEach((s) => bindSuggestion(output, s));
  }

  function bindSuggestion(output, s) {
    const card = output.querySelector(`[data-suggestion="${CSS.escape(s.id)}"]`);
    const message = (text) => {
      card.querySelector("[data-message]").innerHTML = `<div class="alert alert-danger" style="margin-top:8px;">${esc(text)}</div>`;
    };
    card.querySelector("[data-reject]").onclick = async () => {
      try {
        await api(`/api/ai/editorial/suggestions/${s.id}/reject`, {});
        await loadSuggestions(output, "Suggestion dismissed. The MCQ was not changed.");
      } catch (err) {
        message(err.message);
      }
    };
    const approve = card.querySelector("[data-approve]");
    if (!approve) return;
    approve.onclick = async () => {
      const changes = {};
      card.querySelectorAll("[data-field]").forEach((row) => {
        if (!row.querySelector("[data-apply]").checked) return;
        const field = row.dataset.field;
        changes[field] = field === "options"
          ? Object.fromEntries([...row.querySelectorAll("[data-option]")].map((i) => [i.dataset.option, i.value]))
          : row.querySelector("[data-value]").value;
      });
      if (!Object.keys(changes).length) return message("Tick at least one change to save.");
      if (!card.querySelector("[data-confirm]").checked) return message("Tick the approval confirmation first.");
      approve.disabled = true;
      try {
        const r = await api(`/api/ai/editorial/suggestions/${s.id}/approve`, {
          changes,
          confirm: true,
          confirm_answer_key_change: Boolean(card.querySelector("[data-confirm-key]")?.checked),
        });
        document.dispatchEvent(new CustomEvent("r6:mcq-updated"));
        await loadSuggestions(output, r.publication_status === "pending"
          ? "Saved. The question is now pending publication review."
          : "Saved. A previous version is kept in the question's history.");
      } catch (err) {
        approve.disabled = false;
        message(err.message);
      }
    };
  }

  // ---------- Extracted PDF questions ----------

  function stagedItem(card) {
    const options = {};
    card.querySelectorAll(".st-opt").forEach((i) => (options[i.dataset.k] = i.value));
    return {
      index: Number(card.dataset.sidx),
      question_text: card.querySelector(".st-stem").value,
      options,
      correct_option: card.querySelector(".st-correct").value,
      answer_detected: card.dataset.answerDetected === "true",
      explanation: card.querySelector(".st-exp").value,
      reference: card.querySelector(".st-reference-book").value,
    };
  }

  async function renderStaging(slot) {
    let status;
    try {
      status = await getStatus();
    } catch {
      return;
    }
    slot.innerHTML = status.configured
      ? `<div style="margin-bottom:12px;">
           <button type="button" class="btn btn-secondary btn-sm" data-review>AI review of extracted questions</button>
           <span class="muted" role="status" data-progress></span>
         </div>`
      : notConfigured;
    const button = slot.querySelector("[data-review]");
    if (!button) return;
    button.onclick = async () => {
      const cards = [...slot.parentElement.querySelectorAll(".staging-card")];
      const progress = slot.querySelector("[data-progress]");
      button.disabled = true;
      try {
        for (let start = 0; start < cards.length; start += 10) {
          const batch = cards.slice(start, start + 10);
          progress.textContent = ` Reviewing ${start + 1}–${start + batch.length} of ${cards.length}…`;
          const data = await api("/api/ai/editorial/review-extracted", { items: batch.map(stagedItem) });
          data.reviews.forEach((review) => {
            const card = batch.find((c) => Number(c.dataset.sidx) === review.index);
            if (card) showReview(card, review, data.disclaimer);
          });
        }
        progress.textContent = " Review finished. Nothing was saved.";
      } catch (err) {
        progress.textContent = ` ${err.message}`;
      }
      button.disabled = false;
    };
  }

  function showReview(card, review, disclaimer) {
    card.querySelector("[data-ai-review]")?.remove();
    const box = document.createElement("div");
    box.dataset.aiReview = "";
    box.className = "alert alert-info";
    const select = card.querySelector(".st-correct");
    const offer = review.suggested_answer && review.suggested_answer !== select.value;
    box.innerHTML = `
      ${badge}
      ${review.issues.length ? `<ul style="padding-left:18px;">${review.issues.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : "<div>No problems found.</div>"}
      ${review.rationale ? multiline(review.rationale) : ""}
      ${offer ? `<button type="button" class="btn btn-secondary btn-sm" data-use-key>Use suggested key ${esc(review.suggested_answer)}</button>` : ""}
      <div class="explanation-ref">${esc(disclaimer)}</div>`;
    card.querySelector(".staging-head").insertAdjacentElement("afterend", box);
    box.querySelector("[data-use-key]")?.addEventListener("click", (event) => {
      if (!window.confirm(`Set the answer key on this staged question to ${review.suggested_answer}? It is saved only when you import.`)) return;
      select.value = review.suggested_answer;
      event.target.remove();
    });
  }

  // ---------- Mounting ----------

  const MOUNTS = [
    ["[data-ai-mcq]", renderStudy],
    ["[data-ai-editorial]", renderEditorial],
    ["[data-ai-staging]", renderStaging],
  ];

  function mount() {
    MOUNTS.forEach(([selector, render]) => {
      document.querySelectorAll(selector).forEach((slot) => {
        if (slot.dataset.aiMounted) return;
        slot.dataset.aiMounted = "1";
        render(slot);
      });
    });
  }

  document.addEventListener("click", (event) => {
    // "AI check" button on a bank card.
    const button = event.target.closest("[data-ai-check]");
    if (!button) return;
    const output = document.querySelector("[data-ai-editorial] [data-output]");
    if (!output) return;
    runCheck([button.dataset.aiCheck], button, output).then(() =>
      output.scrollIntoView({ behavior: "smooth", block: "start" }));
  });

  document.addEventListener("DOMContentLoaded", () => {
    new MutationObserver(mount).observe(document.body, { childList: true, subtree: true });
    mount();
  });
  // A new sign-in may see different content.
  document.addEventListener("click", (event) => {
    if (event.target.closest("#btn-logout, #btn-logout-mobile")) {
      cache.clear();
      statusPromise = null;
    }
  });
})();
