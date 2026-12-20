# heat1d_f90 (Legacy 1D Heat Diffusion in Fortran 90)

- **License:** MIT (see `legacy/LICENSE`)
- **Legacy source (strictly read-only):** `legacy/heat1d.f90`
  - `module heat_kernels` (`step_heat` subroutine + `compute_l2_norm` pure function using `iso_fortran_env` `real64`)
  - `program heat1d_main` (`501` points, `5000` steps, `r = 0.25`, 1-based indexing `1..501`)
- **Golden baseline:** `tests/golden_output.txt`

## Build & Verify
```bash
# Direct on Linux/WSL (with gfortran installed):
python tools/check_connector.py connectors/heat1d_f90/connector.yaml
python tools/verify.py connectors/heat1d_f90/connector.yaml

# Or inside AMOHC sandbox (Docker / Podman / WSL 2):
python tools/verify.py --sandbox connectors/heat1d_f90/connector.yaml

# Planted-bug check (must FAIL):
python tools/verify.py examples/heat1d_f90/tests/planted_bug_connector.yaml
```
