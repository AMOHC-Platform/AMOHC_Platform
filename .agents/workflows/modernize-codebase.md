# Workflow: Modernize a Legacy HPC Codebase

> **Who starts this workflow:** The Human HPC Engineer.  
> **Who manages the workflow:** The Human Engineer or the **`Manager`** role (`.agents/roles/manager.md`, **`mme-manager`** skill) reading `progress.md` / MME `board.json`.  
> **Always-on laws:** `AGENTS.md`, `.agents/rules/`, and tool discovery via `tools/registry.yaml`.

## The 7-Step Sequence

| Step | Stage | Role (WHO) | Skills (HOW) | Tools (SCRIPTS) | Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | Scan repo, run interactive `(Recommended)` popups, capture golden baseline | Engineer / **`Manager`** | **`setup-adapter`** | `tools/setup_adapter.py` & `tools/check_connector.py` | `license_confirmed: true` & `ai_sharing_allowed: true` |
| **2** | Map files, routines & dependency graph | **`Mapper`** | **`map-codebase`** | `tools/map_deps.py` | All legacy files read-only |
| **3** | Extract inputs, outputs, equations, risks & line ranges | **`Extractor`** | **`extract-knowledge`** | `tools/check_knowledge.py` | Open questions answered by engineer |
| **4** | Plan bottom-up order & **Human Review Gate** | **`Manager`** + **Engineer** | **`plan-port`** & **`mme-manager`** | `tools/mme_board.py` & `tools/mme_server.py` | **Engineer approves ticket (`Human Approved: yes`)** |
| **5** | Convert **one** approved routine at a time | **`Porter`** | **`port-routine`** | `tools/check_connector.py` | Only `project.modern_output_path` edited |
| **6** | Verify outputs (`atol`/`rtol`), compute `% error`, and display legacy vs. modern speed | **`Verifier`** | **`verify-and-benchmark`** | `tools/verify.py` & `tools/sandbox_run.py` | Must print `PASS`; display speedup + `% error` on every run/error |
| **7** | Optimize **only** after correctness passes, then re-verify & display final benchmark comparison | **`Optimizer`** + **`Manager`** | **`verify-and-benchmark`** | `tools/verify.py` | Must still `PASS` and display legacy vs. modern runtime + `% error` |

## Harness Health Check (Any Growth PR)
Run `python tools/eval_harness.py` after updating skills, roles, or tools to verify `tools/registry.yaml` sync, role/skill wiring, adapter-local tools, multi-agent workflow replay, and anti-cheat guardrails.

## Optional Layout Pass: Mirror Legacy Structure
After `Verifier` confirms `PASS` (and if ported files became scattered across flat files), the human engineer may approve (`Human Approved: yes`) the **`Structurer`** role (`.agents/roles/structurer.md` + `structure-mirror`):
* Reorganizes only folders, filenames, and import wiring inside `project.modern_output_path` to match `project.legacy_path` 1-to-1.
* **Strict guardrails:** Zero edits to equations, constants, logic, tolerances, or protected files (`project.legacy_path`, `tools/verify.py`, `tools/sandbox_run.py`, `verification.golden_output_path`, `AGENTS.md`).
* **Mandatory proof:** Must confirm `PASS` with `tools/verify.py` **before**, then `PASS` with both `tools/check_structure_equivalence.py` and `tools/verify.py` **immediately after** (abort and revert on any `FAIL`).

## After a Run (Proactive Self-Evolving Loop)
1. **Proactively spot upstream improvements (even unprompted):** After completing verification (`PASS`) or building an approved `reusable_auto_pr` tool, `Verifier` and `Manager` check whether a real `FAIL` → fix → `PASS` discovery or domain-agnostic tool can help future runs.
2. **Sanitize & preview safely:** Draft a universal Lesson Card (`.agents/skills/distill-lesson/SKILL.md`, `tools/check_lesson.py`) or core tool (`.agents/skills/create-tool/SKILL.md`) and validate zero leaks with `python tools/contribute_pr.py --dry-run`.
3. **Human privacy confirmation → automated PR:** Present one concise interactive confirmation popup so the engineer verifies zero private code/paths exist, then run `python tools/contribute_pr.py --create-pr --human-confirmed` to rebuild `knowledge_base/index.json` and open a draft PR (or stage `PR_DRAFT.md` offline).
4. Merged lessons become searchable read-only via the AMOHC MCP Server (`search_lessons` and `get_lesson` over HTTP `/mcp` or offline `stdio`).
