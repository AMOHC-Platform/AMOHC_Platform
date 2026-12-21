---
name: setup-adapter
description: Interactive onboarding playbook using tools/setup_adapter.py scan --json smart recommendations and multiple-choice popups ((Recommended) first) to confirm license/AI gates, target language, build/run commands, tolerances, and sandbox setup before drafting connector.yaml and progress.md.
---

# Skill: Setup Adapter

> **Used by:** Engineer / `Manager` role (Step 1 of `.agents/workflows/modernize-codebase.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Scan Read-Only & Inspect Smart Recommendations First
Before reading full source code or sending code into prompts:
1. Run `tools/setup_adapter.py scan --json` strictly read-only on the legacy repository:
   ```bash
   python tools/setup_adapter.py scan <path/to/legacy_repo> --json
   ```
2. Inspect the structured scan output:
   * **License & docs:** `license_files`, `license_guess`, `readme_files` (`LICENSE*`, `COPYING*`)
   * **Languages & build system:** `.f90` / `.f` / `.c` / `.cpp` / `.cu`, `Makefile`, `GNUmakefile`, `CMakeLists.txt`, `meson.build`
   * **Parallel & cluster clues:** MPI (`mpif90`, `mpicc`, `use mpi`, `mpirun`), OpenMP (`-fopenmp`, `#pragma omp`), CUDA (`nvcc`), Slurm (`#SBATCH`, `*.slurm`, `*.sbatch`)
   * **Smart defaults:** `recommended_build_cmd`, `recommended_run_cmd`, `recommended_env`, `recommended_sandbox`, `recommended_tolerances`, and `onboarding_questions`
   * **Module/entrypoint preview:** Run `python tools/map_deps.py <project.legacy_path>` when C/Fortran/C++/CUDA files exist to identify entrypoints and modules.

## 2. Interactive Onboarding Popups (Zero Self-Confirmation)
Never dump long walls of configuration text in chat, and **never** set `license_confirmed: true` or `ai_sharing_allowed: true` yourself (`safety_gate` must remain `false` until the engineer confirms).

Walk the engineer through `onboarding_questions` using concise **interactive multiple-choice popups (`(Recommended)` option first)**:
1. **Popup 1 — License & AI Permission (`license_and_ai_gate`, Hard Stop):**
   * Show detected `LICENSE` path / `license_guess`.
   * Ask the engineer to explicitly confirm both `project.license_confirmed` and `project.ai_sharing_allowed`. If the license is `UNKNOWN` or unclear, pause onboarding until the engineer inspects `LICENSE` directly.
2. **Popup 2 — Target Language & Build/Run (`target_language`, `build_and_run`):**
   * Present `recommended_target_language` (`python (Recommended)`) alongside alternatives (`cpp`, `rust`, `julia`, `c`).
   * Present `recommended_build_cmd` and `recommended_run_cmd` (including detected `mpirun`, OpenMP `env`, or Slurm hints) as the `(Recommended)` option, with custom/scheduler options.
3. **Popup 3 — Tolerances & Sandbox (`tolerances`, `sandbox_mode`):**
   * Present `recommended_tolerances` (`1.0e-6` or `1.0e-5` for parallel reductions—always formatted with a decimal float like `1.0e-6`, never `1e-6`).
   * Present `recommended_sandbox` (`docker (Recommended)`, `wsl` bridge, or native toolchain).

## 3. Draft `connector.yaml` and Initialize `progress.md`
1. Only after the engineer selects their choices, draft from `connectors/_template/connector.yaml` and `connectors/_template/progress_template.md`:
   ```bash
   python tools/setup_adapter.py draft \
     --repo <path/to/legacy_repo> \
     --name <project_name> \
     --target-language <chosen_language> \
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
