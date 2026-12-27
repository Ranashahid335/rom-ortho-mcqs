window.R5Ecosystem = (() => {
  const hdrs = () => {
    const t = localStorage.getItem("token") || localStorage.getItem("access_token") || "";
    return { "Content-Type": "application/json", ...(t ? { Authorization: `Bearer ${t}` } : {}) };
  };
  const api = async (url, opts = {}) => {
    const res = await fetch(url, { credentials: "same-origin", headers: hdrs(), ...opts });
    if (!res.ok) throw new Error(await res.text());
    return res.headers.get("content-type")?.includes("json") ? res.json() : res;
  };

  async function renderHub(containerId = "r5-ecosystem-root") {
    const el = document.getElementById(containerId);
    if (!el) return;
    el.innerHTML = `
      <div class="card" style="padding:14px;margin-bottom:14px;">
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;">
          <button class="btn btn-sm" onclick="R5Ecosystem.loadTab('profile')">Resident Profile</button>
          <button class="btn btn-sm" onclick="R5Ecosystem.loadTab('groups')">Study Groups</button>
          <button class="btn btn-sm" onclick="R5Ecosystem.loadTab('exams')">Faculty Exams</button>
          <button class="btn btn-sm" onclick="R5Ecosystem.loadTab('leaderboard')">Leaderboard</button>
        </div>
        <div id="r5-tab-body">Loading R5 Ecosystem...</div>
      </div>`;
    loadTab("profile");
  }

  async function loadTab(tab) {
    const box = document.getElementById("r5-tab-body");
    if (!box) return;
    try {
      if (tab === "profile") {
        const p = await api("/api/r5/profile");
        box.innerHTML = `
          <h4>Resident Profile (${p.role})</h4>
          <p><strong>Attempts:</strong> ${p.stats.attempts} | <strong>Total Points:</strong> ${p.stats.pts}</p>
          ${p.avatar_url ? `<img src="${p.avatar_url}" style="width:64px;height:64px;border-radius:50%;object-fit:cover;margin-bottom:8px;">` : ""}
          <div style="display:grid;gap:8px;max-width:420px;">
            <input id="r5-name" class="form-control" placeholder="Display Name" value="${p.display_name || ""}">
            <input id="r5-inst" class="form-control" placeholder="Institution / Hospital" value="${p.institution || ""}">
            <input id="r5-spec" class="form-control" placeholder="Specialty" value="${p.specialty || "Orthopaedics"}">
            <select id="r5-lvl" class="form-control">
              ${["FCPS","MS","DNB","IMM","Surgeon"].map(l => `<option ${p.training_level===l?"selected":""}>${l}</option>`).join("")}
            </select>
            <input id="r5-yr" type="number" min="1" max="10" class="form-control" value="${p.training_year || 1}">
            <label><input id="r5-opt" type="checkbox" ${p.leaderboard_opt_in?"checked":""}> Opt-in to Public Leaderboards</label>
            <input id="r5-avatar" type="file" accept="image/*" onchange="R5Ecosystem.uploadAvatar(this)">
            <button class="btn btn-primary btn-sm" onclick="R5Ecosystem.saveProfile()">Save Profile</button>
          </div>`;
      } else if (tab === "groups") {
        const groups = await api("/api/r5/groups");
        box.innerHTML = `
          <h4>Authorized Study Groups</h4>
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;">
            <input id="r5-gname" class="form-control" placeholder="New Group Name" style="max-width:200px;">
            <input id="r5-ginst" class="form-control" placeholder="Institution" style="max-width:160px;">
            <button class="btn btn-primary btn-sm" onclick="R5Ecosystem.createGroup()">Create</button>
            <input id="r5-gcode" class="form-control" placeholder="Invite Code" style="max-width:130px;">
            <button class="btn btn-sm" onclick="R5Ecosystem.joinGroup()">Join</button>
          </div>
          ${groups.map(g => `
            <div class="card" style="padding:10px;margin-bottom:8px;">
              <strong>${g.name}</strong> (${g.institution || "General"}) — Code: <code>${g.invite_code}</code> | Members: ${g.member_count}
              <button class="btn btn-sm" style="float:right;" onclick="R5Ecosystem.openGroup('${g.id}')">Open</button>
            </div>`).join("") || "<p>No study groups yet.</p>"}
          <div id="r5-group-detail"></div>`;
      } else if (tab === "leaderboard") {
        const rows = await api("/api/r5/leaderboard?period=weekly");
        box.innerHTML = `
          <h4>Weekly Resident Leaderboard (Opt-In)</h4>
          <table class="table" style="width:100%;font-size:0.9rem;">
            <thead><tr><th>#</th><th>Resident</th><th>Level</th><th>Institution</th><th>Score</th></tr></thead>
            <tbody>${rows.map((r, i) => `<tr><td>${i+1}</td><td>${r.display_name}</td><td>${r.training_level}</td><td>${r.institution||"-"}</td><td><strong>${r.total_score}</strong></td></tr>`).join("")}</tbody>
          </table>`;
      } else if (tab === "exams") {
        await R5Ecosystem.renderExams(box);
      }
    } catch (e) {
      box.innerHTML = `<p style="color:#c00;">${e.message}</p>`;
    }
  }

  async function saveProfile() {
    await api("/api/r5/profile", {
      method: "PUT",
      body: JSON.stringify({
        display_name: document.getElementById("r5-name").value,
        institution: document.getElementById("r5-inst").value,
        specialty: document.getElementById("r5-spec").value,
        training_level: document.getElementById("r5-lvl").value,
        training_year: Number(document.getElementById("r5-yr").value || 1),
        leaderboard_opt_in: document.getElementById("r5-opt").checked
      })
    });
    alert("Profile saved");
  }

  async function uploadAvatar(input) {
    if (!input.files?.[0]) return;
    const fd = new FormData();
    fd.append("file", input.files[0]);
    const t = localStorage.getItem("token") || localStorage.getItem("access_token") || "";
    await fetch("/api/r5/profile/avatar", { method: "POST", headers: t ? { Authorization: `Bearer ${t}` } : {}, body: fd });
    loadTab("profile");
  }

  async function createGroup() {
    await api("/api/r5/groups", {
      method: "POST",
      body: JSON.stringify({ name: document.getElementById("r5-gname").value, institution: document.getElementById("r5-ginst").value })
    });
    loadTab("groups");
  }

  async function joinGroup() {
    const res = await api("/api/r5/groups/join", {
      method: "POST",
      body: JSON.stringify({ invite_code: document.getElementById("r5-gcode").value })
    });
    alert(`Membership status: ${res.status}`);
    loadTab("groups");
  }

  async function openGroup(id) {
    const d = await api(`/api/r5/groups/${id}`);
    const det = document.getElementById("r5-group-detail");
    det.innerHTML = `
      <div class="card" style="padding:10px;margin-top:10px;background:#f9fafb;">
        <h5>${d.group.name} — Members</h5>
        ${d.members.map(m => `
          <div style="display:flex;justify-content:space-between;padding:4px 0;">
            <span>${m.display_name} (${m.training_level || "Resident"}) — <em>${m.status}</em></span>
            <span>
              ${m.status==="PENDING" ? `<button class="btn btn-sm" onclick="R5Ecosystem.actMember('${id}','${m.id}','approve')">Approve</button>` : ""}
              ${m.role!=="OWNER" ? `<button class="btn btn-sm" onclick="R5Ecosystem.actMember('${id}','${m.id}','remove')">Remove</button>` : ""}
            </span>
          </div>`).join("")}
      </div>`;
  }

  async function actMember(gid, mid, action) {
    await api(`/api/r5/groups/${gid}/members/${mid}/${action}`, { method: "POST" });
    openGroup(gid);
  }

  return { renderHub, loadTab, saveProfile, uploadAvatar, createGroup, joinGroup, openGroup, actMember, api };
})();

