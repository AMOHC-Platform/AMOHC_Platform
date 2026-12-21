# AMOHC Platform

An agentic workflow workspace for converting legacy high-performance computing (HPC) codebases into modern code while keeping math, behavior, and results verified step by step.

Designed to be used inside agentic tools such as Google Antigravity or Claude Code, where the tool handles model execution and agents follow structured rules, skills, and verification scripts.

## How AMOHC Works (System Design)

![AMOHC End-State System Design](docs/assets/amohc-system-design.jpg)

1. **Auto-Connect (`Start`):** An HPC engineer opens Antigravity or Claude Code on any legacy repo (`Fortran / C / C++ / MPI / GPU / Slurm`), confirms the license, captures a **Golden Baseline**, and plugs in custom lab tools if needed via the **Extensible Tool Harness**.
2. **Understand Before Coding (`Lab Machine`):** AMOHC builds the dependency graph, extracts science and exact source line citations into a private Knowledge Base.
3. **Human Gate & Missing-Tool Auto-PR (`Local MME Kanban App`):** Extracted context and conversion tickets appear on a local Kanban board—agents work **only** after the engineer reviews and clicks **APPROVE**. If a needed tool doesn't exist in AMOHC yet (e.g., HDF5 or Slurm helper), the engineer can approve adding it right through the MME app, which scaffolds it and **automatically opens a Pull Request** to contribute reusable tools back to AMOHC.
4. **Manager + Specialist Agents (`Lab Machine`):** The **Manager** dispatches approved tickets to **Porter** (1 routine at a time), **Verifier** (`atol`/`rtol`, `NaN`/Crash/Timeout = `FAIL`, runtime speedup), and **Optimizer** (*only* after `PASS`), protected by planted-bug benchmarks and CI locks.
5. **Privacy Filter → Self-Evolving Central Brain (`Online`):** After real runs, sanitized Lesson Cards (with zero lab code) go through PR review into the **Self-Evolving Central Brain** so AMOHC learns from every user run.
6. **MCP Server & Auto-Synced Docs (`Online`):** The read-only **AMOHC MCP Server** (`amohcmcp.vercel.app` or offline `stdio`) feeds reviewed skills, tools, and the evolving brain back into any AI editor.

## Documentation (`v0.2.0`)

All documentation lives in [`docs/`](docs/overview.md) and [`CHANGELOG.md`](CHANGELOG.md) (auto-synced to `nikhilchakravarthy.me/amohc`):

- **[Overview](docs/overview.md)** — Core goals, safety principles, and capability map
- **[Quickstart](docs/quickstart.md)** — Reproducible `heat1d_c` walkthrough (`PASS` + planted-bug `FAIL`)
- **[Adapter Setup](docs/adapter-setup.md)** — Configuring & validating `connectors/<project>/connector.yaml`
- **[Workflow, Roles & Skills](docs/workflow.md)** — 7-step flow, `.agents/` 4-layer design, and MME approval gates
- **[Verification & Sandboxing](docs/verification.md)** — `atol`/`rtol` math, `NaN`/`Inf` guards, `--sandbox`, and CI locks
- **[MCP Tools Reference](docs/mcp-tools.md)** — Read-only online & air-gapped `stdio` MCP server design
- **[Architecture](docs/architecture.md)** — Local vs. online boundaries, extensible tool harness, and evolving brain
- **[Changelog](CHANGELOG.md)** — Versioned release notes (`v0.2.0`)

## Platform Inventory (What Exists vs. Planned)

Legend: **`Ready`** = live in the repo now | **`Planned (AMO-*)`** = tracked on the Linear roadmap.

