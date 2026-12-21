# Workflow, Roles & Skills

AMOHC structures agentic work inside `.agents/` so AI coding tools (**Google Antigravity**, **Claude Code**) follow a repeatable, human-approved engineering process instead of improvising.

---

## 1. The Four Layers Inside `.agents/`

To keep responsibilities clear, AMOHC separates rules, sequences, identities, and techniques into four distinct folders:

| Layer | Folder | Question Answered | Loaded When |
| :--- | :--- | :--- | :--- |
| **Rules** | `AGENTS.md` & `.agents/rules/` | *What laws must never be broken?* | Always on |
| **Workflows** | `.agents/workflows/` | *In what order do stages run, and where are the gates?* | At workflow start / handoff |
| **Roles** | `.agents/roles/` | *WHO owns this step, and what are they forbidden to touch?* | When a specialist role runs |
| **Skills** | `.agents/skills/*/SKILL.md` | *HOW do you execute one specific engineering technique?* | On demand for a task |

Deterministic Python scripts in `tools/` act as the **hands**—executing real builds, dependency scans, sandboxes, and numerical comparisons so AI agents never guess facts.

---

## 2. The 7-Step Modernization Workflow

Defined in `.agents/workflows/modernize-codebase.md`:

| Step | Stage | Specialist Role | Skill Playbook | Deterministic Tool(s) | Gate to Advance |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | Connect repo, confirm license, save golden baseline | Engineer / `Manager` | **`setup-adapter`** | `tools/setup_adapter.py` & `tools/check_connector.py` | `license_confirmed: true` & `ai_sharing_allowed: true` |
| **2** | Map files, routines & dependency graph | **`Mapper`** | **`map-codebase`** | `tools/map_deps.py` | Legacy tree untouched |
| **3** | Extract purpose, inputs/outputs, math, risks & line ranges | **`Extractor`** | **`extract-knowledge`** | `tools/check_knowledge.py` | Open questions answered by engineer |
| **4** | Plan bottom-up order & **Human Approval Gate** | `Manager` + **Engineer** | **`plan-port`** | `tools/mme_board.py` & `tools/mme_server.py` | **`Human Approved: yes`** (`approved_by_human: true`) |
| **5** | Convert **one** approved routine at a time | **`Porter`** | **`port-routine`** | `tools/check_connector.py` | Edits scoped strictly to `modern_output_path` |
| **6** | Verify numbers (`atol`/`rtol`), check `NaN`/crashes, benchmark speed | **`Verifier`** | **`verify-and-benchmark`** | `tools/verify.py`, `tools/sandbox_run.py` | Must print `PASS` (on `FAIL`, fix modern code & repeat) |
| **7** | Optimize **only** after correctness passes, then re-verify | **`Optimizer`** | **`verify-and-benchmark`** | `tools/verify.py` | Must still `PASS` with recorded speedup |

---

## 3. Specialist Roles (`.agents/roles/`)

1. **`Mapper` (`.agents/roles/mapper.md` — Ready):** Scans legacy source files read-only, identifies modules/routines with exact line numbers, and maps call/module dependencies.
2. **`Extractor` (`.agents/roles/extractor.md` — Ready):** Documents scientific equations, units, array indexing (e.g., 1-based Fortran vs. 0-based Python), and numerical risks with line citations; logs *Open Questions* and stops when unsure.
3. **`Porter` (`.agents/roles/porter.md` — Ready):** Converts one human-approved routine at a time into `project.modern_output_path` without premature optimization.
4. **`Verifier` (`.agents/roles/verifier.md` — Ready):** Runs `tools/verify.py` (locally or in `--sandbox`), enforces strict `FAIL` rules, checks planted-bug fixtures, and logs runtime speedups.
5. **`Optimizer` (`.agents/roles/optimizer.md` — Ready):** Applies vectorization or parallel speedups *only* after `Verifier` confirms `PASS`, reverting any optimization that breaks tolerances.
6. **`Structurer` (`.agents/roles/structurer.md` — Ready):** Optionally reorganizes `project.modern_output_path` to mirror `project.legacy_path` 1-to-1 after `Verifier` confirms `PASS`, strictly forbidden from changing logic/math and verified before/after via `tools/check_structure_equivalence.py` + `tools/verify.py`.
7. **`Manager` (`.agents/roles/manager.md` — Ready):** Reads the workflow and local MME Kanban board (`board.json`), pauses for engineer review via interactive Q&A or `mme_server.py` (`wait-approved`), and dispatches only approved tickets to specialist subagents.

---

## 4. Session Handoff & Local MME Kanban Vision

- **Today (`progress.md`):** Every target maintains an MME-compatible table (`Task ID`, `Routine / Scope`, `Source File & Lines`, `Agent Role`, `Status`, `Human Approved`, `Verify & Speed Result`) copied from `connectors/_template/progress_template.md`. Any new chat session can resume cleanly without losing line coverage.
- **Milestone 3.5 (`MME` — Migration Management Environment, `AMO-24`–`AMO-27`):** Spins up a lightweight local web interface (`localhost`) backed by `board.json` and `knowledge.json`, letting engineers inspect extracted legacy context, answer open questions, request missing tools (with auto-PR creation for reusable tools), and click **Approve** before agents convert code.