Object.assign(window.R5Ecosystem, {
  async renderExams(box) {
    const prof = await this.api("/api/r5/profile");
    const isFac = ["SUPER_ADMIN", "AUTHORIZED_EDITOR"].includes(prof.role);
    const exams = await this.api("/api/r5/faculty-exams");
    box.innerHTML = `
      <h4>Faculty Examinations</h4>
      ${isFac ? `
        <details style="margin-bottom:10px;"><summary><strong>+ Schedule New Faculty Exam</strong></summary>
          <div style="display:grid;gap:6px;margin-top:8px;max-width:460px;">
            <input id="fe-title" class="form-control" placeholder="Exam Title">
            <input id="fe-dur" type="number" class="form-control" value="60" placeholder="Duration (mins)">
            <label>Starts At: <input id="fe-start" type="datetime-local" class="form-control"></label>
            <label>Ends At: <input id="fe-end" type="datetime-local" class="form-control"></label>
            <input id="fe-mcqs" class="form-control" placeholder="Comma-separated MCQ UUIDs">
            <input id="fe-groups" class="form-control" placeholder="Target Group UUIDs (comma-separated)">
            <input id="fe-users" class="form-control" placeholder="Target Resident UUIDs (comma-separated)">
            <button class="btn btn-primary btn-sm" onclick="R5Ecosystem.createExam()">Publish Exam</button>
          </div>
        </details>` : ""}
      ${exams.map(e => `
        <div class="card" style="padding:10px;margin-bottom:8px;">
          <strong>${e.title}</strong> (${e.duration_minutes}m)
          <div style="font-size:0.85rem;color:#555;">Window: ${new Date(e.starts_at).toLocaleString()} → ${new Date(e.ends_at).toLocaleString()}</div>
          <div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap;">
            ${isFac ? `
              <span>Active: ${e.active_count||0} | Done: ${e.completed_count||0}</span>
              <button class="btn btn-sm" onclick="R5Ecosystem.monitorExam('${e.id}')">Monitor</button>
              <a class="btn btn-sm" href="/api/r5/faculty-exams/${e.id}/export?fmt=csv" target="_blank">CSV</a>
              <a class="btn btn-sm" href="/api/r5/faculty-exams/${e.id}/export?fmt=pdf" target="_blank">PDF</a>
            ` : `
              <span>Status: <strong>${e.submission_status || "ASSIGNED"}</strong> ${e.score!=null ? `(${e.score}/${e.total_questions})` : ""}</span>
              ${e.submission_status!=="SUBMITTED" ? `<button class="btn btn-primary btn-sm" onclick="R5Ecosystem.takeExam('${e.id}')">Start Exam</button>` : ""}
            `}
          </div>
        </div>`).join("") || "<p>No scheduled exams.</p>"}
      <div id="r5-exam-runner"></div>`;
  },

  async createExam() {
    const split = id => document.getElementById(id).value.split(",").map(s => s.trim()).filter(Boolean);
    await this.api("/api/r5/faculty-exams", {
      method: "POST",
      body: JSON.stringify({
        title: document.getElementById("fe-title").value,
        duration_minutes: Number(document.getElementById("fe-dur").value || 60),
        starts_at: new Date(document.getElementById("fe-start").value).toISOString(),
        ends_at: new Date(document.getElementById("fe-end").value).toISOString(),
        mcq_ids: split("fe-mcqs"),
        group_ids: split("fe-groups"),
        user_ids: split("fe-users")
      })
    });
    this.loadTab("exams");
  },

  async monitorExam(id) {
    const rows = await this.api(`/api/r5/faculty-exams/${id}/monitor`);
    document.getElementById("r5-exam-runner").innerHTML = `
      <div class="card" style="padding:10px;margin-top:8px;">
        <h5>Live Participation & Scorecards</h5>
        ${rows.map(r => `<div>${r.display_name} (${r.training_level||""}) — <strong>${r.status}</strong>: ${r.score}/${r.total_questions}</div>`).join("") || "No attempts yet."}
      </div>`;
  },

  async takeExam(id) {
    const data = await this.api(`/api/r5/faculty-exams/${id}/start`, { method: "POST" });
    const runner = document.getElementById("r5-exam-runner");
    runner.innerHTML = `
      <div class="card" style="padding:12px;margin-top:10px;">
        <h5>${data.exam.title}</h5>
        ${data.mcqs.map((m, idx) => `
          <div style="margin-bottom:10px;">
            <p><strong>Q${idx+1}.</strong> ${m.question}</p>
            ${Object.entries(m.options || {}).map(([k, v]) => `
              <label style="display:block;"><input type="radio" name="feq_${m.id}" value="${k}"> ${k}: ${v}</label>`).join("")}
          </div>`).join("")}
        <button class="btn btn-primary btn-sm" onclick="R5Ecosystem.submitExam('${id}')">Submit Faculty Exam</button>
      </div>`;
  },

  async submitExam(id) {
    const answers = {};
    document.querySelectorAll("[name^='feq_']:checked").forEach(el => {
      answers[el.name.replace("feq_", "")] = el.value;
    });
    const res = await this.api(`/api/r5/faculty-exams/${id}/submit`, { method: "POST", body: JSON.stringify({ answers }) });
    alert(`Submitted! Score: ${res.score}/${res.total_questions}`);
    this.loadTab("exams");
  },

  async renderDiscussions(mcqId, targetId) {
    const el = document.getElementById(targetId);
    if (!el) return;
    const list = await this.api(`/api/r5/mcqs/${mcqId}/discussions`);
    el.innerHTML = `
      <div style="margin-top:10px;border-top:1px solid #ddd;padding-top:8px;">
        <strong>Peer Discussion (${list.length})</strong>
        <div style="display:flex;gap:6px;margin:6px 0;">
          <input id="disc-body-${mcqId}" class="form-control" placeholder="Add clinical insight or question...">
          <input id="disc-ref-${mcqId}" class="form-control" placeholder="Reference (e.g., Rockwood 9e)" style="max-width:180px;">
          <button class="btn btn-sm btn-primary" onclick="R5Ecosystem.postComment('${mcqId}','${targetId}')">Post</button>
        </div>
        ${list.map(c => `
          <div style="padding:6px;background:#f8f9fa;margin-bottom:4px;border-radius:4px;">
            <strong>${c.author_name}</strong> ${c.is_pinned ? "📌" : ""}: ${c.body}
            ${c.reference_citation ? `<div style="font-size:0.8rem;color:#0b5ed7;">Ref: ${c.reference_citation}</div>` : ""}
            <button class="btn btn-sm" style="font-size:0.75rem;" onclick="R5Ecosystem.reportComment('${c.id}')">Report</button>
          </div>`).join("")}
      </div>`;
  },

  async postComment(mcqId, targetId) {
    await this.api(`/api/r5/mcqs/${mcqId}/discussions`, {
      method: "POST",
      body: JSON.stringify({
        body: document.getElementById(`disc-body-${mcqId}`).value,
        reference_citation: document.getElementById(`disc-ref-${mcqId}`).value
      })
    });
    this.renderDiscussions(mcqId, targetId);
  },

  async reportComment(discId) {
    const reason = prompt("Reason for reporting comment:");
    if (!reason) return;
    await this.api(`/api/r5/discussions/${discId}/report`, { method: "POST", body: JSON.stringify({ reason }) });
    alert("Reported to moderators.");
  }
});