### 1. Agents & Roles (`.agents/roles/` — `7` Specialist Roles inside Antigravity / Claude Code)
AMOHC does **not** run custom LLM APIs—your AI editor runs specialist **Roles** (WHO + permissions), which follow **Workflows** (`.agents/workflows/`) and load pure reusable **Skills** (`.agents/skills/`):
1. **Manager** (`.agents/roles/manager.md`) — **`Ready` (`AMO-25`)** — Follows `.agents/workflows/modernize-codebase.md`, reads `board.json`, and dispatches **only** human-approved tickets in dependency order.
2. **Mapper** (`.agents/roles/mapper.md`) — **`Ready` (`AMO-14`)** — Maps every source file, routine, and dependency edge read-only.
3. **Extractor** (`.agents/roles/extractor.md`) — **`Ready` (`AMO-14`)** — Documents purpose, inputs/outputs, equations, risks, and source line ranges; asks the engineer when unsure.
4. **Porter** (`.agents/roles/porter.md`) — **`Ready` (`AMO-33`)** — Converts one human-approved routine at a time without altering the science or legacy files.
5. **Structurer** (`.agents/roles/structurer.md`) — **`Ready` (`AMO-35`)** — Mirrors `project.legacy_path` folder/file layout inside `project.modern_output_path` with zero math/logic changes and mandatory before/after verification.
6. **Verifier** (`.agents/roles/verifier.md`) — **`Ready` (`AMO-33`, `AMO-34`)** — Runs strict tolerance checks (`atol`/`rtol`), enforces `FAIL` on `NaN`/crashes/timeouts, and records speedups.
7. **Optimizer** (`.agents/roles/optimizer.md`) — **`Ready` (`AMO-14`)** — Improves performance **only** after correctness passes, then re-verifies.

---

### 2. Tools (`14` Ready Core CLI Tools + Read-Only MCP Server)
Deterministic scripts run on the lab's machine so AI never guesses math or checks:
1. `tools/check_connector.py` — **`Ready` (`AMO-4`)** — Validates `connector.yaml` paths, license flags, tolerances, and timeouts before running.
2. `tools/verify.py` — **`Ready` (`AMO-5`, `AMO-18`, `AMO-34`)** — Runs converted code against single or multi-file golden outputs (`PASS` / `FAIL`), forwards `execution.env`, rejects `NaN`/crashes/timeouts, measures speed, and supports `--sandbox` execution.
3. `tools/sandbox_run.py` + `docker/Dockerfile.sandbox` — **`Ready` (`AMO-34`)** — Runs build/verification commands inside an isolated Linux container (`docker`/`podman`, non-root, `--network=none`, pre-bundled `gfortran`/`gcc`/OpenMPI/FFTW3/BLAS/LAPACK/CMake/`scipy`, read-only `AMOHC_LEGACY_DIR`) or via the Windows WSL 2 bridge (`--backend wsl`), plus safe out-of-tree `--stage-legacy` staging.
4. `tools/check_structure_equivalence.py` — **`Ready` (`AMO-35`)** — AST-based guard proving structure-only layout reorganizations leave function signatures, bodies, classes, and constants untouched.
5. `tools/setup_adapter.py` — **`Ready` (`AMO-19`)** — Read-only repo scanner and interactive draft generator (`scan --probe-env` / `draft --out-of-tree`) detecting license, build/CI/arch files, C/Fortran/MPI/FFTW/BLAS/LAPACK dependencies, validation scripts/inputs, and initializing `connector.yaml`, `progress.md`, and optional `setup_env.sh`.
6. `tools/map_deps.py` — **`Ready` (`AMO-13`)** — Parses Fortran/C/C++/CUDA files read-only into a dependency graph (`dep_graph.json`) and bottom-up port order.
7. `tools/check_knowledge.py` — **`Ready` (`AMO-23`)** — Blocks porting if line citations, open questions, or human confirmations are missing in `knowledge.json`.
8. `tools/mme_board.py` — **`Ready` (`AMO-24`)** — Generates isolated per-project Kanban boards (`work/<project>/board.json`), protects existing/pending tickets (`--merge` / `--force`), warns about pending sibling projects (`list-pending`), and enforces `approved_by_human == true` + `Verified` dependencies (`check-approved`).
9. `tools/run_benchmarks.py` — **`Ready` (`AMO-20`)** — Runs all C and Fortran connectors plus planted-bug regression checks (`benchmarks/RESULTS.md`) with `0` false passes and CI gating (supports `--sandbox` and `--json`).
10. `tools/mme_server.py` + `tools/mme_ui/` — **`Ready` (`AMO-26`)** — Serves the 100% local `127.0.0.1` MME Kanban web UI for inspecting legacy context, answering open questions, approving tickets (`board.json`), and logging missing-tool requests (`create-tool`).
11. `tools/_template.py` + `tools/registry.yaml` — **`Ready` (`AMO-29`, `AMO-30`)** — Extensible plug-in tool SDK (`--connector`, `--json`, `--sandbox`, custom parser hooks, exit codes `0`/`1`/`2`, safety guards), `execution.submit_cmd` / `verification.extractor_cmd` hooks, and capability-tagged registry ([contributor guide](docs/contributing-tools.md)); lab-specific helpers stay in `connectors/<name>/tools/`.
12. `tools/eval_harness.py` — **`Ready` (`AMO-29`)** — Automated agentic harness evaluator checking registry/disk sync, `.agents/` role & skill wiring, adapter-local tools, end-to-end multi-agent workflow replay, and red-team safety guardrails.
13. `tools/check_lesson.py` — **`Ready` (`AMO-31`)** — Validates Lesson Card schema, strips/blocks private paths, emails, secrets, and project identifiers, and safely rebuilds `knowledge_base/index.json` before a Lesson Card joins the **Self-Evolving Central Brain**.
14. `tools/check_env.py` — **`Ready`** — One-shot preflight probe of host/Docker/Podman/WSL toolchains, MPI/FFTW3/BLAS/LAPACK/HDF5 libraries, and runnable Python runtimes (catching OS App Control blocks) with single-command setup recipes.
* **AMOHC MCP Server (`mcp_server/`)** — **`Ready` (`AMO-10`, `AMO-11`, `AMO-39`, `AMO-32`)** — Read-only online (`amohcmcp.vercel.app`) + offline `stdio` server providing `get_version`, `list_skills`, `get_skill`, `list_roles`, `get_role`, `get_workflow`, `get_connector_template`, `list_docs`, `get_doc`, `search_lessons`, and `get_lesson`.

