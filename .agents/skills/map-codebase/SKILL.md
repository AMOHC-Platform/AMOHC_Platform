---
name: map-codebase
description: Reusable step-by-step technique for scanning a connected legacy codebase read-only, mapping files and routines with line ranges, and building a dependency graph before knowledge extraction.
---

# Skill: Map Codebase

> **Used by:** `Mapper` role (`.agents/roles/mapper.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Validate the Connector First
1. Locate and read the target project's `connector.yaml`.
2. Run pre-flight validation before inspecting source code:
   ```bash
   python tools/check_connector.py <path/to/connector.yaml>
   ```
3. Confirm `project.license_confirmed` and `project.ai_sharing_allowed` are both `true`. If not, **stop** and ask the engineer.

## 2. Scan Files, Routines & Dependencies (Read-Only)
1. **Never edit, overwrite, or delete anything inside `project.legacy_path`.**
2. If `tools/map_deps.py` is available, run it against `project.legacy_path` to generate `dep_graph.json` and a dependency summary:
   ```bash
   python tools/map_deps.py <project.legacy_path>
   ```
3. For every source file, confirm by reading the source directly alongside `tools/map_deps.py` output:
   * File path, language, and build entrypoints
   * Every module, subroutine, or function with exact start–end line numbers (`L1-L2`, including closing `end` statements)
   * Dependency edges (`#include`, module `use`, function/subroutine calls)

## 3. Update Line Tracker & Hand Off
1. Record every discovered routine in `progress.md` (with `Status: unmapped` and `Human Approved: no`) so no source lines are overlooked.
2. Do **not** write converted code in `project.modern_output_path`.
3. Hand off the dependency map and routine list to the **`Extractor`** role (`.agents/skills/extract-knowledge/SKILL.md`).
