let currentState = null;
let selectedTicketId = null;

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function showToast(message) {
  const banner = document.getElementById("toastBanner");
  banner.textContent = message;
  banner.classList.remove("hidden");
  window.clearTimeout(showToast._timer);
  showToast._timer = window.setTimeout(() => banner.classList.add("hidden"), 4200);
}

async function apiGet(path) {
  const res = await fetch(path);
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

async function apiPost(path, payload) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

function findRoutineKnowledge(ticket) {
  const routines = currentState?.knowledge?.routines || [];
  return routines.find(
    (r) =>
      r.routine_id === ticket.routine_id ||
      r.routine_id === ticket.routine ||
      (r.file && `${r.file}::${r.routine_id}` === ticket.routine_id)
  );
}

function renderProjectPicker() {
  const select = document.getElementById("projectSelect");
  const projects = currentState?.projects || [];
  select.innerHTML = projects
    .map(
      (name) =>
        `<option value="${escapeHtml(name)}" ${name === currentState.project ? "selected" : ""}>${escapeHtml(name)}</option>`
    )
    .join("");
}

function renderSiblingWarning() {
  const banner = document.getElementById("siblingWarningBanner");
  const pending = currentState?.pending_projects || [];
  if (!pending.length) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }
  const summary = pending
    .map((p) => `${escapeHtml(p.project)} (${p.pending_count} pending)`)
    .join(", ");
  banner.innerHTML = `<strong>Pending sibling projects:</strong> ${summary}`;
  banner.classList.remove("hidden");
}

function renderColumns() {
  const container = document.getElementById("kanbanColumns");
  const columns = currentState?.columns || [];
  const tickets = currentState?.board?.tickets || [];

  container.innerHTML = columns
    .map((col) => {
      const colTickets = tickets.filter((t) => t.status === col);
      const cardsHtml = colTickets
        .map((t) => {
          const isSelected = t.id === selectedTicketId;
          const roleClass = `pill-role-${escapeHtml(t.assigned_agent)}`;
          const approvalBadge = t.approved_by_human
            ? `<span class="pill pill-approved">Approved</span>`
            : `<span class="pill pill-pending">Review Needed</span>`;
          const depsHtml =
            t.depends_on && t.depends_on.length
              ? `<span>Deps: ${t.depends_on.map((d) => `<code>${escapeHtml(d)}</code>`).join(" ")}</span>`
              : `<span>No deps</span>`;
          const lockBadge = t.gate_ready
            ? ""
            : `<span class="pill pill-blocked" title="${escapeHtml((t.gate_errors || []).join(" | "))}">Gate Locked</span>`;

          return `
            <article class="card ${isSelected ? "selected" : ""}" data-ticket-id="${escapeHtml(t.id)}">
              <div class="card-top">
                <span class="ticket-id">${escapeHtml(t.id)}</span>
                <span class="pill ${roleClass}">${escapeHtml(t.assigned_agent)}</span>
              </div>
              <p class="card-title">${escapeHtml(t.title)}</p>
              <div class="card-meta">
                <code>${escapeHtml(t.routine)}</code>
                ${approvalBadge}
                ${lockBadge}
              </div>
              <div class="card-meta" style="margin-top:0.3rem;">${depsHtml}</div>
            </article>
          `;
        })
        .join("");

      return `
        <div class="column">
          <div class="column-header">
            <span>${escapeHtml(col)}</span>
            <span class="column-count">${colTickets.length}</span>
          </div>
          <div class="card-list">
            ${cardsHtml || `<span class="subtitle">Empty</span>`}
          </div>
        </div>
      `;
    })
    .join("");

  container.querySelectorAll(".card").forEach((card) => {
    card.addEventListener("click", () => {
      selectedTicketId = card.dataset.ticketId;
      renderColumns();
      renderDrawer();
    });
  });
}

function renderIoList(items) {
  if (!items || !items.length) {
    return `<p class="subtitle">None documented.</p>`;
  }
  return `<ul class="io-list">${items
    .map((item) => {
      if (typeof item === "string") {
        return `<li><code>${escapeHtml(item)}</code></li>`;
      }
      const details = [item.type, item.shape, item.units].filter(Boolean).join(" &bull; ");
      return `<li><code>${escapeHtml(item.name)}</code> ${details ? `(${escapeHtml(details)})` : ""}</li>`;
    })
    .join("")}</ul>`;
}

