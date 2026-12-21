---
name: distill-lesson
description: Distill a real failure-to-fix discovery into a sanitized Lesson Card, strip/block private lab paths and secrets with tools/check_lesson.py, get human privacy approval, and rebuild knowledge_base/index.json.
---

# Skill: Distill Lesson

> **Used by:** `Verifier`, `Optimizer`, `Manager`, or post-run review (`knowledge_base/README.md`)  
> **Always-on laws:** `AGENTS.md`

## 1. When to Distill a Lesson Card (Proactive Detection)
1. Proactively trigger whenever a real **`FAIL` → root-cause fix → `PASS`** cycle (verified with `tools/verify.py` or `tools/run_benchmarks.py`) uncovers a **universal, reusable** scientific, compiler, numerical, or porting lesson—even if the user did not explicitly ask to save a lesson.
2. Skip trivial typos or one-off quirks specific to a single lab repository.

## 2. Draft a Universal, Zero-Leak Lesson Card
Write a temporary draft YAML card (e.g., inside `work/<project>/lessons/<kebab-case-id>.yaml`, never inside `project.legacy_path`) following `knowledge_base/README.md`:

```yaml
id: "<kebab-case-id>"
languages: ["fortran", "python"]
topic: "<short universal title>"
symptom: "<what failed or looked misleading>"
root_cause: "<technical reason why it happens across codebases>"
rule: "<concrete guardrail or coding rule for future runs>"
regression_check: "<how tests should verify it never recurs>"
source_pr: "<PR # or reference>"
reviewed: false
```

**Strict Privacy Rules (Zero Lab Leaks):**
* **Zero proprietary or lab source code:** Never paste proprietary equations, subroutine bodies, or variable dumps.
* **Zero local machine or cluster paths:** Never include `C:\`, `D:\`, `/Users/`, `/home/`, `/scratch/`, `~/`, `$HOME`, or `%USERPROFILE%`.
* **Zero secrets, credentials, or emails:** Never include API keys, tokens, private keys, cluster hostnames, internal IPs, or email addresses.
* **Zero project-specific identifiers:** Replace private repository names, file names, and routine names with universal language/domain descriptions.

## 3. Run Automated Privacy Sanitizer & Schema Check
1. Validate the draft against schema rules, path/secret detectors, and active project terms:
   ```bash
   python tools/check_lesson.py <draft_card.yaml> --draft --connector <path/to/connector.yaml>
   ```
   *(Pass `--knowledge <path/to/knowledge.json>` or `--project-term <name>` when extra legacy identifiers should be checked; pass `--sanitize-out <cleaned.yaml>` to redact leaked patterns into `<LOCAL_PATH>`/`<REDACTED_*>` placeholders if needed, then rewrite any placeholder into clean universal prose.)*
2. Never proceed or commit if `tools/check_lesson.py` reports any leak or schema error (`FAIL`, exit code `1`).

## 4. Mandatory Human Privacy Confirmation Gate
1. **Never set `reviewed: true` silently.** Present the full sanitized Lesson Card draft and `--json` scan result to the human engineer cleanly using an **interactive multiple-choice prompt** (putting the recommended verification choice first) or MME review (`tools/mme_server.py`), explicitly asking them to confirm:
   * Zero private lab code, proprietary algorithms, routine names, local paths, emails, hosts, or secrets remain.
   * The rule and regression check are accurate and worth adding to `knowledge_base/lessons/`.
2. Wait for explicit human approval (`yes`) before flipping `reviewed: true` and copying to `knowledge_base/lessons/<id>.yaml`.

## 5. Stage PR Bundle, Open Pull Request & Rebuild Index
1. Preview and stage the clean PR bundle safely first (`--dry-run`):
   ```bash
   python tools/contribute_pr.py --kind lesson --lesson <approved_card.yaml> --connector <path/to/connector.yaml> --stage-dir <work_dir>/contributions/<id> --json
   ```
2. After human approval (`reviewed: true`) and confirmation to submit, automatically branch, rebuild `knowledge_base/index.json`, push, and open a draft Pull Request via GitHub CLI:
   ```bash
   python tools/contribute_pr.py --kind lesson --lesson <approved_card.yaml> --connector <path/to/connector.yaml> --stage-dir <work_dir>/contributions/<id> --create-pr --human-confirmed --json
   ```
   *(If offline or `gh` CLI is unauthenticated, hand the generated `PR_DRAFT.md`, `CONTRIBUTION_MANIFEST.json`, and exact `git` / `gh pr create` commands cleanly to the engineer.)*
3. Confirm verification passes:
   ```bash
   python tools/check_lesson.py --rebuild-index --json
   pytest -v
   python tools/eval_harness.py
   ```
