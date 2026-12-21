# Changelog

All notable changes to the **AMOHC Platform** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

- Local Migration Management Environment (`MME`) Kanban UI (`tools/mme_board.py`, `tools/mme_server.py`, `.agents/roles/manager.md`, `.agents/skills/mme-manager/SKILL.md`), read-only AMOHC MCP Server (`mcp_server/` with `stdio`, HTTP, Vercel serverless `https://amohcmcp.vercel.app`, rate limits, input caps, payload-free audit logging, and optional Bearer auth hook), and Self-Evolving Central Brain (`tools/check_lesson.py`, `distill-lesson`, `search_lessons`, `get_lesson`).

---

## [0.2.0] - 2026-12-21

### Added
- **Fortran 90 Support & Benchmark (`AMO-16`):**
  - Added `gfortran` support in `docker/Dockerfile.sandbox` and the `heat1d_f90` benchmark (`examples/heat1d_f90/`) with golden baseline, verified Python port, and planted-bug fixture (`FAIL`).
- **Multi-File Dependency Mapper & Knowledge Validator (`AMO-13`, `AMO-23`):**
  - Added `tools/map_deps.py` for Fortran 77/90 and multi-file C dependency graphs + bottom-up porting order (`tests/test_map_deps.py`).
  - Added `tools/check_knowledge.py` and `knowledge_base/` schemas enforcing source line citations, answered open questions, and `human_confirmed: true` (`tests/test_check_knowledge.py`).
- **Make, MPI/OpenMP & Multi-File Verification (`AMO-18`):**
  - Extended `connectors/_template/connector.yaml`, `tools/check_connector.py`, `tools/sandbox_run.py`, and `tools/verify.py` with `execution.env`, `execution.slurm_script`, and multi-file `verification.outputs` (`tests/test_verify.py`).
- **Interactive `setup-adapter` Skill (`AMO-19`):**
  - Added `tools/setup_adapter.py` and `.agents/skills/setup-adapter/SKILL.md` to scan `Makefile`, `CMakeLists.txt`, Slurm scripts, compilers, and `LICENSE`, draft `connector.yaml` + `progress.md`, and pause for human confirmation.
- **Benchmark Suite & Regression Scoreboard (`AMO-20`):**
  - Added `tools/run_benchmarks.py` and `benchmarks/RESULTS.md` wired into `.github/workflows/ci.yml` to enforce `0` false passes across C and Fortran benchmarks.
- **Tool Harness Standard, `create-tool` & Cross-Tool Compatibility (`AMO-17`, `AMO-29`, `AMO-30`, `AMO-35`):**
  - Added `tools/registry.yaml`, `tools/_template.py`, `tools/eval_harness.py`, `docs/contributing-tools.md`, `.agents/skills/create-tool/SKILL.md`, `execution.submit_cmd` / `verification.extractor_cmd` hooks, `Structurer` role (`tools/check_structure_equivalence.py`), and `CLAUDE.md` bridge for Claude Code + Antigravity.

---

## [0.1.0] - 2026-12-17

### Added
- **Adapter Schema & Pre-Flight Validator (`AMO-2`, `AMO-4`):**
  - Expanded starter template at `connectors/_template/connector.yaml` supporting separate legacy/modern build & run commands, `working_dir`, `timeout_seconds`, `actual_output_path` (`stdout` or file), `atol`/`rtol` tolerances, `benchmark_runs`, and explicit `license_confirmed` / `ai_sharing_allowed` safety gates.
  - Added `tools/check_connector.py` + `pytest` unit tests (`tests/test_check_connector.py`) with plain-English validation diagnostics.
- **Strict Numerical Verifier & Runtime Benchmarking (`AMO-5`):**
  - Upgraded `tools/verify.py` + `tests/test_verify.py` to enforce `|new - old| <= atol + rtol * |old|`, reject `NaN`/`Inf`/MSVC non-finite tokens, empty outputs, count mismatches, crashes, and timeouts, support file outputs, and report legacy vs. modern execution speedups.
- **Host-Independent Sandbox Runner (`AMO-34`):**
  - Added `docker/Dockerfile.sandbox`, `tools/sandbox_run.py`, `--sandbox` / `--sandbox-backend` (`auto`, `docker`, `podman`, `wsl`) support in `tools/verify.py`, and `tests/test_sandbox.py` with `:ro` legacy mounts and `--network=none` container isolation.
- **Four-Layer `.agents/` Architecture, Roles & Skills (`AMO-6`, `AMO-14`, `AMO-33`):**
  - Separated `.agents/` into `rules/`, `workflows/` (`modernize-codebase.md`), `roles/` (`mapper.md`, `extractor.md`, `porter.md`, `verifier.md`, `optimizer.md`), and pure reusable `skills/` (`map-codebase`, `extract-knowledge`, `plan-port`, `port-routine`, `verify-and-benchmark`).
  - Added MME-compatible session handoff tracker template at `connectors/_template/progress_template.md` and structure tests (`tests/test_skills_and_templates.py`).
- **First End-to-End Benchmark & Planted-Bug Proof (`AMO-1`, `AMO-3`, `AMO-7`):**
  - Added MIT-licensed 1D heat diffusion C example (`examples/heat1d_c/legacy/heat1d.c`), golden baseline (`golden_output.txt`), adapter (`connectors/heat1d_c/connector.yaml`), verified Python port of `step_heat` (`PASS`), session tracker (`examples/heat1d_c/progress.md`), and planted-bug fixture (`examples/heat1d_c/tests/planted_bug_connector.yaml` → `FAIL`).
- **CI & Anti-Cheat Locks (`AMO-8`):**
  - Added `.github/workflows/ci.yml` running `pytest`, connector checks, clean `PASS` verification, planted-bug `FAIL` verification, and Docker sandbox smoke tests on every PR, plus `.github/CODEOWNERS` locks on verification assets.
- **Documentation & Architecture Portal Source (`AMO-9`):**
  - Added `docs/overview.md`, `docs/quickstart.md`, `docs/adapter-setup.md`, `docs/workflow.md`, `docs/verification.md`, `docs/mcp-tools.md`, `docs/architecture.md`, end-state system design diagram (`docs/assets/amohc-system-design.jpg`), and `CHANGELOG.md` (`v0.1.0`).