function renderDrawer() {
  const emptyEl = document.getElementById("drawerEmpty");
  const contentEl = document.getElementById("drawerContent");
  const tickets = currentState?.board?.tickets || [];
  const ticket = tickets.find((t) => t.id === selectedTicketId);

  if (!ticket) {
    emptyEl.classList.remove("hidden");
    contentEl.classList.add("hidden");
    contentEl.innerHTML = "";
    return;
  }

  emptyEl.classList.add("hidden");
  contentEl.classList.remove("hidden");

  const k = findRoutineKnowledge(ticket);
  let knowledgeHtml = `<p class="subtitle">No extracted knowledge record matched <code>${escapeHtml(ticket.routine)}</code>.</p>`;
  if (k) {
    const questions = k.open_questions || [];
    const qHtml = questions.length
      ? questions
          .map((q, idx) => {
            const qText = typeof q === "string" ? q : q.question;
            const qAns = typeof q === "string" ? "" : q.answer || "";
            const isAns = typeof q === "object" && q.answered === true;
            return `
              <div class="question-box">
                <p><strong>Q${idx + 1}:</strong> ${escapeHtml(qText)} ${
              isAns ? `<span class="pill pill-approved">Answered</span>` : `<span class="pill pill-pending">Open</span>`
            }</p>
                <div class="row">
                  <input type="text" data-q-idx="${idx}" value="${escapeHtml(qAns)}" placeholder="Type engineer answer..." />
                  <button class="btn btn-secondary save-answer-btn" data-q-idx="${idx}" type="button">Save</button>
                </div>
              </div>
            `;
          })
          .join("")
      : `<p class="subtitle">No open questions.</p>`;

    knowledgeHtml = `
      <p><strong>Source:</strong> <code>${escapeHtml(k.file)}:L${escapeHtml(k.line_start)}-L${escapeHtml(k.line_end)}</code></p>
      <p><strong>Purpose:</strong> ${escapeHtml(k.purpose || "Not documented yet.")}</p>
      <p><strong>Inputs:</strong></p>
      ${renderIoList(k.inputs)}
      <p style="margin-top:0.45rem;"><strong>Outputs:</strong></p>
      ${renderIoList(k.outputs)}
      <p style="margin-top:0.45rem;"><strong>Equations:</strong></p>
      <ul class="eq-list">${(k.equations || []).map((eq) => `<li><code>${escapeHtml(eq)}</code></li>`).join("") || `<li class="subtitle">None recorded.</li>`}</ul>
      <p style="margin-top:0.45rem;"><strong>Numerical Risks:</strong></p>
      <ul class="eq-list">${(k.risks || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("") || `<li class="subtitle">None recorded.</li>`}</ul>
      <div style="margin-top:0.55rem;">
        <p><strong>Open Questions:</strong></p>
        ${qHtml}
        <button id="confirmKnowledgeBtn" class="btn btn-ghost" type="button" style="margin-top:0.35rem;">
          ${k.human_confirmed ? "Knowledge Confirmed (true)" : "Mark Knowledge Confirmed (true)"}
        </button>
      </div>
    `;
  }

  const gateBlockHtml = ticket.gate_ready
    ? `<span class="pill pill-approved">mme_board check-approved: PASS</span>`
    : `<div class="pill pill-blocked">${escapeHtml((ticket.gate_errors || []).join(" | "))}</div>`;

  contentEl.innerHTML = `
    <div>
      <div class="card-top">
        <span class="ticket-id">${escapeHtml(ticket.id)} &bull; ${escapeHtml(ticket.type)}</span>
        <span class="pill pill-role-${escapeHtml(ticket.assigned_agent)}">${escapeHtml(ticket.assigned_agent)}</span>
      </div>
      <h2 style="margin:0.2rem 0 0.4rem;font-size:1rem;">${escapeHtml(ticket.title)}</h2>
      <p class="subtitle">Status: <strong>${escapeHtml(ticket.status)}</strong> &bull; Lines: <code>${escapeHtml(ticket.source_lines)}</code></p>
      <div style="margin-top:0.45rem;">${gateBlockHtml}</div>
    </div>

    <div class="drawer-section">
      <h3>Legacy Context &amp; Knowledge</h3>
      ${knowledgeHtml}
    </div>

    <div class="drawer-section">
      <h3>Human Review &amp; Approval</h3>
      <textarea id="ticketNotesInput" class="notes-area" placeholder="Reviewer notes...">${escapeHtml(ticket.notes || "")}</textarea>
      <div class="drawer-actions">
        <button id="approveTicketBtn" class="btn btn-primary" type="button">Approve Ticket</button>
        <button id="saveNotesBtn" class="btn btn-ghost" type="button">Save Notes</button>
        <button id="rejectTicketBtn" class="btn btn-danger" type="button">Return to Review</button>
        <button id="retireTicketBtn" class="btn btn-ghost" type="button">Retire</button>
      </div>
    </div>
  `;

  async function runAction(fn) {
    try {
      await fn();
    } catch (err) {
      showToast(`Error: ${err.message}`);
    }
  }

  document.getElementById("approveTicketBtn").addEventListener("click", () =>
    runAction(async () => {
      const notes = document.getElementById("ticketNotesInput").value;
      await apiPost("/api/tickets/approve", {
        project: currentState.project,
        ticket_id: ticket.id,
        notes,
      });
      showToast(`Approved ${ticket.id} (approved_by_human: true).`);
      await loadState(currentState.project);
    })
  );

  document.getElementById("saveNotesBtn").addEventListener("click", () =>
    runAction(async () => {
      const notes = document.getElementById("ticketNotesInput").value;
      await apiPost("/api/tickets/notes", {
        project: currentState.project,
        ticket_id: ticket.id,
        notes,
      });
      showToast(`Saved notes for ${ticket.id}.`);
      await loadState(currentState.project);
    })
  );

  document.getElementById("rejectTicketBtn").addEventListener("click", () =>
    runAction(async () => {
      const notes = document.getElementById("ticketNotesInput").value;
      await apiPost("/api/tickets/reject", {
        project: currentState.project,
        ticket_id: ticket.id,
        status: "Needs User Review",
        notes,
      });
      showToast(`Returned ${ticket.id} to Needs User Review.`);
      await loadState(currentState.project);
    })
  );

  document.getElementById("retireTicketBtn").addEventListener("click", () =>
    runAction(async () => {
      const notes = document.getElementById("ticketNotesInput").value;
      await apiPost("/api/tickets/reject", {
        project: currentState.project,
        ticket_id: ticket.id,
        status: "Retired",
        notes,
      });
      showToast(`Retired ${ticket.id}.`);
      await loadState(currentState.project);
    })
  );

  if (k) {
    contentEl.querySelectorAll(".save-answer-btn").forEach((btn) => {
      btn.addEventListener("click", () =>
        runAction(async () => {
          const idx = Number(btn.dataset.qIdx);
          const input = contentEl.querySelector(`input[data-q-idx="${idx}"]`);
          await apiPost("/api/knowledge/answer", {
            project: currentState.project,
            routine_id: k.routine_id,
            question_index: idx,
            answer: input.value,
          });
          showToast(`Saved answer for Q${idx + 1}.`);
          await loadState(currentState.project);
        })
      );
    });

    const confirmBtn = document.getElementById("confirmKnowledgeBtn");
    if (confirmBtn) {
      confirmBtn.addEventListener("click", () =>
        runAction(async () => {
          await apiPost("/api/knowledge/answer", {
            project: currentState.project,
            routine_id: k.routine_id,
            human_confirmed: true,
          });
          showToast(`Confirmed knowledge for ${k.routine_id}.`);
          await loadState(currentState.project);
        })
      );
    }
  }
}

