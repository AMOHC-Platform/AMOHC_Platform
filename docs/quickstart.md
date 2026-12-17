# Quickstart

This guide walks through AMOHC's first end-to-end benchmark, **`heat1d_c`**—a small MIT-licensed 2-routine C program solving 1D explicit heat diffusion (`step_heat` and `compute_l2_norm`), with `step_heat` ported to Python, verified against a trusted golden baseline (`PASS`), and checked against a planted math bug (`FAIL`).

---

## Prerequisites

- **Python 3.11+** with `pip`
- **A C compiler (`gcc`)** — available natively on Linux/macOS, or on Windows via WinLibs/MSYS2, WSL 2 Ubuntu, or Docker/Podman (`--sandbox`).

---

## 1. Install Dev Dependencies & Run Unit Tests

From the repository root:

```bash
python -m venv .venv
```

Activate or invoke the virtual environment and install `requirements-dev.txt`:

```powershell
# Windows PowerShell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -v
```

```bash
# Linux / macOS / WSL
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -v
```

---

## 2. Run Pre-Flight Connector Validation

Before running any build or verification, validate the `heat1d_c` adapter configuration:

```bash
python tools/check_connector.py connectors/heat1d_c/connector.yaml
```

Expected output:

```text
PASS: Connector config is valid (heat1d_c: c -> python).
```

If you run the validator on the blank starter template (`connectors/_template/connector.yaml`), it exits with code `1` and lists every field you need to fill in for a new codebase:

```bash
python tools/check_connector.py connectors/_template/connector.yaml
```

---

## 3. Verify the Clean `heat1d_c` Port (`PASS` + Speed Comparison)

Run `tools/verify.py` against `connectors/heat1d_c/connector.yaml`:

```bash
python tools/verify.py connectors/heat1d_c/connector.yaml
```

If `gcc` is inside Docker, Podman, or Windows WSL 2 instead of your host `PATH`, add `--sandbox`:

```bash
# Auto-selects docker -> podman -> wsl (on Windows)
python tools/verify.py --sandbox connectors/heat1d_c/connector.yaml

# Or explicitly target Docker or WSL 2:
python tools/sandbox_run.py --build-image --backend docker
python tools/verify.py --sandbox --sandbox-backend docker connectors/heat1d_c/connector.yaml
python tools/verify.py --sandbox --sandbox-backend wsl connectors/heat1d_c/connector.yaml
```

Expected output (`exit code 0`):

```text
PASS: All 24 numbers matched within tolerance (max_diff=0.00e+00, atol=1.00e-06, rtol=1.00e-06)
SPEED: legacy_avg=0.0803s modern_avg=0.4415s speedup=0.18x (runs=3)
```

*(Tip: If `docker` CLI is installed on Windows while Docker Desktop is closed, either start Docker Desktop first or pass `--sandbox-backend wsl` explicitly. Inside WSL Ubuntu, ensure `gcc` and the `python` alias exist via `wsl sudo apt update && sudo apt install -y build-essential python-is-python3`.)*

*(Note: Milestone 1 intentionally ports `step_heat` as a clear pure-Python loop first to prove mathematical accuracy; vectorization/optimization happens only after correctness in Step 7.)*

---

## 4. Prove the Planted-Bug Check Triggers `FAIL`

AMOHC requires every benchmark to prove that a real math mistake is caught. `examples/heat1d_c/tests/planted_bug_heat1d.py` scales the diffusion update by `0.5 * r` instead of `r`:

```bash
python tools/verify.py examples/heat1d_c/tests/planted_bug_connector.yaml
```

Expected output (`exit code 1`):

```text
FAIL: Value mismatch at index 6: expected 15.656103458342, got 15.733554496245 (diff=7.75e-02 > allowed=1.67e-05, atol=1.00e-06, rtol=1.00e-06)
```

---

## 5. Inspect the Routine & Session Tracker

Open `examples/heat1d_c/progress.md` to see how AMOHC records:
- Exact legacy source line citations (`examples/heat1d_c/legacy/heat1d.c:L27-L33`)
- Inputs, outputs, Dirichlet boundary conditions, and CFL stability notes (`r <= 0.5`)
- Human approval status (`Human Approved: yes`), verification result, and benchmark speeds.
