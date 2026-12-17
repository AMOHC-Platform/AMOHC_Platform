---
name: plan-port
description: Reusable step-by-step technique for ordering mapped routines bottom-up from leaf routines to entrypoints and queuing tasks in needs_review for human approval before porting.
---

# Skill: Plan Port

> **Used by:** `Manager` role / Human Engineer (Step 4 of `.agents/workflows/modernize-codebase.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Confirm Knowledge Is Complete
1. Read `connector.yaml`, `dep_graph.json`, and `knowledge/` (or `progress.md`).
2. Confirm no targeted routine has unanswered *Open Questions* or missing source line citations.
3. Confirm `project.legacy_path` has not been modified.

## 2. Order Conversion Bottom-Up
1. Identify **leaf routines** (routines with zero calls to other unported project routines) and schedule them first (`T-01`, `T-02`, ...).
2. Order caller routines and main driver entrypoints *after* all routines they depend on, so each piece can be verified step-by-step.
3. Keep each task small and scoped to one routine (or one tightly coupled helper pair) with exact source line ranges (`<file>:<L1-L2>`).

## 3. Enqueue Tasks Under the Human-Approval Gate
1. Create or update rows in `progress.md` (and `board.json` via `tools/mme_board.py` when present) with:
   * `Status: needs_review`
   * `Human Approved: no` (`approved_by_human: false`)
   * `Agent Role: porter`
2. Present the bottom-up task list, routine line ranges, and verification plan to the human engineer.
3. **Hard Stop:** Never transition a task to `approved` or start `port-routine` yourself—wait until the human engineer reviews the scope and sets `Human Approved: yes` (`Status: approved`).
