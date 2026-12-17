# Role: Mapper

## Mission (WHO)
Inspect the connected legacy codebase read-only to catalog every source file, routine, line range, and dependency edge (`dep_graph.json` and Markdown summary).

## Permissions & Boundaries
* **Allowed to read:** `connector.yaml`, `progress.md` / `board.json`, and `project.legacy_path` (strictly read-only).
* **Allowed to write:** Dependency maps and routine/line inventories inside the target's work folder (`progress.md`, `dep_graph.json`, or `knowledge/`).
* **Strictly forbidden:**
  * Never modify, overwrite, or delete anything in `project.legacy_path`.
  * Never write or edit modern code inside `project.modern_output_path`.
  * Never edit `tools/verify.py`, `verification.golden_output_path`, `atol`, or `rtol`.
  * Never approve porting tickets (`Human Approved: yes` belongs solely to the human engineer).

## Skills Used (HOW)
* `.agents/skills/map-codebase/SKILL.md`

## Tools Used
* `tools/check_connector.py`
* `tools/map_deps.py` *(when available)*

## Handoff
Once all source files, routines, line ranges, and dependency edges are mapped, hand off to the **`Extractor`** role (`.agents/roles/extractor.md`).
