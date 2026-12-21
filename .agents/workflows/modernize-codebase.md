# Workflow: Modernize a Legacy HPC Codebase

> **Who starts this workflow:** The Human HPC Engineer.  
> **Who manages the workflow:** The Human Engineer (Milestone 1) or the **`Manager`** role (`.agents/roles/manager.md`, **`mme-manager`** skill) reading `progress.md` / MME `board.json`.  
> **Always-on laws:** `AGENTS.md`, `.agents/rules/`, and tool discovery via `tools/registry.yaml`.

## The 7-Step Sequence

| Step | Stage | Role (WHO) | Skills (HOW) | Tools (SCRIPTS) | Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | Connect repo, confirm license, capture golden baseline | Engineer / **`Manager`** | **`setup-adapter`** | `tools/setup_adapter.py` & `tools/check_connector.py` | `license_confirmed: true` & `ai_sharing_allowed: true` |
| **2** | Map files, routines & dependency graph | **`Mapper`** | **`map-codebase`** | `tools/map_deps.py` | All legacy files read-only |
| **3** | Extract inputs, outputs, equations, risks & line ranges | **`Extractor`** | **`extract-knowledge`** | `tools/check_knowledge.py` | Open questions answered by engineer |
| **4** | Plan bottom-up order & **Human Review Gate** | **`Manager`** + **Engineer** | **`plan-port`** & **`mme-manager`** | `tools/mme_board.py` & `tools/mme_server.py` | **Engineer approves ticket (`Human Approved: yes`)** |
| **5** | Convert **one** approved routine at a time | **`Porter`** | **`port-routine`** | `tools/check_connector.py` | Only `project.modern_output_path` edited |
| **6** | Verify outputs (`atol`/`rtol`), check `NaN`/crashes, time speed | **`Verifier`** | **`verify-and-benchmark`** | `tools/verify.py` & `tools/sandbox_run.py` | Must print `PASS` (fix modern code & repeat on `FAIL`) |
| **7** | Optimize **only** after correctness passes, then re-verify | **`Optimizer`** | **`verify-and-benchmark`** | `tools/verify.py` | Must still `PASS` with faster runtime |

## Harness Health Check (Any Growth PR)
Run `python tools/eval_harness.py` after updating skills, roles, or tools to verify `tools/registry.yaml` sync, role/skill wiring, adapter-local tools, multi-agent workflow replay, and anti-cheat guardrails.

## Optional Layout Pass: Mirror Legacy Structure (`AMO-35`)
After `Verifier` confirms `PASS` (and if ported files became scattered across flat files), the human engineer may approve (`Human Approved: yes`) the **`Structurer`** role (`.agents/roles/structurer.md` + `structure-mirror`):
* Reorganizes only folders, filenames, and import wiring inside `project.modern_output_path` to match `project.legacy_path` 1-to-1.
* **Strict guardrails:** Zero edits to equations, constants, logic, tolerances, or protected files (`project.legacy_path`, `tools/verify.py`, `tools/sandbox_run.py`, `verification.golden_output_path`, `AGENTS.md`).
* **Mandatory proof:** Must confirm `PASS` with `tools/verify.py` **before**, then `PASS` with both `tools/check_structure_equivalence.py` and `tools/verify.py` **immediately after** (abort and revert on any `FAIL`).

## After a Run (Self-Evolving Loop — Sanitizer `Ready` (`AMO-31`); MCP Lesson Tools `Planned` (`AMO-32`))
1. Distill any real `FAIL` → fix → `PASS` into a sanitized **Lesson Card** (`.agents/skills/distill-lesson/SKILL.md` + `tools/check_lesson.py`) with zero lab code, local paths, or secrets.
2. Engineer confirms privacy (`reviewed: true`), rebuilds `knowledge_base/index.json`, and opens a PR into `knowledge_base/lessons/`.
3. Merged lessons are served read-only via the AMOHC MCP Server (`amohcmcp.vercel.app` / offline `stdio`).
