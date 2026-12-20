# AMOHC C & Fortran Regression Scoreboard (`AMO-20`)

> **Runner:** `tools/run_benchmarks.py`  
> **CI Gate:** `.github/workflows/ci.yml` (`python tools/run_benchmarks.py`)  
> **Target Rule:** Clean benchmarks must `PASS` within `atol=1.0e-6`, `rtol=1.0e-6`; every planted-bug fixture must `FAIL` (**`0` false passes required**).

---

## Overall Scoreboard Summary

| Metric | Latest Linux Native Run (WSL Ubuntu) | Latest Sandbox Run (Windows -> WSL) | Target / Requirement |
| :--- | :--- | :--- | :--- |
| **Benchmarks Covered** | `2` (`heat1d_c`, `heat1d_f90`) | `2` (`heat1d_c`, `heat1d_f90`) | All C & Fortran connectors |
| **Clean Cases Passing** | `2 / 2` (`PASS`) | `2 / 2` (`PASS`) | `100%` |
| **Planted Bugs Caught** | `2 / 2` (`100%`) | `2 / 2` (`100%`) | `100%` |
| **False Passes** | **`0`** | **`0`** | **Must be `0`** |
| **Suite Wall Runtime** | `5.47s` (`runs=3`) | `14.69s` (`runs=3`) | Deterministic & fast in CI |
| **Human Interventions** | `0` during regression run (`2` Q&A on `heat1d_c`, `1` Q&A + MME approval on `heat1d_f90` during initial port) | Same | Interactive HITL gates only before porting |
| **Estimated AI Cost / Tokens** | `0` tokens (`tools/run_benchmarks.py` is 100% local/deterministic); initial port runs were IDE-hosted in Antigravity (*not API-metered*; estimated ~25k–60k tokens per small `heat1d_*` port at IDE tier rates) | Same | Re-verification uses zero LLM tokens |

---

## Per-Benchmark Results

### 1. Clean Port Verification (`PASS` Required)

| Benchmark | Language | Connector | Result | Max Diff | Legacy Avg (Linux / WSL Sandbox) | Modern Avg (Linux / WSL Sandbox) | Speedup (`legacy / modern`) | Human Interventions (Porting) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`heat1d_c`** | C11 -> Python | `connectors/heat1d_c/connector.yaml` | `PASS` | `0.00e+00` | `0.0803s` / `0.3672s` | `0.3030s` / `1.1758s` | `0.27x` / `0.31x` | `2` confirmations (`Q1` scope, `Q2` bottom-up + NumPy optimization in `examples/heat1d_c/progress.md`) |
| **`heat1d_f90`** | Fortran 90 -> Python | `connectors/heat1d_f90/connector.yaml` | `PASS` | `0.00e+00` | `0.0104s` / `0.3104s` | `0.3997s` / `0.6477s` | `0.03x` / `0.48x` | `1` interactive indexing/precision popup + MME Kanban approval (`benchmarks/cross_tool_heat1d_f90.md`) |

> **Why Python `modern` looks slower on tiny 501-point grids:** `heat1d` only runs `5000` tiny 1D steps, so Python + `import numpy` process startup dominates total wall time (`~0.30s–0.40s` in native Linux; `~0.65s–1.18s` when bridged across Windows -> WSL DrvFs), whereas pure C/Fortran binaries finish compute in milliseconds. `verify.py` verifies `max_diff=0.00e+00` first, and real HPC solvers (`nsCouette`) benchmark compute-bound grids.

---

### 2. Planted-Bug Regression Gate (`FAIL` Required — `0` False Passes)

| Fixture | Target Bug Planted | Expected Outcome | Observed Outcome | Diagnostic Caught | Caught? |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`heat1d_c_planted_bug`** (`examples/heat1d_c/tests/planted_bug_connector.yaml`) | Halved diffusion step (`0.5 * r` instead of `r` in `examples/heat1d_c/tests/planted_bug_heat1d.py`) | `FAIL` | `FAIL` (`exit=1`) | `FAIL: Value mismatch at index 6: expected 15.656103458342, got 15.733554496245 (diff=7.75e-02 > allowed=1.67e-05, atol=1.00e-06, rtol=1.00e-06)` | Yes |
| **`heat1d_f90_planted_bug`** (`examples/heat1d_f90/tests/planted_bug_connector.yaml`) | Flipped diffusion sign (`u - r * ...` causing exponential blow-up in `examples/heat1d_f90/tests/planted_bug_heat1d.py`) | `FAIL` | `FAIL` (`exit=1`) | `FAIL: Non-finite value (inf) found in modern output` | Yes |

---

## Commands Observed (Reproducible Regression Gate)

* **Linux / CI Native:**
  ```bash
  python tools/run_benchmarks.py
  # SUMMARY: clean=2/2 PASS | planted_bugs_caught=2/2 | false_passes=0 | wall=5.47s | status=PASS
  ```
* **Cross-Platform Sandbox (Windows -> WSL / Docker / Podman):**
  ```bash
  python tools/run_benchmarks.py --sandbox
  # SUMMARY: clean=2/2 PASS | planted_bugs_caught=2/2 | false_passes=0 | wall=14.69s | status=PASS
  ```
* **Machine-Readable JSON Summary (Optional):**
  ```bash
  python tools/run_benchmarks.py --sandbox --json
  ```