---

### 3. Workflows & Skills (`.agents/workflows/` + `.agents/skills/` + `.github/workflows/`)
* **7-Step Modernization Workflow (`.agents/workflows/modernize-codebase.md` — `Ready`):**
  1. Build & run legacy code; save golden outputs.
  2. Map files/routines & build dependency graph.
  3. Extract knowledge with source line citations (ask engineer when unsure).
  4. Plan bottom-up order & get **human approval** (MME Kanban).
  5. Port one routine at a time (`Porter`).
  6. Verify correctness & speed (`Verifier` — fix and repeat).
  7. Optimize **only** after correctness passes (`Optimizer`).
* **Pure Reusable Skill Playbooks (`.agents/skills/` — `10` Ready):**
  * **`Ready`:** `setup-adapter` (`AMO-19`), `map-codebase` (`AMO-14`), `extract-knowledge` (`AMO-14`), `plan-port` (`AMO-14`), `mme-manager` (`AMO-25`), `port-routine` (`AMO-6`), `structure-mirror` (`AMO-35`), `verify-and-benchmark` (`AMO-6`, `AMO-34`), `create-tool` (`AMO-30`), `distill-lesson` (`AMO-31`)
* **Automated GitHub CI Workflows (`.github/workflows/` — `2` Ready):**
  1. Verification & Planted-Bug Benchmark CI (`.github/workflows/ci.yml` — **`Ready` (`AMO-8`, `AMO-20`, `AMO-29`)**) → runs `pytest`, `check_connector.py`, `tools/run_benchmarks.py`, `tools/eval_harness.py`, and Docker sandbox smoke tests
  2. Portfolio Docs Auto-Sync (`.github/workflows/sync-portfolio-docs.yml` — **`Ready` (`AMO-28`)**) → refreshes `nikhilchakravarthy.me/amohc` on `docs/**` or `CHANGELOG.md` merge to `main`

