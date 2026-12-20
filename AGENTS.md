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

## Git, AMO Tickets & PR Learning Rules (Dev Workflow)

11. **Check prerequisites first:** Before starting any `AMO-<number>` ticket, query Linear (`get_issue`) and verify all `blockedBy` / `Dependencies` tickets are **`Done`** and merged into `main`. Never start a blocked ticket out of order—tell the user which prerequisite is incomplete and suggest the next unblocked ticket.
12. **Change branches for every ticket:** Read and follow [.agents/rules/git-amo-conventions.md](.agents/rules/git-amo-conventions.md). Always switch to a new branch named `<type>/AMO-<number>-<summary>` (e.g., `chore/AMO-11-rate-limit`) before editing files—one ticket, one branch, one PR. If a ticket branch already exists, rebase it onto `main` instead of deleting it.
13. **Use small `<type>(AMO-<number>)` commits:** Keep the commit title short (`chore(AMO-11): ...`, `fix(AMO-11): ...`) and add a clear body (*Why*, *What*, *Verified*). Never use destructive Git flags (`--force`, `--no-verify`, `reset --hard`) without explicit permission.
14. **After every push, draft the PR for learning:** Right after pushing a branch, give the user a simple-English Pull Request title and description (What Changed, What We Learned, How It Was Tested, Reviewer Checklist) and ask them to paste it into the PR so both teammates can review, learn, and evolve together.