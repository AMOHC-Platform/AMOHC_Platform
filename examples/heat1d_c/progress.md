# Porting Progress & Handoff Tracker

> Project board for `heat1d_c` (copied from `connectors/_template/progress_template.md`).
> Keep every routine and source line range tracked until it is `verified` or `retired`.

## Project Overview
- **Project:** `heat1d_c`
- **Connector:** `connectors/heat1d_c/connector.yaml`
- **Legacy -> Target:** `c` -> `python`
- **License & AI Sharing Confirmed:** `true` (MIT, see `examples/heat1d_c/legacy/LICENSE`)
- **Last Updated:** `2026-12-17`

---

## Routine & Task Board (MME-Compatible)

**Allowed `Agent Role`:** `manager` | `mapper` | `extractor` | `porter` | `verifier`  
**Allowed `Status`:** `unmapped` -> `understood` -> `needs_review` -> `approved` -> `ported` -> `verified` | `retired`

| Task ID | Routine / Scope | Source File & Lines | Agent Role | Status | Human Approved | Verify & Speed Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `T-01` | `step_heat` | `examples/heat1d_c/legacy/heat1d.c:L27-L33` | `porter` | `ported` | `yes` | `modern output max_diff=0.00e+00; full verify.py blocked on WinError 4551 (legacy_run_cmd); planted bug -> FAIL (exit 1)` |
| `T-02` | `compute_l2_norm` | `examples/heat1d_c/legacy/heat1d.c:L38-L44` | `porter` | `unmapped` | `no` | `deferred to AMO-15` |
| `T-03` | `main` (driver loop) | `examples/heat1d_c/legacy/heat1d.c:L46-L82` | `porter` | `unmapped` | `no` | `deferred to AMO-15 (test harness in AMO-7)` |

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

---

## Speed Benchmark Log

| Stage | Legacy Avg (s) | Modern Avg (s) | Speedup (`legacy / modern`) | Runs | Command / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline (`T-01` + harness) | `-` | `-` | `-` | `3` | `python tools/verify.py connectors/heat1d_c/connector.yaml` |

---

## Open Questions & Engineer Decisions
*(Stop and ask the engineer before porting any routine with unanswered questions.)*

- [x] **Q1 (`T-01`):** Confirm scope for `AMO-7` is porting only `step_heat` into `examples/heat1d_c/modern/` with a runnable verification harness comparing against `golden_output.txt`, leaving full `compute_l2_norm` extraction/optimization to `AMO-15`. — **Answer:** `yes (approved by Chandra Kanth on 2026-12-17)`

---

## Next Session Handoff
- **Current Task:** `T-01` (`step_heat`) — planted-bug `FAIL` verified (`exit 1`); clean `verify.py` blocked at `legacy_run_cmd`
- **Blockers / Waiting On:** Windows Device Guard (`WinError 4551`) blocks running freshly compiled `heat1d.exe` on this host (`wsl -l -v` has no distro; `docker` not installed). Needs WSL Ubuntu / Docker / Linux CI run to record `PASS` + `SPEED`.
- **Next Command to Run:** `python tools/verify.py connectors/heat1d_c/connector.yaml` (in WSL/Linux or after enabling a sanctioned Linux sandbox)
