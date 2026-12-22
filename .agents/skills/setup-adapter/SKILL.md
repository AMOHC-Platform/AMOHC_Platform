---
name: setup-adapter
description: Interactive onboarding playbook using tools/setup_adapter.py scan --json smart recommendations and multiple-choice popups ((Recommended) first) to confirm license/AI gates, target language, build/run commands, tolerances, and sandbox setup before drafting connector.yaml and progress.md.
---

# Skill: Setup Adapter

> **Used by:** Engineer / `Manager` role (Step 1 of `.agents/workflows/modernize-codebase.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Scan Read-Only & Run One-Shot Environment Preflight First
Before opening build/CI files one by one, probing compilers manually, or sending code into prompts:
1. Run **one** combined read-only repo scan + live host/sandbox preflight:
   ```bash
   python tools/setup_adapter.py scan <path/to/legacy_repo> --probe-env --json
   ```
   *(Or run `python tools/check_env.py --deps mpi,fftw3,blas,lapack --json` independently whenever checking runtime readiness.)*
2. Inspect the structured scan output in one pass:
   * **License & docs:** `license_files`, `license_guess`, `readme_files` (`LICENSE*`, `COPYING*`)
   * **Languages, libraries & build system:** `.f90` / `.f` / `.c` / `.cpp` / `.cu`, `Makefile`, `GNUmakefile`, `CMakeLists.txt`, `meson.build`, `build_strategy`, `config_include_files` (`make.arch*`, `*.mk`), `ci_container_files` (`Dockerfile*`, CI YAML), `detected_libraries` (`mpi`, `fftw3`, `blas`, `lapack`, `hdf5`, `netcdf`), `detected_build_flags`, `validation_scripts`, `sample_inputs`
   * **Parallel & cluster clues:** MPI (`mpif90`, `mpicc`, `use mpi`, `mpirun`), OpenMP (`-fopenmp`, `#pragma omp`), CUDA (`nvcc`), Slurm (`#SBATCH`, `*.slurm`, `*.sbatch`)
   * **Live environment preflight (`env_probe`):** `recommended_sandbox_backend` (`docker` vs `wsl` vs `local`), `recommended_python_stack` (ready-now `python-numpy-scipy` / `python-numpy` vs blocked optional frameworks like `jax`), `environment_blockers`, and single-shot `setup_commands`
   * **Smart defaults:** `recommended_build_cmd`, `recommended_out_of_tree_build_cmd` (using `$AMOHC_LEGACY_DIR` for `:ro` safety), `recommended_run_cmd`, `recommended_env`, `recommended_sandbox`, `recommended_tolerances`, and `onboarding_questions`
   * **Module/entrypoint preview:** Run `python tools/map_deps.py <project.legacy_path>` when C/Fortran/C++/CUDA files exist to identify entrypoints and modules.

## 2. Interactive Onboarding Popups (Zero Self-Confirmation)
Never dump long walls of configuration text in chat, and **never** set `license_confirmed: true` or `ai_sharing_allowed: true` yourself (`safety_gate` must remain `false` until the engineer confirms).

Walk the engineer through `onboarding_questions` using concise **interactive multiple-choice popups (`(Recommended)` option first)**:
1. **Popup 1 — License & AI Permission (`license_and_ai_gate`, Hard Stop):**
   * Show detected `LICENSE` path / `license_guess`.
   * Ask the engineer to explicitly confirm both `project.license_confirmed` and `project.ai_sharing_allowed`. If the license is `UNKNOWN` or unclear, pause onboarding until the engineer inspects `LICENSE` directly.
2. **Popup 2 — Target Language, Numeric Stack & Build/Run (`target_language`, `build_and_run`):**
   * Always surface `env_probe` warnings upfront so the engineer never picks an unrunnable/OS-blocked framework blindly; present the verified runnable stack (`recommended_target_language` / `recommended_python_stack` `(Recommended)`) first alongside alternatives (`python-jax`, `cpp`, `rust`, `julia`, `c`).
   * For `Makefile` / external read-only repos (`:ro`), recommend `recommended_out_of_tree_build_cmd` (`--out-of-tree`, using `$AMOHC_LEGACY_DIR` -> `work/<project>/legacy_build`) so build artifacts never touch `project.legacy_path`.
   * Present `recommended_build_cmd` and `recommended_run_cmd` (including detected `mpirun`, OpenMP `env`, or Slurm hints) as options alongside custom/scheduler commands.
3. **Popup 3 — Tolerances & Sandbox (`tolerances`, `sandbox_mode`):**
   * Present `recommended_tolerances` (`1.0e-6` or `1.0e-5` for parallel reductions—always formatted with a decimal float like `1.0e-6`, never `1e-6`).
   * Present the actually available `recommended_sandbox` first (`docker` or rootless `podman` with pre-bundled MPI/FFTW3/BLAS/LAPACK/CMake/SciPy & auto-build on first run, `wsl` bridge on Windows, or native host toolchain directly on Linux/macOS without Docker). If `environment_blockers` exist for the user's chosen setup, show the exact single-shot `setup_commands` (or `work/<project>/setup_env.sh`) **once** instead of running iterative trial-and-error installs.

## 3. Draft `connector.yaml` and Initialize `progress.md`
1. Only after the engineer selects their choices, draft from `connectors/_template/connector.yaml` and `connectors/_template/progress_template.md`:
   ```bash
   python tools/setup_adapter.py draft \
     --repo <path/to/legacy_repo> \
     --name <project_name> \
     --target-language <chosen_language> \
     --probe-env --out-of-tree \
     [--atol <chosen_atol> --rtol <chosen_rtol>] \
     [--confirm-license]
   ```
   *(Pass `--confirm-license` **only** if the engineer explicitly confirmed `license_confirmed` and `ai_sharing_allowed` in Popup 1; otherwise leave both `false`.)*
2. Keep any detected MPI, OpenMP, CUDA, or Slurm notes inside `connector.yaml`'s `notes` (keeping `AGENTS.md` and shared skills 100% free of project-specific settings).

## 4. Capture Golden Baseline, Validate & Pause
1. **Only after** `license_confirmed: true` and `ai_sharing_allowed: true`, build and run the untouched legacy code once (preferring `tools/sandbox_run.py` / `--sandbox` on Windows or cross-OS builds) and save the trusted baseline output to `verification.golden_output_path`.
2. Validate the finalized connector:
   ```bash
   python tools/check_connector.py connectors/<project_name>/connector.yaml
   ```
   Confirm it prints **`PASS`**.
3. Present the validated summary (`connector.yaml`, golden baseline, `progress.md`) and initialize the local MME Kanban board via `tools/mme_board.py` before proceeding to `map-codebase`.
