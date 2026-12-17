# Porting Progress & Handoff Tracker

> Project board for `heat1d_c` (copied from `connectors/_template/progress_template.md`).
> Keep every routine and source line range tracked until it is `verified` or `retired`.

## Project Overview
- **Project:** `heat1d_c`
- **Connector:** `connectors/heat1d_c/connector.yaml`
- **Legacy -> Target:** `c` -> `python`
- **License & AI Sharing Confirmed:** `true` (MIT, see `examples/heat1d_c/legacy/LICENSE`)
- **Last Updated:** `2026-12-17` (`AMO-15`)

---

## Routine & Task Board (MME-Compatible)

**Allowed `Agent Role`:** `manager` | `mapper` | `extractor` | `porter` | `verifier`  
**Allowed `Status`:** `unmapped` -> `understood` -> `needs_review` -> `approved` -> `ported` -> `verified` | `retired`

| Task ID | Routine / Scope | Source File & Lines | Agent Role | Status | Human Approved | Verify & Speed Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `T-01` | `step_heat` | `examples/heat1d_c/legacy/heat1d.c:L27-L33` | `verifier` | `verified` | `yes` | `PASS (unoptimized & NumPy-optimized, max_diff=0.00e+00); planted bug -> FAIL` |
| `T-02` | `compute_l2_norm` | `examples/heat1d_c/legacy/heat1d.c:L38-L44` | `verifier` | `verified` | `yes` | `PASS (unoptimized & NumPy-optimized, max_diff=0.00e+00)` |
| `T-03` | `main` (driver loop) | `examples/heat1d_c/legacy/heat1d.c:L46-L82` | `verifier` | `verified` | `yes` | `PASS (standalone & NumPy-optimized, max_diff=0.00e+00)` |

---

## Routine Understanding (`T-01`: `step_heat`)
- **Source lines:** `examples/heat1d_c/legacy/heat1d.c:L27-L33`
- **Inputs:**
  - `u` (`const double *`, length `n = 501`): current 1D temperature grid
  - `n` (`int`): total grid points (`501`)
  - `r` (`double`): dimensionless diffusion coefficient (`0.25`)
- **Output:**
  - `u_next` (`double *`, length `n = 501`): updated temperature grid after one explicit Euler step
- **Math & Boundary Conditions:**
  - Endpoints fixed at zero (`Dirichlet` BCs): `u_next[0] = 0.0`, `u_next[n - 1] = 0.0`
  - Interior update (`1 <= i <= n - 2`): `u_next[i] = u[i] + r * (u[i - 1] - 2.0 * u[i] + u[i + 1])`
- **Numerical Risks & Porting Constraints:**
  - Explicit scheme requires `r <= 0.5` for numerical stability (configured `r = 0.25`).
  - Must write into a separate output buffer (`u_next`), never mutate `u` in-place while neighbors are still being read.
  - Keep `legacy/heat1d.c` strictly read-only; write modern code only inside `examples/heat1d_c/modern/`.

## Routine Understanding (`T-02`: `compute_l2_norm`)
- **Source lines:** `examples/heat1d_c/legacy/heat1d.c:L38-L44`
- **Purpose:** Compute the Euclidean ($L_2$) norm $\sqrt{\sum_{i=0}^{n-1} u[i]^2}$ of the 1D temperature grid.
- **Inputs:**
  - `u` (`const double *`, length `n = 501`): temperature grid values (dimensionless)
  - `n` (`int`): grid size (`501`)
- **Output:**
  - `double`: scalar Euclidean norm (`>= 0.0`)
- **Numerical Risks & Porting Constraints:**
  - Accumulate in IEEE-754 double precision (`float` in Python / `np.float64` in NumPy) to avoid precision loss.
  - Check empty/zero inputs safely; do not alter summation semantics in a way that exceeds `atol`/`rtol`.

