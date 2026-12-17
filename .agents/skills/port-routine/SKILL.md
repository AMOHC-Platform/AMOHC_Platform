---
name: port-routine
description: Specialist playbook (porter role) for converting one approved legacy HPC routine at a time into the target language without altering the science or legacy sources.
---

# Port Routine (`porter` Role)

Follow these steps strictly whenever converting a routine in an AMOHC-connected codebase. Follow `AGENTS.md` at all times.

## 1. Read the Connector First
1. Locate and read the target project's `connector.yaml`.
2. Run pre-flight validation before touching any code:
   ```bash
   python tools/check_connector.py <path/to/connector.yaml>
   ```
3. Confirm `project.license_confirmed` and `project.ai_sharing_allowed` are both `true`. If not, **stop** and ask the engineer.

## 2. Enforce the Human-Approval Gate (MME-Ready)
Never port a routine unless a human engineer has reviewed its scope and approved it:
* **If a local MME `board.json` exists:**
  Run `python tools/mme_board.py check-approved <ticket_id>` and **stop** if it fails.
* **Otherwise (pre-MME projects using `progress.md`):**
  Read the project's `progress.md` and verify the target `Task ID` row has `Human Approved: yes` (and status `approved`). If it is still `no` or `needs_review`, present your understanding of the routine to the engineer and wait for approval before writing modern code.

## 3. Understand Before Coding (Read-Only Legacy)
1. **Never edit, overwrite, or delete anything inside `project.legacy_path`.**
2. Read the routine and record in `progress.md` (or `knowledge/`):
   * Exact source file and line range (e.g., `L12-L48`)
   * Inputs, outputs, array shapes/indexing (e.g., 1-based Fortran vs. 0-based Python), and units
   * Equations, boundary conditions, and numerical risks
3. **Stop when unsure:** If any equation, assumption, or edge case is unclear, add it to *Open Questions* in `progress.md` and ask the engineer instead of guessing.

## 4. Convert One Routine at a Time
1. Write converted code **only** inside `project.modern_output_path`.
2. Port **one** routine cleanly—preserve the math and behavior first; do **not** optimize prematurely before verification passes.
3. Keep global files (`AGENTS.md`, `.agents/skills/`, `connectors/_template/`) free of project-specific notes or tolerances.

## 5. Update Tracker & Hand Off to Verification
1. Update the routine's row in `progress.md` to `Status: ported` (and update `board.json` if present).
2. Hand off to the **`verify-and-benchmark`** skill (`verifier` role) to test correctness and measure runtime speed.
