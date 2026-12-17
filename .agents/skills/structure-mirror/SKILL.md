---
name: structure-mirror
description: Reusable step-by-step technique for reorganizing modern code inside project.modern_output_path to mirror project.legacy_path's folder and file layout 1-to-1 with strict zero-behavior-change guardrails and before/after verification.
---

# Skill: Structure Mirror

> **Used by:** `Structurer` role (`.agents/roles/structurer.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Validate Connector & Human Approval Gate
1. Locate and read the active project's `connector.yaml`, then run:
   ```bash
   python tools/check_connector.py <path/to/connector.yaml>
   ```
2. Check the human approval gate before organizing any files:
   * **If a local MME `board.json` exists:** run `python tools/mme_board.py check-approved <ticket_id>` and **stop** if it fails.
   * **Otherwise (projects using `progress.md`):** confirm `Human Approved: yes` is recorded for the restructure scope before moving or consolidating files inside `project.modern_output_path`.

## 2. Mandatory Pre-Restructure Baseline (`PASS` + Snapshot)
1. Run verification **before** making any layout change:
   ```bash
   python tools/verify.py <path/to/connector.yaml>
   # Or inside sandbox:
   python tools/verify.py --sandbox <path/to/connector.yaml>
   ```
   **Stop immediately** if it does not print **`PASS`**. Never restructure failing code.
2. Save a clean pre-restructure snapshot of `project.modern_output_path` (for example in a temporary directory or clean worktree path) so automated equivalence checks can compare before vs. after.

## 3. Map `project.legacy_path` Layout (Strictly Read-Only)
1. Inspect the folder tree and file names inside `project.legacy_path` without modifying, overwriting, or deleting any legacy file.
2. Map each legacy subfolder and source module 1-to-1 to a matching relative path inside `project.modern_output_path` (for example, `legacy/<subdir>/<module>.<ext>` -> `modern/<subdir>/<module>.<target_ext>`) so engineers can compare old and new files side by side.
3. **Keep global files clean:** Never add project-specific paths or rules into `AGENTS.md`, `.agents/`, `tools/verify.py`, `tools/sandbox_run.py`, or `verification.golden_output_path`.

## 4. Reorganize Layout Without Changing Logic or Math
Execute **structure-only edits** inside `project.modern_output_path`:
* Move, split, or consolidate files only to match the mapped `project.legacy_path` layout.
* Update only relative module imports and entrypoint references as required by the new paths.
* **Strictly forbidden:**
  * Do **not** alter equations, constants, loop logic, array indexing, data types, function signatures, or return semantics.
  * Do **not** apply performance optimizations or rewrite algorithms.
  * Do **not** modify `verification.atol`, `verification.rtol`, `execution.timeout_seconds`, `tools/verify.py`, `tools/sandbox_run.py`, or `verification.golden_output_path`.

## 5. Mandatory Post-Restructure Equivalence & Verification (`PASS`)
1. When targeting Python modules, run the deterministic AST equivalence guard against your snapshot:
   ```bash
   python tools/check_structure_equivalence.py --before <snapshot_dir> --after <project.modern_output_path>
   ```
   Confirm it prints **`PASS`** (confirming function signatures, bodies, and constants were preserved).
2. Immediately re-run AMOHC numerical verification:
   ```bash
   python tools/verify.py <path/to/connector.yaml>
   # Or inside sandbox:
   python tools/verify.py --sandbox <path/to/connector.yaml>
   ```
   Confirm **`PASS`** (`NaN`, `Inf`, crash, non-zero exit, timeout, or skipped check = **`FAIL`**).
3. **Abort & revert on `FAIL`:** If either check fails, immediately revert the file reorganization and fix only layout/import wiring — never adjust equations or verification tolerances to force a `PASS`.
4. Hand off to **`Verifier`** (`.agents/roles/verifier.md`) to log final verification confirmation in `progress.md`.