Object.assign(window.R5Ecosystem, {
  async openGroup(id) {
    const d = await this.api(`/api/r5/groups/${id}`);
    const det = document.getElementById("r5-group-detail");
    det.innerHTML = `
      <div class="card" style="padding:10px;margin-top:10px;background:#f9fafb;">
        <h5>${d.group.name} — Members</h5>
        ${d.members.map(m => `
          <div style="display:flex;justify-content:space-between;padding:4px 0;">
            <span>${m.display_name} (${m.training_level || "Resident"}) — <em>${m.status}</em></span>
            <span>
              ${m.status==="PENDING" ? `<button class="btn btn-sm" onclick="R5Ecosystem.actMember('${id}','${m.id}','approve')">Approve</button>` : ""}
              ${m.role!=="OWNER" ? `<button class="btn btn-sm" onclick="R5Ecosystem.actMember('${id}','${m.id}','remove')">Remove</button>` : ""}
            </span>
          </div>`).join("")}
        <hr>
        <h5>Shared Collections & Group Practice</h5>
        <div style="display:flex;gap:6px;margin-bottom:8px;">
          <input id="r5-share-col-${id}" class="form-control" placeholder="Collection UUID to share">
          <button class="btn btn-sm btn-primary" onclick="R5Ecosystem.shareCol('${id}')">Share</button>
        </div>
        ${d.collections.map(c => `
          <div style="display:flex;justify-content:space-between;align-items:center;padding:4px 0;">
            <span>${c.title || c.collection_id}</span>
            <button class="btn btn-sm btn-primary" onclick="R5Ecosystem.launchGroupPractice('${id}','${c.collection_id}')">Practice Exam</button>
          </div>`).join("") || "<p style='font-size:0.85rem;'>No collections shared yet.</p>"}
        <div id="r5-group-practice-box"></div>
      </div>`;
  },

  async shareCol(gid) {
    const cid = document.getElementById(`r5-share-col-${gid}`).value.trim();
    if (!cid) return;
    await this.api(`/api/r5/groups/${gid}/collections`, { method: "POST", body: JSON.stringify({ collection_id: cid }) });
    this.openGroup(gid);
  },

  async launchGroupPractice(gid, cid) {
    const data = await this.api(`/api/r5/groups/${gid}/practice/${cid}`, { method: "POST" });
    window._r5PracticeMcqs = data.mcqs;
    const box = document.getElementById("r5-group-practice-box");
    box.innerHTML = `
      <div class="card" style="padding:10px;margin-top:8px;background:#fff;">
        <h6>Group Practice Session (${data.mcqs.length} MCQs)</h6>
        ${data.mcqs.map((m, i) => `
          <div style="margin-bottom:10px;">
            <p><strong>Q${i+1}.</strong> ${m.question}</p>
            ${Object.entries(m.options || {}).map(([k, v]) => `
              <label style="display:block;"><input type="radio" name="gpq_${m.id}" value="${k}"> ${k}: ${v}</label>`).join("")}
            <div id="gp-exp-${m.id}" style="display:none;margin-top:4px;font-size:0.85rem;color:#0f5132;"></div>
          </div>`).join("")}
        <button class="btn btn-sm btn-primary" onclick="R5Ecosystem.gradeGroupPractice()">Finish & Review</button>
      </div>`;
  },

  gradeGroupPractice() {
    let score = 0;
    (window._r5PracticeMcqs || []).forEach(m => {
      const sel = document.querySelector(`[name="gpq_${m.id}"]:checked`)?.value;
      if (sel === String(m.correct_option)) score++;
      const exp = document.getElementById(`gp-exp-${m.id}`);
      if (exp) {
        exp.style.display = "block";
        exp.innerHTML = `Correct: <strong>${m.correct_option}</strong> — ${m.explanation || ""}`;
      }
    });
    alert(`Group Practice Score: ${score}/${(window._r5PracticeMcqs || []).length}`);
  },

  async renderDiscussions(mcqId, targetId) {
    const el = document.getElementById(targetId);
    if (!el || el.dataset.loaded === mcqId) return;
    el.dataset.loaded = mcqId;
    const [list, prof] = await Promise.all([
      this.api(`/api/r5/mcqs/${mcqId}/discussions`),
      this.api("/api/r5/profile").catch(() => ({ role: "READER" }))
    ]);
    const isMod = ["SUPER_ADMIN", "AUTHORIZED_EDITOR"].includes(prof.role);
    const roots = list.filter(c => !c.parent_id);
    const replies = list.filter(c => c.parent_id);
    el.innerHTML = `
      <div style="margin-top:10px;border-top:1px solid #ddd;padding-top:8px;">
        <strong>Peer Discussion (${list.length})</strong>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin:6px 0;">
          <input id="disc-body-${mcqId}" class="form-control" placeholder="Add clinical insight or question...">
          <input id="disc-ref-${mcqId}" class="form-control" placeholder="Reference (e.g., Rockwood 9e)" style="max-width:180px;">
          <button class="btn btn-sm btn-primary" onclick="R5Ecosystem.postComment('${mcqId}','${targetId}')">Post</button>
        </div>
        ${roots.map(c => `
          <div style="padding:6px;background:#f8f9fa;margin-bottom:6px;border-radius:4px;">
            <strong>${c.author_name}</strong> ${c.is_pinned ? "📌" : ""}: ${c.body}
            ${c.reference_citation ? `<div style="font-size:0.8rem;color:#0b5ed7;">Ref: ${c.reference_citation}</div>` : ""}
            <div style="margin-top:4px;display:flex;gap:6px;">
              <button class="btn btn-sm" style="font-size:0.75rem;" onclick="R5Ecosystem.replyComment('${mcqId}','${c.id}','${targetId}')">Reply</button>
              <button class="btn btn-sm" style="font-size:0.75rem;" onclick="R5Ecosystem.reportComment('${c.id}')">Report</button>
              ${isMod ? `<button class="btn btn-sm" style="font-size:0.75rem;" onclick="R5Ecosystem.modComment('${c.id}','pin','${mcqId}','${targetId}')">Pin</button>
                         <button class="btn btn-sm" style="font-size:0.75rem;" onclick="R5Ecosystem.modComment('${c.id}','hide','${mcqId}','${targetId}')">Hide</button>` : ""}
            </div>
            ${replies.filter(r => r.parent_id === c.id).map(r => `
              <div style="margin-left:16px;margin-top:4px;padding:4px 8px;border-left:2px solid #0b5ed7;font-size:0.9rem;">
                <strong>${r.author_name}:</strong> ${r.body}
              </div>`).join("")}
          </div>`).join("")}
      </div>`;
  },

  async replyComment(mcqId, parentId, targetId) {
    const body = prompt("Write your reply:");
    if (!body) return;
    await this.api(`/api/r5/mcqs/${mcqId}/discussions`, { method: "POST", body: JSON.stringify({ body, parent_id: parentId }) });
    document.getElementById(targetId).dataset.loaded = "";
    this.renderDiscussions(mcqId, targetId);
  },

  async modComment(discId, action, mcqId, targetId) {
    await this.api(`/api/r5/discussions/${discId}/moderate/${action}`, { method: "POST" });
    document.getElementById(targetId).dataset.loaded = "";
    this.renderDiscussions(mcqId, targetId);
  }
});

