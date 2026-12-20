# Porting Progress & Handoff Tracker (`heat1d_f90`)

> Project board for `heat1d_f90` (copied from `connectors/_template/progress_template.md`).
> Keep every routine and source line range tracked until it is `verified` or `retired`.

## Project Overview
- **Project:** `heat1d_f90`
- **Connector:** `connectors/heat1d_f90/connector.yaml`
- **Legacy -> Target:** `fortran` -> `python`
- **License & AI Sharing Confirmed:** `true` (MIT, see `examples/heat1d_f90/legacy/LICENSE`)
- **Last Updated:** `2026-12-20`

---

## Routine & Task Board (MME-Compatible)

| Task ID | Routine / Scope | Source File & Lines | Agent Role | Status | Human Approved | Verify & Speed Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `T-01` | `heat_kernels::step_heat` | `examples/heat1d_f90/legacy/heat1d.f90:L20-L32` | `verifier` | `verified` | `yes` | `PASS (max_diff=0.00e+00); legacy=0.2344s, modern=0.3895s (0.60x, sandbox=wsl); planted bug -> FAIL (inf, exit 1)` |
| `T-02` | `heat_kernels::compute_l2_norm` | `examples/heat1d_f90/legacy/heat1d.f90:L35-L47` | `verifier` | `verified` | `yes` | `PASS (exact match)` |
| `T-03` | `heat1d_main` | `examples/heat1d_f90/legacy/heat1d.f90:L51-L86` | `verifier` | `verified` | `yes` | `PASS (all 6 checkpoints verified)` |

---

## Fortran -> Python Differences Captured
- **1-based to 0-based indexing:** Fortran `1` and `n` (`do i = 2, n - 1`) map to Python `0`, `n - 1`, and `1:-1`.
- **Precision (`real64`):** `use, intrinsic :: iso_fortran_env, only: wp => real64` maps directly to `numpy.float64`.
- **`gfortran` `F0.12` formatting:** Values `< 1.0` print without leading zero (e.g., `.990178924232`); `tools/verify.py` parses both `.990...` and `0.990...` identically.
