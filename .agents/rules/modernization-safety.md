# Runtime Modernization Safety Rules

Always-on laws enforced across every connected target codebase (in addition to `AGENTS.md`):

1. **Read-Only Legacy Invariant:** Treat `project.legacy_path` as strictly read-only. Never create, modify, rename, or delete any file inside it.
2. **Workspace-Scoped Edits:** Write ported code only inside `project.modern_output_path` and workflow tracking/state only inside per-project work folders (`work/<project>/`, `connectors/<project>/`) or test locations.
3. **Human-in-the-Loop Gates:** Never self-answer `open_questions`, never set `human_confirmed: true` or `approved_by_human: true`, and never run `tools/mme_board.py approve` without genuine engineer confirmation via interactive multiple-choice prompts or the local MME Kanban UI (`tools/mme_server.py`).
4. **Verification & Anti-Cheat Lock:** Never alter `tools/verify.py`, `tools/sandbox_run.py`, `verification.golden_output_path`, `atol`, or `rtol` to force a `PASS`. Any crash, non-zero exit code, `NaN`, `Inf`, missing output, timeout, or skipped check is an immediate `FAIL`.
5. **Cross-OS Execution & Sandboxing:** Prefer `--sandbox` (`docker`, `podman`, or `wsl`) on Windows or whenever Docker/Podman isolation is available (`tools/sandbox_run.py` auto-builds `amohc-sandbox:latest` on first container run if needed). On Linux/macOS machines or HPC clusters without Docker/Podman, run `tools/verify.py` directly using native host compilers while keeping `project.legacy_path` strictly read-only.
6. **Harness Cleanliness:** Never write codebase-specific build quirks, tolerances, paths, or developer workflow notes into `AGENTS.md`, `CLAUDE.md`, or `.agents/`.
7. **Proactive Zero-Leak Contribution PRs:** Proactively prepare sanitized Lesson Card or reusable tool PR previews (`tools/contribute_pr.py --dry-run`) after relevant breakthroughs even if unprompted, and execute `--create-pr --human-confirmed` only after explicit human privacy confirmation.
