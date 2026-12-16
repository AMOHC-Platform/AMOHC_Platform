# heat1d_c (Legacy 1D Heat Diffusion Example)

- **License:** MIT (see `legacy/LICENSE`)
- **Legacy source (read-only once merged):** `legacy/heat1d.c`
  - `step_heat`: advances the 1D temperature grid (`501` points, `5000` steps, `r = 0.25`) with fixed `0.0` endpoints.
  - `compute_l2_norm`: computes the Euclidean (L2) norm of the grid.
- **Golden baseline:** `tests/golden_output.txt`

## Build & Run
```powershell
gcc -std=c11 -O2 -Wall -Wextra -Wpedantic -Werror examples/heat1d_c/legacy/heat1d.c -o examples/heat1d_c/legacy/heat1d.exe -lm
.\examples\heat1d_c\legacy\heat1d.exe
```

## Baseline Execution Time (Captured for AMO-3)
- **Environment:** Windows, `gcc.exe (Rev5, Built by MSYS2 project) 16.1.0` with `-std=c11 -O2`
- **Determinism check:** 5 of 5 runs produced identical output matching `tests/golden_output.txt`
- **Process wall-clock runtime (5 runs):** min `22.73 ms`, median `27.49 ms`, mean `27.68 ms`
