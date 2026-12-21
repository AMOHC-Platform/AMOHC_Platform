# Claude Code Instructions for AMOHC Platform

Read and follow these shared repository instructions before taking any action:

- @AGENTS.md
- @.agents/rules/modernization-safety.md

## Workflow, Roles & Skills

AMOHC stores its canonical workflow, specialist roles, and reusable skills inside `.agents/` (used identically by Google Antigravity and Claude Code):

- **Workflow:** `.agents/workflows/modernize-codebase.md` (Step 1 → Step 7 + optional `Structurer` layout pass)
- **Specialist Roles:** `.agents/roles/` (`README.md`, `manager.md`, `mapper.md`, `extractor.md`, `porter.md`, `structurer.md`, `verifier.md`, `optimizer.md`)
- **Reusable Skills:** Load the matching `.agents/skills/<skill-name>/SKILL.md` playbook on demand (`setup-adapter`, `map-codebase`, `extract-knowledge`, `plan-port`, `mme-manager`, `port-routine`, `structure-mirror`, `verify-and-benchmark`, `create-tool`, `distill-lesson`)
- **Tool Discovery & Harness Eval:** Check `tools/registry.yaml` before writing new helpers, follow `tools/_template.py` for plug-in scripts, and verify end-to-end harness health via `python tools/eval_harness.py`.

## Cross-Tool Execution Notes

- Always check `connectors/<project>/connector.yaml` first via `python tools/check_connector.py <path>`.
- Treat `project.legacy_path` as strictly read-only.
- Prefer `--sandbox` (`python tools/verify.py --sandbox <connector.yaml>`) on Windows or whenever native host compilers/policies block legacy binaries.
- Never alter `tools/verify.py`, `verification.golden_output_path`, `atol`, or `rtol` to force a `PASS`.

## Human-in-the-Loop Interaction Standard

- Never self-answer `open_questions`, never set `human_confirmed: true` unprompted, and never call `tools/mme_board.py approve` without genuine engineer confirmation.
- Never overload engineers with prose walls of questions in chat. Present open questions cleanly via **interactive multiple-choice prompts with `(Recommended)` choices first**, or launch `python tools/mme_server.py <work_dir>` (`http://127.0.0.1:<port>`) and wait until the engineer answers and clicks **Approve** in the Kanban UI.
