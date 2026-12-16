# Git & AMO Ticket Conventions (Agent Rules)

> Temporary team-development rules while building AMOHC. Once AMOHC is packaged for external labs, we can move or trim team-specific sections.

Follow these rules on **every** task in this repository:

---

## 1. Change Branches for Every Ticket (One Ticket, One Branch, One PR)
* Every task maps to a Linear ticket (`AMO-<number>`, e.g., `AMO-11`).
* **Never commit directly to `main` or `clean-start`** unless the user explicitly tells you to.
* **Always change branches before editing files:** Check your current branch (`git branch --show-current`). Before starting a new ticket, switch to the base branch, pull latest changes, and create/checkout a new branch with `AMO-<number>` in the branch name:

```text
git checkout clean-start
git pull
git checkout -b <type>/AMO-<number>-<short-kebab-summary>
```

Allowed `<type>` prefixes:
* `feat` — new feature, tool, skill, or example
* `fix` — bug fix
* `docs` — documentation or changelog update
* `test` — unit tests or benchmark runs
* `ci` — GitHub Actions, `CODEOWNERS`, or repo checks
* `chore` — repo setup, `.gitignore`, or cleanup

**Examples:**
* `chore/AMO-1-gitignore-pytest`
* `feat/AMO-2-agents-schema`
* `fix/AMO-11-input-size-limit`

---

## 2. Safe Git Command Rules for Agents
* Always run `git status` and `git diff` before staging files.
* Stage specific files by path (`git add <file1> <file2>`) rather than blind `git add -A` so build artifacts, secrets, or legacy edits never slip in.
* **Never** run destructive or history-rewriting commands (`git push --force`, `git reset --hard`, `git commit --amend`, `git clean -fd`) unless the user explicitly asks for them.
* **Never** bypass hooks (`--no-verify`).
* Ask the user before running `git push` if they have not explicitly asked to push yet.

---

## 3. Commit Message Convention (`<type>(AMO-<number>): <small summary>`)
Keep commit titles **short and small** (under ~60 characters), starting with `<type>(AMO-<number>):`, followed by a clear body explaining *Why*, *What*, and *Verified*:

```text
<type>(AMO-<number>): <small plain-English summary>

Why: <1-2 sentences explaining the problem or goal>
What:
- <bullet list of key changes>
Verified: <exact command(s) run and PASS/FAIL result>
```

**Examples:**
* `chore(AMO-11): add rate limit`
* `fix(AMO-11): reject oversized input`
* `feat(AMO-4): add connector validator`

Full example:
```text
feat(AMO-4): add connector validator

Why: Catch missing paths, typos, and unconfirmed licenses before running verification.
What:
- Add tools/check_connector.py with clear error messages
- Add pytest unit tests in tests/test_check_connector.py
Verified: pytest tests/test_check_connector.py -> 5 passed
```

Never write vague commits like `fix`, `wip`, or `update code`, and keep the first line short.

---

## 4. After Every Push: Pull Request Handoff for Review & Learning
Immediately after pushing a branch (`git push -u origin <branch>`), **stop and give the user a ready-to-paste Pull Request title and simple description** using the format below so Nikhil and Chandrakanth can review each other's PR, learn new concepts, and catch mistakes together:

```markdown
**PR Title:** <type>(AMO-<number>): <small plain-English summary>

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
