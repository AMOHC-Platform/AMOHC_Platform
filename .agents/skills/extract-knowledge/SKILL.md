---
name: extract-knowledge
description: Reusable step-by-step technique for extracting purpose, inputs, outputs, units, equations, and numerical risks with exact source line citations into a private Knowledge Base before planning or porting.
---

# Skill: Extract Knowledge

> **Used by:** `Extractor` role (`.agents/roles/extractor.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Read Connector & Dependency Map First
1. Validate `connector.yaml` with `python tools/check_connector.py <path/to/connector.yaml>`.
2. Read `dep_graph.json` and `progress.md` to inspect mapped routines and source line ranges.
3. **Never edit, overwrite, or delete anything inside `project.legacy_path`.**

## 2. Extract Structured Knowledge Per Routine
For each routine, record in `knowledge/` (`knowledge.json` / Markdown summary) and `progress.md`:
* **Source location:** Exact file path and line range (`<file>:<L1-L2>`)
* **Purpose:** Short plain-English explanation of what the routine computes
* **Inputs & Outputs:** Parameter names, types, array shapes, indexing conventions (1-based vs. 0-based), and physical units
* **Science & Edge Cases:** Governing equations, boundary conditions, constants, and numerical stability risks

## 3. Stop When Unsure (Ask the Engineer)
1. Never guess missing units, boundary conditions, tolerances, or undocumented global state.
2. Log every ambiguity under *Open Questions* in `progress.md` / `knowledge/` with `human_confirmed: false`, and wait for the human engineer's answers.
3. When `tools/check_knowledge.py` is available, run it to confirm every routine has source line citations, zero unanswered questions, and human confirmation:
   ```bash
   python tools/check_knowledge.py <path/to/knowledge.json>
   ```

## 4. Update Status & Hand Off
1. Update documented routines in `progress.md` from `unmapped` to `understood` (keeping `Human Approved: no`).
2. Hand off to `.agents/skills/plan-port/SKILL.md` to order tasks bottom-up for human review.
