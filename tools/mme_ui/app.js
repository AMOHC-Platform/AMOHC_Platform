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

function closeModalOnBackdrop(dialogEl, onClose) {
  dialogEl.addEventListener("click", (event) => {
    if (event.target === dialogEl) {
      dialogEl.close();
      if (onClose) onClose();
    }
  });
  dialogEl.addEventListener("cancel", () => {
    if (onClose) onClose();
  });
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

function formatPctMetric(val) {
  if (val === null || val === undefined) return "N/A";
  const num = Number(val);
  if (!Number.isFinite(num)) return "N/A";
  if (num === 0) return "0.0000%";
  return num < 1e-4 ? `${num.toExponential(3)}%` : `${num.toFixed(4)}%`;
}

function renderBenchmarkSummary() {
  const banner = document.getElementById("benchmarkBanner");
  const report = currentState?.benchmark_report;
  if (!report) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }

  const passed = Boolean(report.passed);
  const statusPill = passed
    ? `<span class="pill pill-approved">PASS</span>`
    : `<span class="pill pill-danger">FAIL</span>`;
  const leg = report.legacy_avg_seconds != null ? `${Number(report.legacy_avg_seconds).toFixed(4)} s` : (passed ? "N/A" : "skipped on FAIL");
  const mod = report.modern_avg_seconds != null ? `${Number(report.modern_avg_seconds).toFixed(4)} s` : "N/A";
  const spd = report.speedup != null ? `${Number(report.speedup).toFixed(2)}x` : "N/A";
  const maxDiff = report.max_diff != null ? Number(report.max_diff).toExponential(2) : "N/A";
  const maxPct = formatPctMetric(report.max_pct_error);
  const meanPct = formatPctMetric(report.mean_pct_error);
  const matchInfo =
    report.total_values != null && report.matched_values != null
      ? `${report.matched_values}/${report.total_values} values matched`
      : passed ? "Verified" : "Verification Error";

  const errHtml =
    !passed && report.error_detail
      ? `<div class="benchmark-error-note"><strong>Modernized Error Detail:</strong> ${escapeHtml(report.error_detail)}</div>`
      : "";

  banner.className = `benchmark-banner ${passed ? "benchmark-pass" : "benchmark-fail"}`;
  banner.innerHTML = `
    <div class="benchmark-header">
      <div class="benchmark-title">${statusPill} <strong>Legacy vs. Modernized Benchmark &amp; Accuracy</strong> <span class="subtitle">(${escapeHtml(matchInfo)})</span></div>
      <span class="subtitle">${report.sandbox_backend ? `Sandbox: <code>${escapeHtml(report.sandbox_backend)}</code>` : "Local run"}${report.benchmark_runs ? ` &bull; ${escapeHtml(report.benchmark_runs)} run(s)` : ""}</span>
    </div>
    <div class="benchmark-metrics">
      <div class="benchmark-stat"><span>Legacy Avg</span><strong>${escapeHtml(leg)}</strong></div>
      <div class="benchmark-stat"><span>Modernized Avg</span><strong>${escapeHtml(mod)}</strong></div>
      <div class="benchmark-stat"><span>Speedup</span><strong>${escapeHtml(spd)}</strong></div>
      <div class="benchmark-stat"><span>Max Abs Error</span><strong>${escapeHtml(maxDiff)}</strong></div>
      <div class="benchmark-stat"><span>Max % Error</span><strong class="${!passed ? "text-danger" : ""}">${escapeHtml(maxPct)}</strong></div>
      <div class="benchmark-stat"><span>Mean % Error</span><strong>${escapeHtml(meanPct)}</strong></div>
    </div>
    ${errHtml}
  `;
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

function matchesSearchFilter(ticket, query) {
  if (!query) return true;
  const hay = `${ticket.id} ${ticket.title} ${ticket.routine} ${ticket.assigned_agent} ${ticket.type}`.toLowerCase();
  return hay.includes(query);
}

function formatInlineCode(value) {
  return escapeHtml(value).replace(/`([^`]+)`/g, "<code>$1</code>");
}

function renderGateBox(ticket, allTickets) {
  if (ticket.gate_ready) {
    return `
      <div class="gate-box gate-box-pass">
        <div class="gate-box-title">Gate Ready &bull; <code>check-approved</code> PASS</div>
        <div class="subtitle" style="color:#bbf7d0;">Human approved and all dependencies verified.</div>
      </div>
    `;
  }

  const byId = Object.fromEntries(allTickets.map((t) => [t.id, t]));
  const items = [];
  if (!ticket.approved_by_human) {
    items.push("<li><strong>Human Approval:</strong> Pending review (click <em>Approve Ticket</em> below).</li>");
  }
  if (ticket.status === "Retired") {
    items.push("<li><strong>Status:</strong> Ticket is <code>Retired</code>.</li>");
  }
  for (const depId of ticket.depends_on || []) {
    const dep = byId[depId];
    if (!dep) {
      items.push(`<li><code>${escapeHtml(depId)}</code>: Missing dependency ticket.</li>`);
    } else if (dep.status !== "Verified") {
      items.push(
        `<li><code>${escapeHtml(depId)}</code> (<code>${escapeHtml(dep.routine)}</code>): ` +
          `currently <strong>${escapeHtml(dep.status)}</strong> &rarr; needs <code>Verified</code>.</li>`
      );
    }
  }

  if (!items.length && ticket.gate_errors?.length) {
    for (const err of ticket.gate_errors) {
      items.push(`<li>${formatInlineCode(err)}</li>`);
    }
  }

  return `
    <div class="gate-box gate-box-fail">
      <div class="gate-box-title">Gate Locked &bull; Blocked By:</div>
      <ul class="gate-list">${items.join("")}</ul>
    </div>
  `;
}

function renderNonRoutineContext(ticket) {
  const scopeByType = {
    test: "Standalone automated unit tests verifying all ported routines before running full golden output comparison.",
    verify: "Full end-to-end verification against the trusted golden output baseline using tools/verify.py (checks tolerances, NaN/Inf, timeouts, and legacy vs. modern speed).",
    tool_request: "Requested helper tool ticket queued for create-tool generation or local adapter wiring.",
    optimize: "Post-correctness performance optimization pass (only runs after baseline verification passes).",
    structure: "Structure-only layout organization matching legacy folder/file hierarchy with zero logic/math changes.",
  };
  const desc = scopeByType[ticket.type] || "Conversion workflow task tracked on the MME Kanban board.";
  return `
    <div class="scope-card">
      <p class="section-label" style="margin-top:0;">Task Scope (${escapeHtml(ticket.type)})</p>
      <p style="margin:0.25rem 0 0;">${escapeHtml(desc)}</p>
    </div>
  `;
}

function renderColumns() {
  const container = document.getElementById("kanbanColumns");
  const columns = currentState?.columns || [];
  const tickets = currentState?.board?.tickets || [];
  const query = (document.getElementById("searchInput").value || "").trim().toLowerCase();

  container.innerHTML = columns
    .map((col) => {
      const colTickets = tickets.filter((t) => t.status === col && matchesSearchFilter(t, query));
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
            : `<span class="pill pill-blocked" title="${escapeHtml((t.gate_errors || []).join(" | ").replaceAll("`", ""))}">Gate Locked</span>`;

          return `
            <article class="card ${isSelected ? "selected" : ""}" data-ticket-id="${escapeHtml(t.id)}" tabindex="0" role="button">
              <div class="card-top">
                <span class="ticket-id">${escapeHtml(t.id)} &bull; ${escapeHtml(t.type)}</span>
                <span class="pill ${roleClass}">${escapeHtml(t.assigned_agent)}</span>
              </div>
              <p class="card-title">${escapeHtml(t.title)}</p>
              <div class="card-meta">
                <code>${escapeHtml(t.routine)}</code>
                ${approvalBadge}
                ${lockBadge}
              </div>
              <div class="card-meta" style="margin-top:0.35rem;">${depsHtml}</div>
            </article>
          `;
        })
        .join("");

      return `
        <div class="column" data-col="${escapeHtml(col)}">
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
    const openCard = () => {
      selectedTicketId = card.dataset.ticketId;
      renderColumns();
      openTicketModal();
    };
    card.addEventListener("click", openCard);
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openCard();
      }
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

function closeTicketModal() {
  const modal = document.getElementById("ticketModal");
  if (modal.open) modal.close();
  selectedTicketId = null;
  renderColumns();
}

function openTicketModal() {
  const modal = document.getElementById("ticketModal");
  const cardEl = document.getElementById("ticketModalCard");
  const tickets = currentState?.board?.tickets || [];
  const ticket = tickets.find((t) => t.id === selectedTicketId);

  if (!ticket) {
    closeTicketModal();
    return;
  }

  const k = findRoutineKnowledge(ticket);
  let knowledgeLeftHtml = renderNonRoutineContext(ticket);
  let ioSidebarHtml = "";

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

    knowledgeLeftHtml = `
      <div>
        <p class="section-label">Purpose</p>
        <p style="margin:0.2rem 0 0;font-size:0.9rem;">${escapeHtml(k.purpose || "Not documented yet.")}</p>
      </div>
      <div>
        <p class="section-label">Equations</p>
        <ul class="eq-list">${(k.equations || []).map((eq) => `<li><code>${escapeHtml(eq)}</code></li>`).join("") || `<li class="subtitle">None recorded.</li>`}</ul>
      </div>
      <div>
        <p class="section-label">Numerical Risks &amp; Guardrails</p>
        <ul class="eq-list">${(k.risks || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("") || `<li class="subtitle">None recorded.</li>`}</ul>
      </div>
      <div>
        <p class="section-label">Open Questions</p>
        ${qHtml}
        <button id="confirmKnowledgeBtn" class="btn btn-ghost" type="button" style="margin-top:0.35rem;">
          ${k.human_confirmed ? "Knowledge Confirmed (true)" : "Mark Knowledge Confirmed (true)"}
        </button>
      </div>
    `;

    ioSidebarHtml = `
      <div class="jira-sidebar-card">
        <p class="section-label" style="margin-top:0;">Source &amp; Interface</p>
        <div class="meta-row">
          <span class="meta-label">File</span>
          <code>${escapeHtml(k.file)}:L${escapeHtml(k.line_start)}-L${escapeHtml(k.line_end)}</code>
        </div>
        <div>
          <span class="meta-label" style="font-size:0.8rem;">Inputs</span>
          ${renderIoList(k.inputs)}
        </div>
        <div>
          <span class="meta-label" style="font-size:0.8rem;">Outputs</span>
          ${renderIoList(k.outputs)}
        </div>
      </div>
    `;
  }

  const gateBlockHtml = renderGateBox(ticket, tickets);
  const ticketsById = Object.fromEntries(tickets.map((t) => [t.id, t]));

  const depsPills =
    ticket.depends_on && ticket.depends_on.length
      ? ticket.depends_on
          .map((d) => {
            const depTicket = ticketsById[d];
            const isDone = depTicket && depTicket.status === "Verified";
            const statusLabel = depTicket ? depTicket.status : "Missing";
            return `<button class="dep-chip ${isDone ? "dep-chip-done" : ""}" data-jump-ticket="${escapeHtml(d)}" type="button" title="${escapeHtml(d)}: ${escapeHtml(statusLabel)}">${escapeHtml(d)}</button>`;
          })
          .join(" ")
      : `<span class="subtitle">None</span>`;

  cardEl.innerHTML = `
    <div class="jira-modal-header">
      <div>
        <div class="card-meta" style="margin-bottom:0.35rem;">
          <span class="ticket-id">${escapeHtml(ticket.id)}</span>
          <span class="pill pill-muted">${escapeHtml(ticket.type)}</span>
          <span class="pill pill-role-${escapeHtml(ticket.assigned_agent)}">${escapeHtml(ticket.assigned_agent)}</span>
          <span><code>${escapeHtml(ticket.routine)}</code></span>
        </div>
        <h2 style="margin:0;font-size:1.15rem;">${escapeHtml(ticket.title)}</h2>
      </div>
      <button id="closeTicketModalBtn" class="btn-icon" type="button" aria-label="Close modal">&times;</button>
    </div>

    <div class="jira-modal-grid">
      <div class="jira-pane">
        ${knowledgeLeftHtml}
        <div>
          <p class="section-label">Reviewer Notes</p>
          <textarea id="ticketNotesInput" class="notes-area" placeholder="Reviewer notes...">${escapeHtml(ticket.notes || "")}</textarea>
        </div>
      </div>

      <div class="jira-pane">
        <div class="jira-sidebar-card">
          <div class="meta-row">
            <span class="meta-label">Status</span>
            <strong>${escapeHtml(ticket.status)}</strong>
          </div>
          <div class="meta-row">
            <span class="meta-label">Lines</span>
            <code>${escapeHtml(ticket.source_lines)}</code>
          </div>
          <div class="meta-row">
            <span class="meta-label">Dependencies</span>
            <span>${depsPills}</span>
          </div>
          <div class="meta-row">
            <span class="meta-label">Human Approved</span>
            <span class="pill ${ticket.approved_by_human ? "pill-approved" : "pill-pending"}">${ticket.approved_by_human ? "true" : "false"}</span>
          </div>
          <div>${gateBlockHtml}</div>

          <div class="drawer-actions" style="margin-top:0.35rem;">
            <button id="approveTicketBtn" class="btn btn-primary" type="button">Approve Ticket</button>
            <button id="saveNotesBtn" class="btn btn-ghost" type="button">Save Notes</button>
            <button id="rejectTicketBtn" class="btn btn-danger" type="button">Return to Review</button>
            <button id="retireTicketBtn" class="btn btn-ghost" type="button">Retire</button>
          </div>
        </div>
        ${ioSidebarHtml}
      </div>
    </div>
  `;

  if (!modal.open) {
    modal.showModal();
  }

  document.getElementById("closeTicketModalBtn").addEventListener("click", closeTicketModal);

  cardEl.querySelectorAll(".dep-chip[data-jump-ticket]").forEach((chip) => {
    chip.addEventListener("click", () => {
      selectedTicketId = chip.dataset.jumpTicket;
      renderColumns();
      openTicketModal();
    });
  });

  async function runAction(fn, keepOpen = false) {
    try {
      await fn();
      if (!keepOpen) {
        closeTicketModal();
      } else {
        await loadState(currentState.project, true);
      }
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
      showToast(`Approved ${ticket.id} -> moved to Approved.`);
      await loadState(currentState.project, false);
    }, false)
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
    }, true)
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
      await loadState(currentState.project, false);
    }, false)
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
      await loadState(currentState.project, false);
    }, false)
  );

  if (k) {
    cardEl.querySelectorAll(".save-answer-btn").forEach((btn) => {
      btn.addEventListener("click", () =>
        runAction(async () => {
          const idx = Number(btn.dataset.qIdx);
          const input = cardEl.querySelector(`input[data-q-idx="${idx}"]`);
          await apiPost("/api/knowledge/answer", {
            project: currentState.project,
            routine_id: k.routine_id,
            question_index: idx,
            answer: input.value,
          });
          showToast(`Saved answer for Q${idx + 1}.`);
        }, true)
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
        }, true)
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

async function loadState(projectName = null, keepModalOpen = false) {
  const query = projectName ? `?project=${encodeURIComponent(projectName)}` : "";
  currentState = await apiGet(`/api/state${query}`);
  renderProjectPicker();
  renderSiblingWarning();
  renderBenchmarkSummary();
  renderColumns();
  renderToolRequests();
  if (keepModalOpen && selectedTicketId) {
    openTicketModal();
  }
}

document.getElementById("searchInput").addEventListener("input", renderColumns);

document.getElementById("projectSelect").addEventListener("change", (e) => {
  closeTicketModal();
  loadState(e.target.value, false).catch((err) => showToast(`Error: ${err.message}`));
});

document.getElementById("refreshBtn").addEventListener("click", () => {
  const keepOpen = document.getElementById("ticketModal").open;
  loadState(currentState?.project, keepOpen).catch((err) => showToast(`Error: ${err.message}`));
});

const ticketModal = document.getElementById("ticketModal");
closeModalOnBackdrop(ticketModal, () => {
  selectedTicketId = null;
  renderColumns();
});

const toolModal = document.getElementById("toolModal");
closeModalOnBackdrop(toolModal);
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
    await loadState(currentState?.project, true);
  } catch (err) {
    showToast(`Error: ${err.message}`);
  }
});

loadState(null, false).catch((err) => showToast(`Failed to load MME board: ${err.message}`));
