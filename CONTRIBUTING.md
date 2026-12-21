# Contributing to AMOHC Platform (`CONTRIBUTING.md`)

> **Audience:** AMOHC framework developers (`Nikhil Chakravarthy` & `Chandra Kanth Pogula`) and upstream open-source contributors.  
> **Runtime separation:** Agents modernizing an external legacy HPC codebase read only `AGENTS.md`, `CLAUDE.md`, and `.agents/`—they do **not** follow Linear ticket or PR contributor conventions during user runs.

Follow these contributor conventions when working on `AMOHC_Platform` itself:

---

## 0. Check Linear Prerequisites & Order Before Starting
* **Check Linear first:** Before writing code or creating a branch for `AMO-<number>`, inspect the Linear ticket (`AMO-<number>`) for:
  1. **Assignee:** Confirm it belongs to the current developer (`Nikhil Chakravarthy` or `Chandra Kanth`).
  2. **`blockedBy` / Dependencies:** Check the status of every blocking ticket.
* **Stop if blocked:** If **any** prerequisite ticket is not **`Done`** (and merged into `main`), **do NOT start the ticket**. Report which prerequisite ticket(s) must finish first and suggest the next unblocked ticket.
* **Move status cleanly:** Move a ticket to **`In Progress`** only once all prerequisites are `Done` and you have pulled the latest `main`.

---

## 1. Change Branches for Every Ticket (One Ticket, One Branch, One PR)
* Every platform task maps to a Linear ticket (`AMO-<number>`, e.g., `AMO-11`) or focused open-source contribution.
* **Never commit directly to `main`.**
* **Always change branches before editing files:** Switch to `main`, pull latest changes, and create/checkout a feature branch:

```text
git checkout main
git pull origin main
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
* `chore/AMO-37-cleanup-harness-for-nscouette`

*(If a ticket branch already exists, rebase it onto the latest `main` instead of deleting it; delete branches only after their PR is merged.)*

---

## 2. Safe Git Command Rules
* Always run `git status` and `git diff` before staging files.
* Stage specific files by path (`git add <file1> <file2>`) rather than blind `git add -A` so build artifacts, secrets, or legacy edits never slip in.
* **Never** run destructive or history-rewriting commands (`git push --force`, `git reset --hard`, `git commit --amend`, `git clean -fd`) without explicit permission.
* **Never** bypass hooks (`--no-verify`).
* Ask the user before running `git push` if they have not explicitly asked to push yet.

---

## 3. Commit Message Convention (`<type>(AMO-<number>): <small summary>`)
Keep commit titles short and concise, starting with `<type>(AMO-<number>):`, followed by a clear body explaining *Why*, *What*, and *Verified*:

```text
<type>(AMO-<number>): <small plain-English summary>

Why: <1-2 sentences explaining the problem or goal>
What:
- <bullet list of key changes>
Verified: <exact command(s) run and PASS/FAIL result>
```

---

## 4. After Every Push: Pull Request Handoff for Review & Learning
Immediately after pushing a branch (`git push -u origin <branch>`), provide a ready-to-paste Pull Request title and plain-English description so teammates can review each other's PR, learn new concepts, and verify safety checks together:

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
