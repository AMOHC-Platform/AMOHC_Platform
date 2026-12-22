---
name: verify-and-benchmark
description: Reusable step-by-step technique for validating connector configs, running AMOHC verification against golden outputs, enforcing strict FAIL rules, and recording legacy vs. modern runtime speed.
---

# Skill: Verify and Benchmark

> **Used by:** `Verifier` role (`.agents/roles/verifier.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. Anti-Cheat Pre-Check
Before running verification, confirm none of these protected assets were modified by an agent to force a `PASS`:
* `tools/verify.py`
* `verification.golden_output_path`
* `verification.atol` and `verification.rtol` in `connector.yaml` (only a human engineer may change tolerances)

## 2. Validate Config & Run Verification
1. Validate the connector configuration first (and run `python tools/check_env.py --connector <path/to/connector.yaml> --json` if an environment, compiler, or Python package failure occurs):
   ```bash
   python tools/check_connector.py <path/to/connector.yaml>
   ```
2. Build commands inside `--sandbox` automatically expose `$AMOHC_LEGACY_DIR` (container `/legacy_ro` or WSL path) so out-of-tree `Makefile`/`CMake` steps can build into `work/<project>/` without modifying `project.legacy_path`. If `execution.modern_build_cmd` is non-empty, configure it rather than mutating legacy sources.
3. Run the AMOHC verifier (always add `--sandbox` on Windows or when Docker/Podman container isolation is available; omit `--sandbox` on Linux/macOS clusters or laptops running natively without Docker/Podman):
   ```bash
   python tools/verify.py <path/to/connector.yaml>
   # Or inside sandbox (Docker/Podman/WSL):
   python tools/verify.py --sandbox <path/to/connector.yaml>
   ```

## 3. Strict PASS / FAIL Rules & `% Error` Reporting
Treat **any** of the following as an immediate **`FAIL`**:
* Crash or non-zero exit code
* `NaN`, `Inf`, or `-Inf` anywhere in output
* Missing output file or empty output
* Timeout (`execution.timeout_seconds` exceeded)
* Any number outside `|new - old| <= atol + rtol * |old|`
* Skipped check

If verification fails:
1. Report the exact error, failing index/file, numerical difference, and **modernized `% error`** (`max % error`, `mean % error`, or failing index `% error` from `tools/verify.py`).
2. Still show legacy vs. modernized comparison metrics alongside the error details so the engineer sees exact drift and runtime impact.
3. Hand back to the `Porter` role to fix the **modern code** (never the verifier, golden output, or tolerances) and re-run.

## 4. Planted-Bug Sanity Check (When Testing a Benchmark or New Harness)
When verifying a planted-bug fixture, confirm `tools/verify.py` prints **`FAIL`** and exits non-zero. A verifier that passes a planted bug is broken.

## 5. Display Benchmark Comparison & `% Error` to Engineer
After **every** verification / optimization run and upon **project completion**:
1. Run `python tools/verify.py [--sandbox] <path/to/connector.yaml>` (and pass `--json` / `--report` when needed; when `work/<project>/` exists, `benchmark_report.json` also updates the local MME UI banner automatically).
2. Always display a concise **Legacy vs. Modernized Benchmark & Error Table** directly to the HPC engineer:
   * **Status:** `PASS` / `FAIL` (plus matched value count or failing error detail)
   * **Legacy Avg Runtime (s)** vs. **Modernized Avg Runtime (s)** and **Speedup (`legacy / modern`)** (runs + sandbox)
   * **Max Abs Error** and **Modernized `% Error` (`max % error` & `mean % error`)** — highlighting the failing index `% error` whenever any error occurred
3. Record those same metrics in `progress.md` (`## Speed Benchmark & Accuracy Log`) and `board.json`, marking a routine `Verified` only after all checks `PASS`.

## 6. Proactive Evolution Check (After `FAIL` → Fix → `PASS`)
1. Even when the user did not ask explicitly, if resolving a failure uncovered a subtle universal numerical, compiler, or array-layout pitfall, finish logging the `PASS`, then draft & pre-check a sanitized Lesson Card with `tools/check_lesson.py` and offer a quick **interactive multiple-choice confirmation** to open a draft PR via `.agents/skills/distill-lesson/SKILL.md` and `tools/contribute_pr.py`.
2. Never send unreviewed drafts or private lab identifiers externally.
