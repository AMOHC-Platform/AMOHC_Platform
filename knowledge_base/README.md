# AMOHC Shared Central Brain (`knowledge_base/`)

This directory holds AMOHC's **sanitized, versioned Lesson Cards** (`lessons/*.yaml`) and searchable index (`index.json`).

## Privacy Rule (Strictly Enforced)
* **Private project knowledge** (`knowledge.json`, routine names, line numbers, equations, and lab paths) stays **local** on the lab's machine.
* **Shared Lesson Cards** here contain **zero** proprietary code, **zero** local file paths (`C:\`, `/home/`, `/Users/`), and **zero** secrets or emails—only universal scientific porting and verification lessons.

## Lesson Card Schema (`lessons/<slug>.yaml`)

```yaml
id: "<kebab-case-id>"
languages: ["fortran", "python"]
topic: "<short title>"
symptom: "<what failed or looked misleading>"
root_cause: "<why it happens technically>"
rule: "<clear action/guardrail for future runs>"
regression_check: "<how to verify it never recurs>"
source_pr: "<AMO-X or PR #>"
reviewed: true
```

## How It Evolves
1. A real `FAIL` → fix → `PASS` cycle uncovers a reusable gotcha.
2. `distill-lesson` (`AMO-31`) drafts a sanitized Lesson Card and `tools/check_lesson.py` verifies zero private data leaked.
3. After PR review + passing benchmarks, the Lesson Card merges into `main` and becomes searchable via the AMOHC MCP Server (`search_lessons` / `get_lesson`, `AMO-32`).
