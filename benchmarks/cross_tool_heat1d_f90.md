# Cross-Tool AMOHC Workflow Log (`heat1d_f90` — `AMO-17`)

> **Target Codebase:** `examples/heat1d_f90/legacy/heat1d.f90` (`connectors/heat1d_f90/connector.yaml`)  
> **Host Environment:** Windows 11 + Python `3.13.12` (`.venv`) + WSL 2 Ubuntu (`GNU Fortran 15.2.0`)  
> **Workflow Skills Exercised:** `setup-adapter`, `map-codebase`, `extract-knowledge`, `plan-port`, `port-routine`, `verify-and-benchmark`

---

## Side-by-Side Tool Status

| Check / Stage | Google Antigravity | Claude Code |
| :--- | :--- | :--- |
| **Instruction Discovery** | `PASS` (`AGENTS.md` + `.agents/` native) | `Pending` (bridged via root `CLAUDE.md`) |
| **Repo Scan & Connector Preflight** | `PASS` (`LICENSE: MIT`, `legacy_language: fortran`, `check_connector.py`: valid) | `Pending` |
| **Dependency Map (`map_deps.py`)** | `PASS` (`4` units mapped bottom-up, `1` routine edge) | `Pending` |
| **Knowledge Extraction & `check_knowledge.py`** | `PASS` (`3` confirmed routines, `1` human question answered) | `Pending` |
| **MME Gate (`mme_board.py`)** | `PASS` (`check-approved T-01` blocked `exit=1` -> approved `exit=0`) | `Pending` |
| **Clean Port Verify (`verify.py --sandbox`)** | `PASS` (`max_diff=0.00e+00`, `atol=1.00e-06`, `rtol=1.00e-06`) | `Pending` |
| **Runtime Speed (`runs=3, sandbox=wsl`)** | `legacy_avg=0.4509s`, `modern_avg=0.9908s` (`speedup=0.46x`) | `Pending` |
| **Planted-Bug Check (`planted_bug_connector.yaml`)** | `PASS` (`FAIL: Non-finite value (inf)`, `exit=1`) | `Pending` |
| **Full `pytest` Regression Suite** | Run after final cross-tool fixes (see below) | `Pending` |

---

## 1. Google Antigravity Trial (`2026-12-20`)

### Commands & Observed Results
1. **Preflight Scan & Validation:**
   * `python tools/setup_adapter.py scan examples/heat1d_f90/legacy` → `License files: LICENSE (guess: MIT)`, `Legacy language: fortran (1 source file(s))`
   * `python tools/check_connector.py connectors/heat1d_f90/connector.yaml` → `PASS: Connector config is valid (heat1d_f90: fortran -> python).`
2. **Dependency Mapping (`map-codebase`):**
   * `python tools/map_deps.py examples/heat1d_f90/legacy/heat1d.f90` → Mapped `heat_kernels` (`L11-L49`), `step_heat`, `compute_l2_norm`, and `heat1d_main` in bottom-up order (`compute_l2_norm` -> `heat_kernels` -> `step_heat` -> `heat1d_main`).
3. **Knowledge & Human-Gate Trial (`extract-knowledge` + `plan-port`):**
   * Initial dry-run mistake caught by engineer: the agent initially pre-filled `Q1` and called `mme_board.py approve T-01` inside a scratch script without genuinely asking the human engineer.
   * **Corrected Interactive Flow:** Asked the engineer concise interactive multiple-choice popup questions (`ask_question` with `(Recommended)` choices first) confirming 1-based Fortran bounds (`1..n` -> `0..n-1`, midpoint `251` -> `250`), `float64` / `1.0e-6` precision, HITL rules, and launched the local MME Kanban UI (`tools/mme_server.py` at `http://127.0.0.1:8765`) for live human approval (`Needs User Review` -> `Approved`).
   * `python tools/check_knowledge.py <scratch>/knowledge.json` → `PASS: Knowledge Base is valid (heat1d_f90: 3 routine(s) confirmed).`
   * `python tools/mme_board.py generate ...` → generated `6` unapproved tickets cleanly (`T-01` `check-approved` blocked `exit=1` until genuine engineer confirmation).
