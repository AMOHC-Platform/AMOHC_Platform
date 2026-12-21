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
1. **Check known pitfalls first:** Query `search_lessons` (via the connected AMOHC MCP server) or read `knowledge_base/index.json` locally for `project.legacy_language` and `project.target_language` so known indexing, `NaN`/`Inf`, or numerical gotchas are flagged early.
2. For each routine, record in `knowledge/` (`knowledge.json` / Markdown summary) and `progress.md`:
* **Source location:** Exact file path and line range (`<file>:<L1-L2>`)
* **Purpose:** Short plain-English explanation of what the routine computes
* **Inputs & Outputs:** Parameter names, types, array shapes, indexing conventions (1-based vs. 0-based), and physical units
* **Science & Edge Cases:** Governing equations, boundary conditions, constants, and numerical stability risks

## 3. Stop When Unsure (Interactive Human Gate)
1. Never guess missing units, boundary conditions, tolerances, or undocumented global state, and **never** self-answer `open_questions` or set `human_confirmed: true` without genuine human input.
2. Log every ambiguity under *Open Questions* in `progress.md` / `knowledge.json` (`human_confirmed: false`). Ask the engineer cleanly **either** with concise **interactive multiple-choice popups (`(Recommended)` option first)** **or** by launching `python tools/mme_server.py <work_dir>` (`http://127.0.0.1:<port>`) and waiting for UI confirmation—never overload chat with dense prose question walls.
3. When `tools/check_knowledge.py` is available, run it after human confirmation to confirm every routine has source line citations, zero unanswered questions, and `human_confirmed: true`:
   ```bash
   python tools/check_knowledge.py <path/to/knowledge.json>
   ```

## 4. Update Status & Hand Off
1. Update documented routines in `progress.md` from `unmapped` to `understood` (keeping `Human Approved: no`).
2. Hand off to `.agents/skills/plan-port/SKILL.md` to order tasks bottom-up for human review.