---

### 4. Lesson Cards & Self-Evolving Central Brain (`knowledge_base/lessons/` — `3` Seeded on Disk (`AMO-23`); Sanitizer `Ready` (`AMO-31`))
A **Lesson Card** is a small, sanitized rule (`id`, `languages`, `topic`, `symptom`, `root_cause`, `rule`, `regression_check`) distilled from real failures—containing **zero** lab code, secrets, or local file paths—forming AMOHC's **Self-Evolving Central Brain** so every user run makes future runs smarter.
* **Seeded starter cards (`AMO-23`):**
  1. **YAML scientific notation (`1e-6` vs `1.0e-6`):** YAML 1.1 parses `1e-6` as text instead of a float unless written with a decimal.
  2. **`NaN` / `Inf` silent-pass guard:** Never let regex number extractors skip `NaN` or `Inf`.
  3. **Fortran vs. Python indexing:** Catch 1-based vs. 0-based bounds and column-major array layout traps.
* **Continuous growth (`AMO-31`, `AMO-32` Ready):** Every new real-world `FAIL` → fix → `PASS` cycle can distill a Lesson Card via `.agents/skills/distill-lesson/SKILL.md`, validate zero leaks via `tools/check_lesson.py`, obtain engineer review, and open a PR into `knowledge_base/lessons/` (served live via `search_lessons` / `get_lesson`).

## What We Are Building
Instead of asking an AI to rewrite an entire legacy codebase in one go, we are building a structured environment where AI agents can:
1. Follow shared rules and reusable step-by-step skills.
2. Work on small pieces of legacy code without modifying original sources in place.
3. Run automated checks to verify math, outputs, and behavior against a baseline.
4. Iterate on failures before a human reviews and approves the result.

## Where to Start (Home Base)
Whenever you open this repository, start here and follow the current stage:

- **Current branch:** `main`
- **Current stage:** `v0.2.0` complete (Milestones 1–4 & MME Kanban ready) — running pure generic harness cleanup & readiness gate before real-world HPC pilot (`AMO-22` + `AMO-27`)

## How We Process Work (One Loop at a Time)
We do not build everything at once. Every cycle follows four simple steps:
1. **Pick one small legacy example** and see how it runs today.
2. **Record its baseline results** so we know what "correct" looks like.
3. **Add rules, skills, and checks**, then let the agent convert that single example and verify it.
4. **Review together**, commit what works, and repeat on the next example.

## Using Your Own Legacy Codebase
Because every legacy codebase and domain is different, do not append codebase-specific notes or rules into global instruction files:
- Keep global rules and reusable skills focused on general workflow safety and verification.
- Keep user- or codebase-specific settings (such as source paths, build/run commands, test inputs, and tolerances) isolated in per-target or local config files.

## Repository Layout
- `AGENTS.md` & `.agents/rules/` — Always-on global rules every AI agent must follow
- `.agents/workflows/` — End-to-end sequences (Step 1 → Step 7)
- `.agents/roles/` — Specialist role cards defining WHO owns what and their permissions
- `.agents/skills/` — Reusable step-by-step HOW-TO playbooks loaded on demand
- `.github/` — GitHub Actions Verification CI (`workflows/ci.yml`) and anti-cheat `CODEOWNERS` locks
- `connectors/` — Per-codebase adapter configs (`_template/`, `heat1d_c/`, `heat1d_f90/`)
- `docker/` — Reproducible Linux sandbox container image (`Dockerfile.sandbox`) with `gcc`, `gfortran`, and Python tools
- `docs/` & `CHANGELOG.md` — Source-of-truth documentation, architecture diagram, and version history (`v0.2.0`)
- `examples/` — Legacy (read-only), modern, session `progress.md`, and golden/planted-bug test targets (`heat1d_c/`, `heat1d_f90/`)
- `mcp_server/` & `api/` — Read-only MCP server (`stdio` + HTTP + Vercel serverless)
- `tools/` — Deterministic CLI scripts (`tools/registry.yaml`, `check_connector.py`, `verify.py`, `run_benchmarks.py`, `sandbox_run.py`, `map_deps.py`, `check_knowledge.py`, `mme_board.py`, `mme_server.py`, `eval_harness.py`, `check_lesson.py`)
- `tests/` — Automated `pytest` test suite for AMOHC tools, sandboxes, skills, and docs

