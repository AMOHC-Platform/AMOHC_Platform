---
name: setup-adapter
description: Interactive step-by-step technique for scanning any legacy repository read-only, confirming software license and AI-sharing permission first, detecting languages/build/MPI/Slurm setups, drafting connector.yaml and progress.md, validating with check_connector.py, and pausing for engineer confirmation.
---

# Skill: Setup Adapter

> **Used by:** Engineer / `Manager` role (Step 1 of `.agents/workflows/modernize-codebase.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Check License & AI-Sharing Permission First (Hard Gate)
Before sending legacy source code to an AI tool or generating modern code:
1. Run a read-only scan of the target repository without editing anything inside it:
   ```bash
   python tools/setup_adapter.py scan <path/to/legacy_repo>
   ```
2. Inspect detected `LICENSE*`, `COPYING*`, and `README*` files directly.
3. **Stop and ask the human engineer** to confirm:
   * The exact software license (`project.license`, e.g., `MIT`, `BSD-3-Clause`, `Apache-2.0`, `GPL-3.0`, or internal terms)
   * `project.license_confirmed: true`
   * `project.ai_sharing_allowed: true`
4. Keep both `license_confirmed` and `ai_sharing_allowed` as `false` until the engineer explicitly confirms.

## 2. Inspect Build System, Languages & Parallel Clues (Read-Only)
Review the scan summary from `tools/setup_adapter.py scan` (or inspect read-only) for:
* **Build definitions:** `Makefile`, `GNUmakefile`, `CMakeLists.txt`, `meson.build`
* **Scheduler & launch scripts:** `*.sh`, `*.slurm`, `*.sbatch`, `*.pbs` (`#SBATCH`, `srun`, `mpirun`, `mpiexec`)
* **Compilers & parallel models:** MPI (`mpif90`, `mpicc`, `mpi.h`, `use mpi`), OpenMP (`-fopenmp`, `#pragma omp`, `!$omp`), GPU/CUDA (`.cu`, `.cuh`, `nvcc`)
* **Source extensions:** `.f90`, `.f`, `.f95`, `.f03`, `.c`, `.cpp`, `.cu`
* **Module/entrypoint preview:** Run `python tools/map_deps.py <project.legacy_path>` when C/Fortran/C++/CUDA files exist to identify entrypoints and modules.

## 3. Draft `connector.yaml` and Initialize `progress.md`
1. Generate a clean draft from `connectors/_template/connector.yaml` and `connectors/_template/progress_template.md`:
   ```bash
   python tools/setup_adapter.py draft \
     --repo <path/to/legacy_repo> \
     --name <project_name> \
     --target-language <python|cpp|rust|julia|c>
   ```
2. Record detected MPI, OpenMP, CUDA, or Slurm flags inside `notes` (keeping `AGENTS.md` and shared skills 100% free of project-specific settings).
3. Ensure tolerances use decimal scientific notation (for example `1.0e-6`, never `1e-6`).

## 4. Capture Golden Baseline, Validate & Pause for Human Approval
1. **Only after** the engineer confirms license and AI-sharing permission (`true`), build and run the untouched legacy code once (using `tools/sandbox_run.py` if host execution is blocked) and save the trusted output to `verification.golden_output_path`.
2. Update `connectors/<project_name>/connector.yaml` with any refined build/run command and run:
   ```bash
   python tools/check_connector.py connectors/<project_name>/connector.yaml
   ```
   Confirm it prints **`PASS`**.
3. **Hard Stop — Human Confirmation Gate:** Present the drafted `connector.yaml`, detected build/MPI/Slurm summary, proposed tolerances (`atol`, `rtol`), and `progress.md` to the engineer and **pause for explicit confirmation** before proceeding to `map-codebase` (and note launching the local MME Kanban board via `tools/mme_board.py` once available).
