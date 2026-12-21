---
name: create-tool
description: Check tools/registry.yaml, ask/read MME approval for adapter-local vs. reusable tools, scaffold safely from tools/_template.py, wire connector hooks, test, and draft a PR for reusable tools.
---

# Skill: Create Tool

> **Used by:** `Manager`, `Extractor`, or contributor workflows (`docs/contributing-tools.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Search Existing Tools First (Never Duplicate)
1. Inspect `tools/registry.yaml` by `capabilities`, `role`, and `purpose` before writing any script.
2. If an existing core tool (`tools/setup_adapter.py`, `tools/map_deps.py`, `tools/sandbox_run.py`, `tools/verify.py`, `tools/eval_harness.py`, etc.) already covers the capability, reuse it cleanly.

## 2. Confirm Scope & Human Approval (`lab_local` vs. `reusable_auto_pr`)
1. Check if an approved missing-tool ticket already exists in `work/<project>/tool_requests.json` (created via `tools/mme_server.py`) or `board.json` (`type: "tool_request"`, `approved_by_human: true`).
2. Otherwise, ask the human engineer via a concise **interactive multiple-choice prompt** (putting `(Recommended)` first) or the local MME Kanban UI:
   * **Adapter-local (`connectors/<project>/tools/<tool>.py`, `lab_local`):** Specific to one codebase's custom binary file, probe table, or cluster quirk. Stays inside the project adapter and never enters core `tools/`.
   * **Reusable core tool (`tools/<tool>.py`, `reusable_auto_pr`):** Domain-agnostic format or scheduler capability (`HDF5`, `NetCDF`, `Slurm`, etc.) with **zero** private lab code, internal paths, or secrets, ready to register and contribute back via Pull Request.
3. Never create or wire an unapproved missing tool silently.

## 3. Scaffold Strictly From `tools/_template.py`
1. Copy `tools/_template.py` into the target path (`connectors/<project>/tools/<tool>.py` or `tools/<tool>.py`).
2. Follow the AMOHC standard tool contract:
   * Support `--connector`, `--json`, `--timeout`, `--sandbox`, and custom flags via `configure_parser`.
   * Enforce exit codes **`0`** (`PASS`), **`1`** (`FAIL`), and **`2`** (`USAGE_ERROR` for missing flags or missing dependencies).
   * Enforce `ensure_not_in_legacy`, `ensure_within_workspace`, `run_command_with_timeout`, `reject_non_finite_numbers`, and `reject_non_finite_text`.
   * **Anti-cheat invariant:** Never modify `tools/verify.py`, `verification.golden_output_path`, `atol`, or `rtol`.

## 4. Wire Adapter Hooks & Verify Tests
1. When building an adapter-local output converter or cluster wrapper, wire it into `connector.yaml`:
   * **`execution.submit_cmd`**: Optional scheduler/wrapper command (runs directly or wraps `{cmd}`).
   * **`verification.extractor_cmd`** (or per-output `verification.outputs[].extractor_cmd`): Optional converter turning binary/`HDF5`/`NetCDF` outputs into finite numbers/text for `tools/verify.py`.
2. Write `pytest` tests (`tests/test_<tool>.py` for core tools, or project-scoped tests for adapter tools) covering:
   * Clean conversion / execution (`exit 0`, valid JSON with `schema_version`)
   * Mandatory `FAIL` (`exit 1`) on `NaN`, `Inf`, bad numeric values, timeout, or legacy/workspace write attempts
   * `USAGE_ERROR` (`exit 2`) on missing flags or missing optional dependencies
3. Validate end-to-end before finishing:
   ```bash
   python tools/check_connector.py <path/to/connector.yaml>
   python tools/verify.py <path/to/connector.yaml>
   pytest -v
   python tools/eval_harness.py
   ```

## 5. Register Core Tools & Automate Auto-PR (`reusable_auto_pr`)
1. If adding a reusable core tool in `tools/`, register it in `tools/registry.yaml` (with `name`, `script`, `scope`, `role`, `capabilities`, `purpose`, `cli`, `inputs`, `outputs`, `exit_codes`) so `tools/eval_harness.py` passes 1-to-1 sync.
2. Confirm with the human engineer via an interactive multiple-choice prompt that **zero** private lab code, data, secrets, or host paths are included.
3. Stage and open the contribution Pull Request automatically with `tools/contribute_pr.py`:
   ```bash
   python tools/contribute_pr.py --kind tool --tool-file tools/<tool>.py --test-file tests/test_<tool>.py --registry-entry <entry.yaml> --connector <path/to/connector.yaml> --stage-dir <work_dir>/contributions/<tool> --dry-run --json
   python tools/contribute_pr.py --kind tool --tool-file tools/<tool>.py --test-file tests/test_<tool>.py --registry-entry <entry.yaml> --connector <path/to/connector.yaml> --stage-dir <work_dir>/contributions/<tool> --create-pr --human-confirmed --json
   ```
   *(If `gh` CLI is unauthenticated or offline, provide the generated `PR_DRAFT.md` and `CONTRIBUTION_MANIFEST.json` bundle to the engineer.)*
