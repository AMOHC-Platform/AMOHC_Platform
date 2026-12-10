const state = {
  jobs: [],
  currentJob: null,
  selectedUnitId: null,
};

async function api(url, opts = {}) {
  const res = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}

function esc(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

async function init() {
  const h = await api("/api/health");
  document.getElementById("healthPill").textContent =
    `Step 1 Ready • ${h.llm_active ? "LLM Extractor" : "AST+Doc Extractor"}`;

  const bm = await api("/api/benchmarks");
  const bmSel = document.getElementById("benchmarkSelect");
  bmSel.innerHTML = "";
  bm.benchmarks.forEach((b) => {
    const o = document.createElement("option");
    o.value = b.rel_path;
    o.textContent = b.name;
    bmSel.appendChild(o);
  });
  bmSel.addEventListener("change", () => {
    document.getElementById("locationInput").value = bmSel.value;
  });

  document.getElementById("inputKind").addEventListener("change", (e) => {
    const k = e.target.value;
    document.getElementById("snippetPanel").classList.toggle("hidden", k !== "snippet");
    document.getElementById("benchmarkSelect").classList.toggle("hidden", k !== "local_path");
    document.getElementById("locationInput").classList.toggle("hidden", k === "snippet");
    if (k === "git_url") {
      document.getElementById("locationInput").value = "https://gitlab.mpcdf.mpg.de/mjr/nscouette";
    } else if (k === "local_path") {
      document.getElementById("locationInput").value = bmSel.value || "benchmarks";
    }
  });

  document.querySelectorAll(".tab").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x.dataset.tab === b.dataset.tab));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${b.dataset.tab}`));
    });
  });

  document.getElementById("btnRunStep1").addEventListener("click", runIngest);
  document.getElementById("jobSelect").addEventListener("change", (e) => loadJob(e.target.value));
  document.getElementById("btnDeleteJob").addEventListener("click", deleteCurrentJob);
  document.getElementById("btnAttachDoc").addEventListener("click", attachDoc);

  await refreshJobs();
}

async function refreshJobs() {
  const data = await api("/api/jobs");
  state.jobs = data.jobs || [];
  const sel = document.getElementById("jobSelect");
  const prev = sel.value;
  sel.innerHTML = "";
  if (!state.jobs.length) {
    const o = document.createElement("option");
    o.value = "";
    o.textContent = "(No stored jobs)";
    sel.appendChild(o);
    state.currentJob = null;
    renderAll();
    return;
  }
  state.jobs.forEach((j) => {
    const o = document.createElement("option");
    o.value = j.job_id;
    o.textContent = `${j.job_id} (${j.origin_kind}) [${j.status}]`;
    sel.appendChild(o);
  });
  const chosen = state.jobs.some((j) => j.job_id === prev) ? prev : state.jobs[0].job_id;
  sel.value = chosen;
  await loadJob(chosen);
}

async function runIngest() {
  const kind = document.getElementById("inputKind").value;
  const location = document.getElementById("locationInput").value.trim();
  const body = { kind, location };
  if (kind === "snippet") {
    body.filename = document.getElementById("snippetFilename").value.trim() || "snippet.f90";
    body.code = document.getElementById("snippetCode").value;
    const docTxt = document.getElementById("docContent").value.trim();
    if (docTxt) {
      body.docs = [{ filename: document.getElementById("docFilename").value.trim() || "notes.md", content: docTxt }];
    }
  }
  const btn = document.getElementById("btnRunStep1");
  btn.disabled = true;
  try {
    const job = await api("/api/jobs/ingest", { method: "POST", body: JSON.stringify(body) });
    await refreshJobs();
    await loadJob(job.job_id);
  } catch (err) {
    alert("Step 1 failed: " + err.message);
  } finally {
    btn.disabled = false;
  }
}

async function loadJob(jobId) {
  if (!jobId) return;
  const job = await api(`/api/jobs/${jobId}`);
  state.currentJob = job;
  const cards = job.knowledge ? Object.keys(job.knowledge.unit_cards || {}) : [];
  if (!state.selectedUnitId || !cards.includes(state.selectedUnitId)) {
    state.selectedUnitId = cards[0] || null;
  }
  renderAll();
  await loadStorageFiles(jobId);
}

async function deleteCurrentJob() {
  if (!state.currentJob) return;
  await api(`/api/jobs/${state.currentJob.job_id}`, { method: "DELETE" });
  state.currentJob = null;
  state.selectedUnitId = null;
  await refreshJobs();
}

async function attachDoc() {
  if (!state.currentJob) return;
  const filename = document.getElementById("extraDocName").value.trim() || "notes.md";
  const content = document.getElementById("extraDocText").value;
  if (!content.trim()) return;
  const updated = await api(`/api/jobs/${state.currentJob.job_id}/docs`, {
    method: "POST",
    body: JSON.stringify({ filename, content }),
  });
  state.currentJob = updated;
  renderAll();
}

async function loadStorageFiles(jobId) {
  const data = await api(`/api/jobs/${jobId}/files`);
  const list = document.getElementById("storedFilesList");
  list.innerHTML = (data.files || [])
    .map((f) => `<div class="file-row" data-rel="${esc(f.rel_path)}"><span>${esc(f.rel_path)}</span><span>${f.size_bytes}B</span></div>`)
    .join("");
  list.querySelectorAll(".file-row").forEach((row) => {
    row.addEventListener("click", async () => {
      const fdata = await api(`/api/jobs/${jobId}/file?rel_path=${encodeURIComponent(row.dataset.rel)}`);
      document.getElementById("storedFilePreview").textContent = fdata.content;
    });
  });
}

function renderAll() {
  const job = state.currentJob;
  document.getElementById("btnAttachDoc").disabled = !job;
  document.getElementById("pillStorage").classList.toggle("done", !!job);
  document.getElementById("pillGraph").classList.toggle("done", !!(job && job.dependency_graph));
  document.getElementById("pillExtractor").classList.toggle("done", !!(job && job.knowledge));
  document.getElementById("jobStatusBadge").textContent = job ? `${job.job_id} • ${job.status.toUpperCase()}` : "NO JOB LOADED";

  if (!job || !job.dependency_graph) {
    document.getElementById("unitCountBadge").textContent = "0";
    document.getElementById("unitList").innerHTML = `<div class="empty-state">Ingest a repo or snippet to begin Step 1.</div>`;
    document.getElementById("projectKnowledgeBox").innerHTML = "";
    document.getElementById("unitCardBox").innerHTML = "";
    return;
  }

  const g = job.dependency_graph;
  const k = job.knowledge;
  const cards = k ? k.unit_cards : {};
  const cardIds = Object.keys(cards);

  document.getElementById("unitCountBadge").textContent = String(cardIds.length);
  document.getElementById("triagePills").innerHTML = `
    <span class="tag good">Core: ${(g.triage_summary.core_physics || []).length} files</span>
    <span class="tag skip">Skipped timers: ${(g.triage_summary.skip_timer_or_plumbing || []).length}</span>
    <span class="tag">Libs: ${(g.external_libraries || []).join(", ") || "pure Fortran"}</span>
  `;

  const unitList = document.getElementById("unitList");
  unitList.innerHTML = "";
  cardIds.forEach((uid) => {
    const c = cards[uid];
    const div = document.createElement("div");
    div.className = "unit-item" + (uid === state.selectedUnitId ? " selected" : "");
    div.innerHTML = `
      <div class="unit-title">${esc(uid)}</div>
      <div class="unit-meta">
        <span class="tag">Wave ${c.wave_index}</span>
        <span class="tag">${esc(c.triage_bucket)}</span>
      </div>`;
    div.addEventListener("click", () => {
      state.selectedUnitId = uid;
      renderAll();
    });
    unitList.appendChild(div);
  });

  if (k) {
    document.getElementById("projectKnowledgeBox").innerHTML = `
      <div class="card"><h4>Executive Summary</h4><p>${esc(k.executive_summary)}</p><p style="color:var(--muted)">${esc(k.domain_and_equations)}</p></div>
      <div class="card"><h4>Build &amp; Preprocessor Clues</h4><ul>${k.build_and_run_instructions.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
      <div class="card"><h4>Global State &amp; Test Oracles</h4><ul>${k.global_state_overview.concat(k.recommended_test_oracles.slice(0, 3)).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
    `;

    const selCard = cards[state.selectedUnitId];
    if (selCard) {
      document.getElementById("unitCardBox").innerHTML = `
        <div class="card">
          <h4>${esc(selCard.unit_id)} (Wave ${selCard.wave_index} • ${esc(selCard.extractor_backend)})</h4>
          <p><strong>Plain-English Purpose:</strong> ${esc(selCard.purpose_plain_english)}</p>
          <p><strong>Math &amp; Physics:</strong> ${esc(selCard.math_and_physics)}</p>
          <p><strong>Shared State / Modules:</strong> ${esc((selCard.shared_state_mutations || []).join("; ") || "Pure arguments")}</p>
          <p><strong>Edge Cases:</strong> ${esc((selCard.edge_cases_and_special_modes || []).join(" | ") || "None flagged")}</p>
          <p><strong>Test Invariant Ideas:</strong> ${esc((selCard.invariants_and_test_ideas || []).join(" | "))}</p>
          <p style="color:var(--muted);font-family:var(--mono);font-size:11px"><strong>Context Used:</strong> ${esc(JSON.stringify(selCard.context_used))}</p>
        </div>`;
    }
  }

  document.getElementById("graphMetricsBox").innerHTML = `
    <div class="card"><h4>Files &amp; Lines</h4><p>${g.metrics.total_files} files (${g.metrics.core_lines} core lines, ${g.metrics.skipped_lines} skipped lines)</p></div>
    <div class="card"><h4>#ifdef Flags</h4><p>${esc((g.preprocessor_flags || []).join(", ") || "None")}</p></div>
    <div class="card"><h4>External Libraries</h4><p>${esc((g.external_libraries || []).join(", ") || "None")}</p></div>
  `;

  document.getElementById("wavesContainer").innerHTML = (g.migration_waves || [])
    .map((w, idx) => `<div class="wave-row"><strong>Wave ${idx}</strong><div class="unit-meta" style="margin-top:6px">${w.map((u) => `<span class="tag">${esc(u)} → [${esc((g.call_graph[u] || []).join(", ") || "leaf")}]</span>`).join(" ")}</div></div>`)
    .join("");
}

init();
