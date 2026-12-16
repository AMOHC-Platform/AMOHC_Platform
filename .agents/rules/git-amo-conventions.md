# Git & AMO Ticket Conventions (Agent Rules)

> Temporary team-development rules while building AMOHC. Once AMOHC is packaged for external labs, we can move or trim team-specific sections.

Follow these rules on **every** task in this repository:

---

## 1. One Ticket, One Branch, One Pull Request
* Every task maps to a Linear ticket (`AMO-<number>`, e.g., `AMO-4`).
* **Never commit directly to `main` or `clean-start`** unless the user explicitly tells you to.
* Before editing any file, check your branch (`git branch --show-current`) and create/switch to a ticket branch:

```text
<type>/AMO-<number>-<short-kebab-summary>
```

Allowed `<type>` prefixes:
* `feat` — new feature, tool, skill, or example
* `fix` — bug fix
* `docs` — documentation or changelog update
* `test` — unit tests or benchmark runs
* `ci` — GitHub Actions, `CODEOWNERS`, or repo checks
* `chore` — repo setup, `.gitignore`, or cleanup

**Examples:**
* `chore/AMO-1-gitignore-pytest-gcc`
* `feat/AMO-2-agents-connector-schema`
* `docs/AMO-9-initial-docs-changelog`

---

## 2. Safe Git Command Rules for Agents
* Always run `git status` and `git diff` before staging files.
* Stage specific files by path (`git add <file1> <file2>`) rather than blind `git add -A` so build artifacts, secrets, or legacy edits never slip in.
* **Never** run destructive or history-rewriting commands (`git push --force`, `git reset --hard`, `git commit --amend`, `git clean -fd`) unless the user explicitly asks for them.
* **Never** bypass hooks (`--no-verify`).
* Ask the user before running `git push` if they have not explicitly asked to push yet.

---

## 3. Commit Message Convention (`AMO-<number>`)
Every commit must start with the Linear ticket ID (`AMO-<number>`) and have a clear, beginner-friendly description:

```text
AMO-<number> <type>: <short plain-English summary>

Why: <1-2 sentences explaining the problem or goal>
What:
- <bullet list of key changes>
Verified: <exact command(s) run and PASS/FAIL result>
```

**Example:**
```text
AMO-4 feat: add connector.yaml pre-flight validator

Why: Catch missing paths, typos, and unconfirmed licenses before running verification.
What:
- Add tools/check_connector.py with beginner-friendly error messages
- Add pytest unit tests in tests/test_check_connector.py
Verified: pytest tests/test_check_connector.py -> 5 passed
```

Never write vague commits like `fix`, `wip`, or `update code`.

---

## 4. After Every Push: Pull Request Handoff for Review & Learning
Immediately after pushing a branch (`git push -u origin <branch>`), **stop and give the user a ready-to-paste Pull Request title and simple description** using the format below so Nikhil and Chandrakanth can review each other's PR, learn new concepts, and catch mistakes together:

```markdown
**PR Title:** AMO-<number> <type>: <short plain-English summary>

### What Changed (Simple English)
- <2-4 short bullets explaining what was added or changed and why>

### What We Learned / New Concepts
- <Explain any new tool, flag, or engineering concept used here in 1-3 simple sentences>

### How It Was Tested
- `<exact command>` → `<PASS / FAIL / output>`

### Reviewer Checklist
- [ ] Does this match the `AMO-<number>` ticket acceptance criteria?
- [ ] Were legacy files left untouched?
- [ ] Were `verify.py`, tolerances, and golden outputs left untouched (unless part of an approved tool PR)?
```