## Routine Understanding (`T-03`: `main` driver loop)
- **Source lines:** `examples/heat1d_c/legacy/heat1d.c:L46-L82`
- **Purpose:** Allocate and initialize the sine-wave grid (`u[i] = sin(PI * i / (N - 1))`, fixed `0.0` boundaries), advance `5000` steps with `step_heat`, and print deterministic checkpoints every `1000` steps (`step=%d l2_norm=%.12f mid=%.12f`).
- **Inputs / Parameters (`L17-L21`):**
  - `GRID_POINTS = 501`, `TIME_STEPS = 5000`, `DIFFUSION_R = 0.25`, `REPORT_EVERY = 1000`, `PI_VAL = 3.14159265358979323846`
- **Outputs:**
  - `stdout`: 6 formatted checkpoint lines (`step=0` through `step=5000`)
- **Numerical Risks & Porting Constraints:**
  - Keep `mid_idx = GRID_POINTS // 2` (`250`) integer division matching C `GRID_POINTS / 2`.
  - Keep `%.12f` formatting exact and double-buffered swap (`u`, `u_next`) clean.
  - Optimize (`Optimizer` role) **only after** the unoptimized standalone Python program passes `tools/verify.py`.

---

## Speed Benchmark Log

| Stage | Legacy Avg (s) | Modern Avg (s) | Speedup (`legacy / modern`) | Runs | Command / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline (`T-01` + harness) | `0.0803` | `0.4415` | `0.18x` | `3` | `python tools/verify.py connectors/heat1d_c/connector.yaml` (WSL Ubuntu `gcc 15.2.0` + `Python 3.14.4`; pure-Python loop before `AMO-15` optimization) |
| Full standalone (unoptimized) | `0.1407` | `0.8976` | `0.16x` | `3` | `python tools/verify.py connectors/heat1d_c/connector.yaml` (WSL direct; `--sandbox wsl`: `0.4468s` vs `1.3383s`, `0.33x`, `max_diff=0.00e+00`) |
| Full standalone (NumPy optimized) | `0.1287` | `1.3052` | `0.10x` | `3` | `verify.py` WSL direct (`--sandbox wsl`: `1.0802s` vs `1.7685s`, `0.61x`, `max_diff=0.00e+00`). Note: inner compute loop sped up `18.8x` (`0.7913s` -> `0.0420s`), while `import numpy` over WSL DrvFs added `0.7421s` process startup (`0.2187s` on Windows). |
| Planted bug (`0.5 * r`) | `-` | `-` | `FAIL` | `1` | `python tools/verify.py examples/heat1d_c/tests/planted_bug_connector.yaml` → `FAIL: Value mismatch at index 6` (exit `1`) |

---

## Open Questions & Engineer Decisions
*(Stop and ask the engineer before porting any routine with unanswered questions.)*

- [x] **Q1 (`T-01`):** Confirm scope for `AMO-7` is porting only `step_heat` into `examples/heat1d_c/modern/` with a runnable verification harness comparing against `golden_output.txt`, leaving full `compute_l2_norm` extraction/optimization to `AMO-15`. — **Answer:** `yes (approved by Chandra Kanth on 2026-12-17)`
- [x] **Q2 (`T-02`, `T-03`):** Approve bottom-up porting of `T-02` (`compute_l2_norm`, `L38-L44`) and `T-03` (`main`, `L46-L82`) to a standalone Python program first (`PASS`), followed by a post-correctness NumPy optimization pass (`Optimizer` role) and re-verification. — **Answer:** `approved (by Chandra Kanth on 2026-12-17)`

---

## Next Session Handoff
- **Current Task:** `AMO-15` complete (`T-01`, `T-02`, `T-03` all **`verified`** in `examples/heat1d_c/modern/heat1d.py`, mirroring `legacy/heat1d.c`)
- **Blockers / Waiting On:** None (`AMO-15` ready for PR review)
- **Next Command to Run:** `pytest` + `python tools/verify.py --sandbox connectors/heat1d_c/connector.yaml`