## Local Dev Setup
1. **Python test tools (`pytest`):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   .\.venv\Scripts\python.exe -m pytest
   ```
   *(On macOS/Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.)*

2. **C compiler (`gcc` on Windows):**
   ```powershell
   # Option A (WinLibs via winget):
   winget install BrechtSanders.WinLibs.POSIX.UCRT
   # Option B (WSL Ubuntu): wsl sudo apt update && sudo apt install -y build-essential python-is-python3 python3-pytest python3-numpy python3-yaml
   gcc --version
   ```
   *(If using MSYS2 UCRT64, ensure `C:\msys64\ucrt64\bin` is on your `PATH`.)*

3. **Host-Independent Sandbox (`AMO-34` — Docker / Podman / WSL 2 Bridge):**
   ```powershell
   # Option A (Docker or Podman container — full :ro legacy mount & --network=none isolation):
   docker build -f docker/Dockerfile.sandbox -t amohc-sandbox:latest .
   python tools/verify.py --sandbox connectors/heat1d_c/connector.yaml

   # Option B (Windows WSL 2 bridge — bypasses Windows .exe Device Guard blocks using local WSL Ubuntu):
   python tools/verify.py --sandbox --sandbox-backend wsl connectors/heat1d_c/connector.yaml
   ```
   *(`--sandbox` auto-picks `docker` → `podman` → `wsl` on Windows. Note that `wsl` runs inside your local WSL Linux distro without container network/mount isolation, whereas `docker`/`podman` enforce `--network=none`, non-root `amohc`, and read-only `:ro` mounts for `project.legacy_path`.)*

## CI & Branch Protection on `main` (`AMO-8`)
* **Automated CI (`.github/workflows/ci.yml`):** Runs `pytest`, `tools/check_connector.py`, `tools/verify.py` (`PASS`), planted-bug verification (`FAIL` expected), and a Docker sandbox build/run smoke test on every PR targeting `main`.
* **Anti-cheat locks (`.github/CODEOWNERS`):** Requires peer review when any PR edits `tools/verify.py`, `tools/sandbox_run.py`, `docker/Dockerfile.sandbox`, `AGENTS.md`, `.agents/rules/`, `connectors/*/connector.yaml`, `examples/*/tests/golden_output.txt`, or `.github/`.
* **How to enable GitHub Branch Protection on `main`:**
  1. Open **Repository Settings → Branches → Add branch ruleset / rule** for `main`.
  2. Enable **Require a pull request before merging** and **Require review from Code Owners**.
  3. Enable **Require status checks to pass before merging** and select the **`verify`** job from `AMOHC Verification CI`.
* **Portfolio Docs Auto-Sync Secret (`AMO-28`):**
  * Add repository secret `AMOHC_SYNC_SECRET` under **Repository Settings → Secrets and variables → Actions** matching the `AMOHC_SYNC_SECRET` environment variable in Vercel for `nikhilchakravarthy.me`.
  * `.github/workflows/sync-portfolio-docs.yml` triggers on `main` merges touching `docs/**` or `CHANGELOG.md` (and via `workflow_dispatch`) to `POST https://nikhilchakravarthy.me/api/amohc/sync`. If `AMOHC_SYNC_SECRET` is unset, it skips cleanly without failing while the 5-minute ISR auto-sync remains active.
