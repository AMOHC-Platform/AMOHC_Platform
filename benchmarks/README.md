# AMOHC Benchmarks & Cross-Tool Verification Logs

This folder stores reproducible benchmark trials and cross-tool validation logs (`Antigravity` vs. `Claude Code`), keeping project-specific evaluation results separate from core global rules (`AGENTS.md`, `.agents/`).

## Files
* `RESULTS.md` — Regression scoreboard (`heat1d_c` + `heat1d_f90`, planted-bug catches, `0` false passes, runtime, human gates, and estimated AI usage) produced by `tools/run_benchmarks.py` (`AMO-20`).
* `cross_tool_heat1d_f90.md` — Cross-tool AMOHC workflow validation (`setup-adapter`, `map-codebase`, `extract-knowledge`, `plan-port`, `verify-and-benchmark`) on `heat1d_f90` (`AMO-17`).
