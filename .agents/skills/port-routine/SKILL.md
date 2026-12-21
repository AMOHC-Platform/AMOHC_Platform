---
name: port-routine
description: Reusable step-by-step technique for converting one human-approved legacy HPC routine into the target language without altering the science or legacy sources.
---

# Skill: Port Routine

> **Used by:** `Porter` role (`.agents/roles/porter.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Validate the Connector First
1. Locate and read the target project's `connector.yaml`.
2. Run pre-flight validation before touching any code:
   ```bash
   python tools/check_connector.py <path/to/connector.yaml>
   ```
3. Confirm `project.license_confirmed` and `project.ai_sharing_allowed` are both `true`. If not, **stop** and ask the engineer.

## 2. Check the Human-Approval Gate (MME-Ready)
Never port a routine unless a human engineer has reviewed its scope and approved it:
* **If a local MME `board.json` exists:**
  Run `python tools/mme_board.py check-approved <ticket_id>` and **stop** if it fails.
* **Otherwise (projects using `progress.md`):**
  Read the project's `progress.md` and verify the target `Task ID` row has `Human Approved: yes` (and status `approved`). If it is still `no` or `needs_review`, present your understanding of the routine to the engineer and wait for approval before writing modern code.

## 3. Understand & Check Central Brain Before Coding (Read-Only Legacy)
1. **Consult AMOHC's Central Brain first:** Query `search_lessons` (via the connected AMOHC MCP server) or read `knowledge_base/index.json` locally for `project.legacy_language` and `project.target_language` to catch known numerical or indexing pitfalls before writing code.
2. **Never edit, overwrite, or delete anything inside `project.legacy_path`.**
2. Read the routine and record in `progress.md` (or `knowledge/`):
   * Exact source file and line range (e.g., `L12-L48`)
   * Inputs, outputs, array shapes/indexing (e.g., 1-based Fortran vs. 0-based Python), and units
   * Equations, boundary conditions, and numerical risks
3. **Stop when unsure:** If any equation, assumption, or edge case is unclear, add it to *Open Questions* in `progress.md` and ask the engineer instead of guessing.

## 4. Convert One Routine at a Time
1. Write converted code **only** inside `project.modern_output_path`, mirroring `project.legacy_path`'s folder and module layout (e.g., `legacy/solver.c` → `modern/solver.py`) rather than dumping each routine into separate top-level files.
2. Port **one** routine cleanly—preserve the math and behavior first; do **not** optimize prematurely before verification passes.
3. Keep global files (`AGENTS.md`, `.agents/`, `connectors/_template/`) free of project-specific notes or tolerances.

## 5. Update Tracker & Hand Off
1. Update the routine's row in `progress.md` to `Status: ported` (and update `board.json` if present).
2. Hand off to the **`Verifier`** role using `.agents/skills/verify-and-benchmark/SKILL.md`.
