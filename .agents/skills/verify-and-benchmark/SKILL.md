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
3. Run the AMOHC verifier (always add `--sandbox` on Windows or when host compilers/OS security policies differ from the target runtime):
   ```bash
   python tools/verify.py <path/to/connector.yaml>
   # Or inside sandbox:
   python tools/verify.py --sandbox <path/to/connector.yaml>
   ```

## 3. Strict PASS / FAIL Rules
Treat **any** of the following as an immediate **`FAIL`**:
* Crash or non-zero exit code
* `NaN`, `Inf`, or `-Inf` anywhere in output
* Missing output file or empty output
* Timeout (`execution.timeout_seconds` exceeded)
* Any number outside `|new - old| <= atol + rtol * |old|`
* Skipped check

If verification fails:
1. Report the exact error, failing index/file, and difference.
2. Hand back to the `Porter` role to fix the **modern code** (never the verifier, golden output, or tolerances) and re-run.

## 4. Planted-Bug Sanity Check (When Testing a Benchmark or New Harness)
When verifying a planted-bug fixture, confirm `tools/verify.py` prints **`FAIL`** and exits non-zero. A verifier that passes a planted bug is broken.

## 5. Record Results & Speed Comparison
1. Record the `PASS` / `FAIL` status, `max_diff`, legacy runtime, modern runtime, and speedup (`legacy / modern`) in the project's `progress.md` (and `board.json` if present).
2. Mark the routine's `Status` as `verified` only after all checks pass.

## 6. Proactive Evolution Check (After `FAIL` → Fix → `PASS`)
1. Even when the user did not ask explicitly, if resolving a failure uncovered a subtle universal numerical, compiler, or array-layout pitfall, finish logging the `PASS`, then draft & pre-check a sanitized Lesson Card with `tools/check_lesson.py` and offer a quick **interactive multiple-choice confirmation** to open a draft PR via `.agents/skills/distill-lesson/SKILL.md` and `tools/contribute_pr.py`.
2. Never send unreviewed drafts or private lab identifiers externally.