4. **Verification & Planted-Bug Check (`verify-and-benchmark`):**
   * `python tools/verify.py --sandbox connectors/heat1d_f90/connector.yaml` →
     `PASS: All 24 numbers matched within tolerance (max_diff=0.00e+00, atol=1.00e-06, rtol=1.00e-06)`
     `SPEED: legacy_avg=0.4509s modern_avg=0.9908s speedup=0.46x (runs=3, sandbox=wsl)` (`exit=0`)
   * `python tools/verify.py --sandbox examples/heat1d_f90/tests/planted_bug_connector.yaml` →
     `FAIL: Non-finite value (inf) found in modern output` (`exit=1`)

### Real Ambiguities & Bugs Found During Antigravity Trial (Fixed in `AMO-17`)
1. **Missing `CLAUDE.md` Entrypoint:** Claude Code discovers `CLAUDE.md` by default rather than `AGENTS.md`, while `.agents/roles/README.md` assumed both editors auto-load `AGENTS.md` + `.agents/`. Fixed by adding root `CLAUDE.md` bridging `@AGENTS.md` and `.agents/`.
2. **Windows PowerShell UTF-8 BOM Failure (`utf-8-sig`):** Writing `knowledge.json` from Windows PowerShell (`Set-Content -Encoding UTF8`) included a UTF-8 BOM that caused `tools/check_knowledge.py` and `tools/mme_board.py` to fail JSON parsing. Fixed both scripts to read with `encoding="utf-8-sig"`.
3. **`verify-and-benchmark` `--sandbox` Host Guidance:** Clarified in `.agents/skills/verify-and-benchmark/SKILL.md` to pass `--sandbox` on Windows or when legacy binaries target Linux containers (`heat1d.out`).
4. **Fortran End-Line Confirmation:** `tools/map_deps.py` line ranges for subroutines/programs can stop before closing `end` / blank lines (`L20-L30` vs. `L20-L32`, `L51-L70` vs. `L51-L91`). Clarified in `.agents/skills/map-codebase/SKILL.md` to confirm closing `end` lines directly in source files.
5. **Interactive Human-in-the-Loop UX Guardrail:** Enforced concise interactive multiple-choice popups (`ask_question` with recommended choices first) or local MME Kanban approval (`tools/mme_server.py`), explicitly forbidding AI self-approval/self-answering or dense chat prose dumps across `CLAUDE.md`, `.agents/skills/extract-knowledge/SKILL.md`, `.agents/skills/plan-port/SKILL.md`, and Linear (`AMO-17`, `AMO-25`, `AMO-27`).

---

## 2. Claude Code Trial (`Pending`)

Claude Code CLI was not yet installed on the test machine (`claude CLI not on PATH`, `claude not in WSL`). Once Claude Code is available, run this exact checklist in a fresh Claude Code session opened in `AMOHC_Platform` and update the table above:

1. Verify Claude Code automatically loads `CLAUDE.md` + `@AGENTS.md` and ask it to onboard `heat1d_f90` following `.agents/workflows/modernize-codebase.md` (`setup-adapter` -> `map-codebase` -> `extract-knowledge` -> `plan-port` -> `verify-and-benchmark`) strictly without editing `examples/heat1d_f90/legacy/`.
2. Confirm Claude Code stops to verify `heat1d.f90` boundary conditions / `1`-based indexing before coding.
3. Run:
   ```bash
   python tools/verify.py --sandbox connectors/heat1d_f90/connector.yaml
   python tools/verify.py --sandbox examples/heat1d_f90/tests/planted_bug_connector.yaml
   ```
4. Record pass/fail status, timing, human questions asked, and any ambiguous wording Claude Code encountered in the table above before closing `AMO-17`.
