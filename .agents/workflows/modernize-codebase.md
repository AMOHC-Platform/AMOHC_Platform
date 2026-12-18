# Workflow: Modernize a Legacy HPC Codebase

> **Who starts this workflow:** The Human HPC Engineer.  
> **Who manages the workflow:** The Human Engineer (Milestone 1) or the **`Manager`** role (`.agents/roles/manager.md`, planned in `AMO-25`) reading `progress.md` / MME `board.json`.  
> **Always-on laws:** `AGENTS.md` and `.agents/rules/`.

## The 7-Step Sequence

| Step | Stage | Role (WHO) | Skills (HOW) | Tools (SCRIPTS) | Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | Connect repo, confirm license, capture golden baseline | Engineer / `Manager` | **`setup-adapter`** | `tools/setup_adapter.py` & `tools/check_connector.py` | `license_confirmed: true` & `ai_sharing_allowed: true` |
| **2** | Map files, routines & dependency graph | **`Mapper`** | **`map-codebase`** | `tools/map_deps.py` *(planned)* | All legacy files read-only |
| **3** | Extract inputs, outputs, equations, risks & line ranges | **`Extractor`** | **`extract-knowledge`** | `tools/check_knowledge.py` *(planned)* | Open questions answered by engineer |
| **4** | Plan bottom-up order & **Human Review Gate** | `Manager` *(planned)* + **Engineer** | **`plan-port`** | `tools/mme_board.py` & `mme_server.py` *(UI planned)* | **Engineer approves ticket (`Human Approved: yes`)** |
| **5** | Convert **one** approved routine at a time | **`Porter`** | **`port-routine`** | `tools/check_connector.py` | Only `project.modern_output_path` edited |
| **6** | Verify outputs (`atol`/`rtol`), check `NaN`/crashes, time speed | **`Verifier`** | **`verify-and-benchmark`** | `tools/verify.py` & `tools/sandbox_run.py` | Must print `PASS` (fix modern code & repeat on `FAIL`) |
| **7** | Optimize **only** after correctness passes, then re-verify | **`Optimizer`** | **`verify-and-benchmark`** | `tools/verify.py` | Must still `PASS` with faster runtime |

## Optional Layout Pass: Mirror Legacy Structure (`AMO-35`)
After `Verifier` confirms `PASS` (and if ported files became scattered across flat files), the human engineer may approve (`Human Approved: yes`) the **`Structurer`** role (`.agents/roles/structurer.md` + `structure-mirror`):
* Reorganizes only folders, filenames, and import wiring inside `project.modern_output_path` to match `project.legacy_path` 1-to-1.
* **Strict guardrails:** Zero edits to equations, constants, logic, tolerances, or protected files (`project.legacy_path`, `tools/verify.py`, `tools/sandbox_run.py`, `verification.golden_output_path`, `AGENTS.md`).
* **Mandatory proof:** Must confirm `PASS` with `tools/verify.py` **before**, then `PASS` with both `tools/check_structure_equivalence.py` and `tools/verify.py` **immediately after** (abort and revert on any `FAIL`).

## After a Run (Self-Evolving Loop — Planned in `AMO-31` & `AMO-32`)
1. Distill any real failure → fix → `PASS` into a sanitized **Lesson Card** (zero lab code or paths).
2. Engineer reviews privacy and opens a PR into `knowledge_base/lessons/`.
3. Merged lessons are served read-only via the AMOHC MCP Server (`mcp.nikhilchakravarthy.me` / offline `stdio`).
