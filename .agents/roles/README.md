# AMOHC `.agents/` Architecture

AI coding editors automatically discover instructions here (Google Antigravity reads `AGENTS.md` and `.agents/` directly; Claude Code reads `CLAUDE.md`, which points to `AGENTS.md` and `.agents/`). We keep each concern in its own folder so nothing overlaps:

* **`.agents/rules/`** — **Always-on laws** (alongside `AGENTS.md`) that every agent obeys on every task.
* **`.agents/workflows/`** — **End-to-end sequences** (Step 1 → Step 7) showing which role runs when and where human approval gates sit.
* **`.agents/roles/`** — **Role cards (WHO + permissions):** what each specialist agent owns, what it is forbidden to modify, and which skills/tools it uses.
* **`.agents/skills/`** — **Pure reusable playbooks (HOW):** step-by-step techniques loaded on demand by whichever role needs them.
* **`tools/`** — **Deterministic scripts (HANDS):** Python/CLI tools that check configs, map dependencies, verify numbers (`PASS`/`FAIL`), and run the local MME board.

## Roles Inventory
* **`mapper.md`** — `Ready` (`AMO-14`, read-only file, routine, and dependency mapping)
* **`extractor.md`** — `Ready` (`AMO-14`, read-only science, I/O, risk, and line-range extraction)
* **`porter.md`** — `Ready` (`AMO-33`, converts one human-approved routine at a time)
* **`verifier.md`** — `Ready` (`AMO-33`, verifies outputs, enforces strict `FAIL` rules, benchmarks speed)
* **`optimizer.md`** — `Ready` (`AMO-14`, optimizes only after `Verifier` confirms `PASS`)
* **`structurer.md`** — `Ready` (`AMO-35`, mirrors `project.legacy_path` layout inside `project.modern_output_path` with zero behavior/math changes)
* **`manager.md`** — `Planned (AMO-25)` (reads `.agents/workflows/modernize-codebase.md` + `board.json` and dispatches approved tickets)
