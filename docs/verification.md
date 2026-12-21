# Verification, Sandboxing & Anti-Cheat Locks

Trustworthy verification is the core of AMOHC. `tools/verify.py` compares outputs from converted modern code against trusted golden outputs saved from the untouched legacy code, enforces strict failure rules, and benchmarks execution speed.

---

## 1. Numerical Comparison (`atol` and `rtol`)

Floating-point arithmetic across languages, compilers, and architectures can differ in the last few binary digits. AMOHC checks every extracted number $x_{\text{new}}$ against the golden baseline value $x_{\text{old}}$ using combined absolute and relative tolerances:

$$|x_{\text{new}} - x_{\text{old}}| \le \text{atol} + \text{rtol} \times |x_{\text{old}}|$$

- **`atol` (Absolute Tolerance):** Handles values near zero where percentage comparison breaks down.
- **`rtol` (Relative Tolerance):** Scales proportionally for large scientific magnitudes.
- **Output Sources:** Supports terminal output (`actual_output_path: "stdout"`), single file outputs (`actual_output_path: "path/to/result.txt"`), and **multi-file verification** (`verification.outputs` list of `{name, golden_path, actual_path, atol, rtol}` entries). Every listed file must exist, be non-empty, and pass its tolerances, and `execution.env` variables (such as `OMP_NUM_THREADS`) are forwarded to both local and `--sandbox` runs. When no numbers are present in either output, `verify.py` falls back to exact trimmed text comparison.

---

## 2. Strict `FAIL` Conditions

`tools/verify.py` immediately exits non-zero (`FAIL`) on **any** of the following:

1. **Build or runtime crash:** Non-zero exit code from `modern_build_cmd`, `modern_run_cmd`, `legacy_build_cmd`, or `legacy_run_cmd`.
2. **Non-finite tokens (`NaN` / `Inf`):** Detects `NaN`, `-NaN`, `Inf`, `-Inf`, `Infinity`, and Windows MSVC markers (`1.#INF`, `1.#IND`, `1.#QNAN`) before comparing numbers—preventing silent regex skips.
3. **Empty or missing output:** Empty stdout/file or missing `actual_output_path` / `golden_output_path`.
4. **Number count mismatch:** Modern code prints more or fewer numbers than the golden baseline.
5. **Tolerance breach:** Reports the exact failing index, expected vs. actual values, raw difference, and allowed threshold.
6. **Timeout:** Kills processes exceeding `execution.timeout_seconds`.

---

## 3. Runtime Speed Benchmarking

On every passing run, `tools/verify.py` averages `verification.benchmark_runs` executions of both modern and legacy commands and prints a `SPEED:` summary line:

```text
PASS: All 24 numbers matched within tolerance (max_diff=0.00e+00, atol=1.00e-06, rtol=1.00e-06)
SPEED: legacy_avg=0.0803s modern_avg=0.4415s speedup=0.18x (runs=3)
```

---

## 4. Host-Independent Sandbox Execution (`--sandbox`)

`tools/sandbox_run.py` and `docker/Dockerfile.sandbox` allow AMOHC to compile and verify C, Fortran, and Python targets identically across machines—even when compilers are absent on the host OS or Windows Device Guard blocks unsigned `.exe` binaries.

```bash
# Build the hardened Linux container image (gcc, gfortran, Python, pytest, NumPy, PyYAML)
python tools/sandbox_run.py --build-image --backend docker

# Run verification inside the sandbox
python tools/verify.py --sandbox connectors/heat1d_c/connector.yaml

# Explicitly select a backend: auto | docker | podman | wsl
python tools/verify.py --sandbox --sandbox-backend docker connectors/heat1d_c/connector.yaml
python tools/verify.py --sandbox --sandbox-backend wsl connectors/heat1d_c/connector.yaml
```

### Isolation Guarantees by Backend
- **`docker` / `podman` (Full Container Isolation):** Runs with `--network=none` (zero internet access), non-root user (`host uid:gid` on POSIX or `amohc`), timeout cleanup (`docker rm -f`), and mounts `project.legacy_path` as **`:ro` (read-only)** so legacy files cannot be altered even by buggy build scripts.
- **`wsl` (Windows WSL 2 Bridge):** Translates Windows paths (`C:\...` → `/mnt/c/...`) to run Linux compilers inside local WSL Ubuntu when Docker/Podman are unavailable. Use `--require-container` on `tools/sandbox_run.py` whenever strict container isolation is mandatory.

---

## 5. Benchmark Suite & Regression Scoreboard (`AMO-20`)

`tools/run_benchmarks.py` runs every C and Fortran benchmark (`heat1d_c`, `heat1d_f90`, plus their planted-bug fixtures) in one command and blocks regressions in CI:

```bash
# Run all benchmarks + planted-bug checks
python tools/run_benchmarks.py

# Run inside the sandbox (e.g., WSL or Docker)
python tools/run_benchmarks.py --sandbox --sandbox-backend wsl
```

- Clean benchmarks **must `PASS`**, and every planted-bug fixture **must `FAIL`** (`0` false passes allowed).
- Results (bugs caught, false passes, runtime, and speedups) are recorded in `benchmarks/RESULTS.md`.

---

## 6. Planted-Bug Checks & CI Anti-Cheat Locks

Written rules in `AGENTS.md` are backed by repository enforcement:
- **GitHub Actions CI (`.github/workflows/ci.yml`):** On every PR and push to `main`, CI runs `pytest`, `check_connector.py`, clean `heat1d_c` verification (`PASS`), planted-bug verification (`examples/heat1d_c/tests/planted_bug_connector.yaml` — **must `FAIL`**), and a Docker sandbox build + verification smoke test.
- **`.github/CODEOWNERS`:** Requires peer review from repository code owners whenever a PR touches `tools/verify.py`, `tools/sandbox_run.py`, `docker/Dockerfile.sandbox`, `AGENTS.md`, `.agents/rules/`, `connectors/*/connector.yaml`, `examples/*/tests/golden_output.txt`, or `.github/`.
