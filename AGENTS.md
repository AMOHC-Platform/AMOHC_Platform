# Agent Rules for AMOHC Platform

Follow these rules on every task in this repository:

1. **Read the connector first:** Before inspecting or modifying code, locate and read the active `connector.yaml` file for the target project.
2. **Never edit legacy sources:** Treat `project.legacy_path` as strictly read-only. Never modify, overwrite, or delete files inside it.
3. **Scope output to the target:** Write converted code only to `project.modern_output_path` (and test artifacts only to the target's test location).
4. **Keep global files clean:** Do not add project-specific paths, build quirks, tolerances, or run notes into `AGENTS.md` or shared skills. Put those in the project's `connector.yaml` or notes.
5. **Work in small steps and verify:** Port small, well-scoped pieces at a time, run the execution/verification commands from `connector.yaml`, and report clear pass/fail results and any remaining issues.
6. **Stop when unsure:** If paths, commands, or expected outputs are missing or ambiguous in `connector.yaml`, ask or report clearly rather than guessing silently.
7. **Never cheat verification:** Never edit `tools/verify.py`, saved golden outputs, or tolerances (`atol`/`rtol`) to force a `PASS`. Only a human engineer approves tolerances.
8. **Strict FAIL conditions:** Treat any crash, non-zero exit code, `NaN`, `Inf`, missing output, timeout, or skipped check as `FAIL`.
9. **Confirm license and AI permission first:** Before inspecting or connecting an external codebase, confirm its software license and verify you are allowed to share its code with the AI tool.
10. **Discover and extend tools via the standard harness:** Check `tools/registry.yaml` before creating new scripts, build new reusable/adapter tools on the `tools/_template.py` contract (`--connector`, `--json`, exit codes `0`/`1`/`2`), and run `python tools/eval_harness.py` whenever modifying harness roles, skills, or tools.

## Human-in-the-Loop & Sandbox Execution Rules

11. **Respect human approval gates:** Never self-answer `open_questions`, never set `human_confirmed: true` or `approved_by_human: true`, and never run `tools/mme_board.py approve` without genuine engineer confirmation. Present clarifying questions cleanly via interactive multiple-choice prompts (`(Recommended)` first) or the local MME Kanban UI (`tools/mme_server.py`).
12. **Prefer sandboxed builds and runs:** Use `--sandbox` (`tools/verify.py --sandbox` / `tools/sandbox_run.py` via Docker, Podman, or WSL) on Windows or whenever native host compilers/policies differ from the target HPC runtime.
13. **Proactive sanitized contribution PRs:** Even when unprompted, if a verified `FAIL` → fix → `PASS` discovery yields a universal lesson (`distill-lesson`) or a reusable core tool (`create-tool` / `reusable_auto_pr`), pre-check zero leaks with `tools/contribute_pr.py --dry-run`, request concise human privacy confirmation, and automate the GitHub PR via `tools/contribute_pr.py --create-pr --human-confirmed`—never submitting unreviewed or lab-specific code.