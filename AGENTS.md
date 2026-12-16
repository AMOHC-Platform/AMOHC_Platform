# Agent Rules for AMOHC Platform

Follow these rules on every task in this repository:

1. **Read the connector first:** Before inspecting or modifying code, locate and read the active `connector.yaml` file for the target project.
2. **Never edit legacy sources:** Treat `project.legacy_path` as strictly read-only. Never modify, overwrite, or delete files inside it.
3. **Scope output to the target:** Write converted code only to `project.modern_output_path` (and test artifacts only to the target's test location).
4. **Keep global files clean:** Do not add project-specific paths, build quirks, tolerances, or run notes into `AGENTS.md` or shared skills. Put those in the project's `connector.yaml` or notes.
5. **Work in small steps and verify:** Port small, well-scoped pieces at a time, run the execution/verification commands from `connector.yaml`, and report clear pass/fail results and any remaining issues.
6. **Stop when unsure:** If paths, commands, or expected outputs are missing or ambiguous in `connector.yaml`, ask or report clearly rather than guessing silently.