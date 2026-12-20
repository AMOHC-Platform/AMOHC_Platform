# Contributing Tools to AMOHC Platform

AMOHC keeps the core verification harness simple and codebase-agnostic by separating **one-project adapter scripts** from **reusable core tools**.

---

## 1. Check `tools/registry.yaml` First

Before writing a new script, check [tools/registry.yaml](../tools/registry.yaml) to see if AMOHC already solves the problem (for example `setup_adapter.py`, `map_deps.py`, `sandbox_run.py`, `verify.py`, or `run_benchmarks.py`). Never duplicate core tools.

---

## 2. Where Should a New Tool Live? (`connectors/<project>/tools/` vs. Core `tools/`)

Choose the location based on whether another HPC codebase can reuse the tool without project-specific edits:

| Question | Adapter-Local (`connectors/<project>/tools/`) | Core AMOHC (`tools/`) |
| :--- | :--- | :--- |
| **Who needs it?** | Only this one codebase / lab format | Many HPC codebases (`HDF5`, `NetCDF`, `Slurm`, `CMake`, `OpenMP`/`MPI`) |
| **Examples** | Parsing a solver-specific binary checkpoint, custom `nsCouette` probe table, lab-only queue wrapper | Generic `HDF5`/`NetCDF` numeric extractor, generic `Slurm` job wrapper, regression runner |
| **Privacy & sharing** | Stays local with the project's connector (never needs to leave the lab if private) | Open-source, domain-agnostic, zero private lab paths or solver secrets |
| **Registry & PR flow** | Wired only into `connectors/<project>/connector.yaml` (adapter hooks) | Registered in `tools/registry.yaml`, tested in `tests/`, contributed via PR |

---

## 3. Standard AMOHC Tool Contract (`tools/_template.py`)

Every new core tool (and recommended adapter-local helper) should start by copying [tools/_template.py](../tools/_template.py) and following this contract:

### Required CLI Flags
* `--connector <path/to/connector.yaml>` — Read project paths and settings strictly read-only (`load_connector_readonly`).
* `--json` — Emit structured JSON (`tool`, `status`, `exit_code`, `connector`, `message`, `data`, `elapsed_seconds`) alongside human-readable text mode.
* `--timeout <seconds>` — Default `30.0`, enforced on every external process (`run_command_with_timeout`).

### Standard Exit Codes
| Exit Code | Status | Meaning |
| :---: | :--- | :--- |
| **`0`** | `PASS` | Tool ran cleanly and all safety/numeric checks succeeded. |
| **`1`** | `FAIL` | Validation failure, non-finite value (`NaN`/`Inf`), timeout exceeded, or legacy write violation. |
| **`2`** | `USAGE_ERROR` | Bad CLI flags, missing connector path, or missing optional dependency (e.g. `h5py`). |

### Mandatory Safety Guarantees
1. **Treat `project.legacy_path` as strictly read-only:** Use `ensure_not_in_legacy(output_path, legacy_path)` before writing any file.
2. **Reject `NaN`, `Inf`, and `-Inf`:** Run `reject_non_finite_numbers` and `reject_non_finite_text` on extracted outputs so silent corrupted numbers never pass.
3. **Never weaken verification:** Custom tools must never modify `tools/verify.py`, saved golden outputs, or tolerances (`atol`/`rtol`).

---

## 4. Submitting a Core Tool via Pull Request

1. **Create a feature branch** from `main` (e.g., `git checkout -b feat/AMO-XX-hdf5-extractor` or `feat/hdf5-extractor`).
2. **Copy `tools/_template.py`** -> `tools/<your_tool>.py` and implement your tool logic inside `action(...)` + optional `required_dependencies`.
3. **Register the tool** in `tools/registry.yaml` with `name`, `script`, `role`, `purpose`, `cli`, `inputs`, `outputs`, and `exit_codes`.
4. **Add unit tests** in `tests/test_<your_tool>.py` covering:
   * Exit `0` (`PASS`) and valid `--json` output
   * Exit `1` (`FAIL`) on `NaN`/`Inf`, timeout, and attempted legacy writes
   * Exit `2` (`USAGE_ERROR`) on missing CLI flags or missing optional dependencies
5. **Run the full test suite** (including the registry/contract check):
   ```bash
   pytest -v
   ```
6. **Open a Pull Request** describing *What Changed*, *How It Was Tested*, and *What We Learned* (containing zero private lab code or internal paths).
