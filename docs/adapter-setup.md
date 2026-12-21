# Adapter Setup (`connector.yaml`)

AMOHC connects to any legacy repository through a **codebase adapter** (`connectors/<project_name>/connector.yaml`). These are codebase adapters—not AI model adapters—isolating everything unique to one project so AMOHC's core rules, skills, and verifiers never need project-specific edits.

---

## 1. Copy the Starter Templates

For a new codebase named `my_solver`, copy both templates from `connectors/_template/`:

```bash
mkdir -p connectors/my_solver work/my_solver
cp connectors/_template/connector.yaml connectors/my_solver/connector.yaml
cp connectors/_template/progress_template.md work/my_solver/progress.md
```

---

## 2. `connector.yaml` Field Reference

```yaml
project:
  name: "my_solver"                  # Short project identifier
  legacy_language: "fortran"         # c | fortran | cpp | mixed
  target_language: "python"          # python | cpp | rust | julia | c
  legacy_path: "/path/to/legacy"     # Strictly read-only source file or directory
  modern_output_path: "work/my_solver/modern" # Only folder where converted code is written
  license: "MIT"                     # Software license (e.g., MIT, BSD-3-Clause, GPL-3.0)
  license_confirmed: true            # Must be true after a human confirms license terms
  ai_sharing_allowed: true           # Must be true after confirming code may be shared with AI tools

execution:
  working_dir: "."                   # Directory where build and run commands execute
  legacy_build_cmd: ""               # Optional compile command for legacy code (e.g., "make")
  legacy_run_cmd: "./legacy_solver"  # Runs untouched legacy code (e.g., "mpirun -np 2 ./solver")
  modern_build_cmd: ""               # Optional compile command for modern code (blank for Python)
  modern_run_cmd: "python work/my_solver/modern/run.py"
  env: {}                            # Optional env vars (e.g., OMP_NUM_THREADS: "2")
  slurm_script: ""                   # Optional path to Slurm batch script
  submit_cmd: ""                     # Optional scheduler/wrapper hook
  timeout_seconds: 30                # Kills hanging runs and marks FAIL if exceeded

verification:
  golden_output_path: "work/my_solver/tests/golden_output.txt"
  actual_output_path: "stdout"       # "stdout" or path to output file produced by modern_run_cmd
  outputs: []                        # Optional list of multi-file outputs (replaces single-file fields when non-empty)
  extractor_cmd: ""                  # Optional adapter-local converter (e.g., HDF5/binary -> numbers)
  atol: 1.0e-6                       # Human-approved absolute tolerance (write 1.0e-6 with decimal!)
  rtol: 1.0e-6                       # Human-approved relative tolerance (write 1.0e-6 with decimal!)
  benchmark_runs: 3                  # Number of runs averaged for legacy vs. modern runtime

notes: ""                            # Project-specific notes (keep here, never in AGENTS.md)
```

### Important YAML & Safety Notes
- **Write scientific notation with a decimal point (`1.0e-6`, not `1e-6`):** Standard YAML 1.1 parsers (`PyYAML`) treat `1e-6` without a decimal point as a string (`'1e-6'`) rather than a floating-point number. `tools/check_connector.py` catches this automatically.
- **License & AI Permission Gate:** Both `project.license_confirmed` and `project.ai_sharing_allowed` default to `false` in the template and must be explicitly set to boolean `true` by a human engineer after reviewing the codebase's license (`MIT`, `GPL-3.0`, institutional rules, etc.).
- **Human-Owned Tolerances:** Agents are forbidden from editing `atol`, `rtol`, or `golden_output_path` to make a failing check pass.

---

## 3. Validate with `tools/check_connector.py`

Always run the pre-flight validator before starting conversion:

```bash
python tools/check_connector.py connectors/my_solver/connector.yaml
```

`check_connector.py` verifies:
1. Valid YAML structure with `project`, `execution`, and `verification` mappings.
2. All required strings are non-empty.
3. `project.legacy_path`, `execution.working_dir`, and `verification.golden_output_path` exist on disk.
4. `license_confirmed` and `ai_sharing_allowed` are boolean `true` (rejecting strings like `"true"`).
5. `atol >= 0`, `rtol >= 0`, `timeout_seconds > 0`, and `benchmark_runs >= 1` (rejecting booleans, `NaN`, and `Inf`).

---

## 4. Make, MPI/OpenMP & Multi-File Outputs (`AMO-18`, `AMO-19`, `AMO-30`)

For real HPC solvers that compile with `make` / `cmake`, use `mpirun` or OpenMP threads, and write multiple output files:

```yaml
execution:
  working_dir: "work/my_mpi_solver"
  legacy_build_cmd: "make -C /path/to/legacy"
  legacy_run_cmd: "mpirun -np 2 ./solver.out"
  modern_build_cmd: ""
  modern_run_cmd: "mpirun -np 2 python modern/solver.py"
  env:
    OMP_NUM_THREADS: "2"
  slurm_script: "run.slurm"
  timeout_seconds: 120

verification:
  outputs:
    - name: "energy"
      golden_path: "tests/golden/energy.dat"
      actual_path: "energy.dat"
      atol: 1.0e-6
      rtol: 1.0e-6
    - name: "torque"
      golden_path: "tests/golden/torque.dat"
      actual_path: "torque.dat"
  atol: 1.0e-6
  rtol: 1.0e-6
  benchmark_runs: 3
```

### Related Adapter Tools (Ready)
- **Interactive `setup-adapter` skill (`AMO-19`):** Run `python tools/setup_adapter.py scan <repo>` and `python tools/setup_adapter.py draft --repo <repo> --name <project>` (guided by `.agents/skills/setup-adapter/SKILL.md`) to scan `Makefile`, `CMakeLists.txt`, Slurm scripts, compilers, and `LICENSE`, draft `connector.yaml` + `progress.md`, and pause for human license/tolerance confirmation.
- **Adapter tool hooks (`AMO-29`, `AMO-30`):** Plug custom binary/HDF5 extractors (`verification.extractor_cmd`) or scheduler wrappers (`execution.submit_cmd`) from `connectors/<project>/tools/` into `connector.yaml` without modifying core `tools/verify.py`. See [Contributing Tools](contributing-tools.md).