function renderToolRequests() {
  const countEl = document.getElementById("toolRequestCount");
  const listEl = document.getElementById("toolRequestList");
  const reqs = currentState?.tool_requests || [];
  countEl.textContent = `${reqs.length} request(s)`;
  listEl.innerHTML = reqs.length
    ? reqs
        .map(
          (r) => `
          <div class="tool-req-pill">
            <strong>${escapeHtml(r.ticket_id)}</strong>: <code>${escapeHtml(r.tool_name)}</code>
            <span class="pill pill-approved">${escapeHtml(r.scope)}</span>
            <div class="subtitle">${escapeHtml(r.purpose)}</div>
          </div>
        `
        )
        .join("")
    : `<span class="subtitle">No missing-tool requests logged yet.</span>`;
}

async function loadState(projectName = null) {
  const query = projectName ? `?project=${encodeURIComponent(projectName)}` : "";
  currentState = await apiGet(`/api/state${query}`);
  if (!selectedTicketId && currentState.board?.tickets?.length) {
    selectedTicketId = currentState.board.tickets[0].id;
  }
  renderProjectPicker();
  renderSiblingWarning();
  renderColumns();
  renderDrawer();
  renderToolRequests();
}

document.getElementById("projectSelect").addEventListener("change", (e) => {
  selectedTicketId = null;
  loadState(e.target.value).catch((err) => showToast(`Error: ${err.message}`));
});

document.getElementById("refreshBtn").addEventListener("click", () => {
  loadState(currentState?.project).catch((err) => showToast(`Error: ${err.message}`));
});

const toolModal = document.getElementById("toolModal");
document.getElementById("missingToolBtn").addEventListener("click", () => toolModal.showModal());
document.getElementById("closeToolModalBtn").addEventListener("click", () => toolModal.close());
document.getElementById("cancelToolBtn").addEventListener("click", () => toolModal.close());

document.getElementById("toolForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const toolName = document.getElementById("toolNameInput").value;
  const scope = document.getElementById("toolScopeInput").value;
  const purpose = document.getElementById("toolPurposeInput").value;
  try {
    const res = await apiPost("/api/tool-requests", {
      project: currentState?.project,
      tool_name: toolName,
      scope,
      purpose,
    });
    toolModal.close();
    e.target.reset();
    selectedTicketId = res.ticket.id;
    showToast(`Logged approved tool request ${res.ticket.id} (${toolName}).`);
    await loadState(currentState?.project);
  } catch (err) {
    showToast(`Error: ${err.message}`);
  }
});

loadState().catch((err) => showToast(`Failed to load MME board: ${err.message}`));