(() => {
  const scanExplanations = () => {
    document.querySelectorAll("[data-mcq-id]").forEach(card => {
      const mcqId = card.getAttribute("data-mcq-id");
      const exp = card.querySelector(".explanation, .mcq-explanation, [id*='explanation']");
      if (!mcqId || !exp || exp.offsetParent === null) return;
      let slot = card.querySelector(".r5-disc-slot");
      if (!slot) {
        slot = document.createElement("div");
        slot.className = "r5-disc-slot";
        slot.id = `r5-disc-${mcqId}`;
        exp.insertAdjacentElement("afterend", slot);
      }
      if (window.R5Ecosystem) window.R5Ecosystem.renderDiscussions(mcqId, slot.id);
    });
  };
  document.addEventListener("DOMContentLoaded", () => {
    new MutationObserver(scanExplanations).observe(document.body, { childList: true, subtree: true, attributes: true });
    scanExplanations();
  });
})();

(() => {
  const ensureR5Mounted = () => {
    const shell = document.getElementById("app-shell");
    if (!shell || shell.classList.contains("hidden")) return;
    let root = document.getElementById("r5-ecosystem-root");
    if (!root) {
      root = document.createElement("div");
      root.id = "r5-ecosystem-root";
      root.style.cssText = "margin:16px auto 96px auto;max-width:960px;padding:0 14px;";
      const mainArea = shell.querySelector("main, .main-content, .content, #view-home") || shell;
      mainArea.appendChild(root);
    }
    if (!root.dataset.r5Mounted && window.R5Ecosystem) {
      root.dataset.r5Mounted = "1";
      window.R5Ecosystem.renderHub("r5-ecosystem-root");
    }
  };
  setInterval(ensureR5Mounted, 800);
  document.addEventListener("DOMContentLoaded", ensureR5Mounted);
})();
