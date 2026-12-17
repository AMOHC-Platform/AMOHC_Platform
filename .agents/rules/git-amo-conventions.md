# Git & AMO Ticket Conventions (Agent Rules)

> Temporary team-development rules while building AMOHC. Once AMOHC is packaged for external labs, we can move or trim team-specific sections.

Follow these rules on **every** task in this repository:

---

## 0. Check Linear Prerequisites & Order Before Starting
* **Always check Linear first:** Before writing code or creating a branch for `AMO-<number>`, call Linear `get_issue` on `AMO-<number>` and inspect:
  1. **Assignee:** Confirm it belongs to the current developer (`Nikhil Chakravarthy` or `Chandra Kanth`).
  2. **`blockedBy` / Dependencies:** Check the status of every blocking ticket.
* **Stop if blocked:** If **any** prerequisite ticket is not **`Done`** (and merged into `main`), **do NOT start the ticket**. Explain which prerequisite ticket(s) must finish first, and recommend the next unblocked ticket for that person.
* **Move status cleanly:** Only move a ticket to **`In Progress`** once all prerequisites are `Done` and you have pulled the latest `main`.

### Execution Order & Prerequisites Map
* **Milestone 1 (First Routine + Planted Bug):**
  * **Wave 1 (Ready now):** `AMO-1` `[Chandrakanth]`, `AMO-2` `[Nikhil]`
  * **Wave 1b:** `AMO-3` `[Chandrakanth]` *(needs `AMO-1`)*
  * **Wave 2:** `AMO-4` `[Nikhil]`, `AMO-5` `[Chandrakanth]`, `AMO-6` `[Nikhil]` *(all need `AMO-2`)*
  * **Wave 3:** `AMO-7` `[Chandrakanth]` *(needs `AMO-3, AMO-4, AMO-5, AMO-6`)* → `AMO-8` `[Chandrakanth]` *(needs `AMO-5, AMO-7`)* & `AMO-9` `[Nikhil]` *(needs `AMO-4, AMO-7`)*
* **Milestone 2 (Full 7-Step Workflow & Fortran):**
  * `AMO-13` `[Nikhil]` *(needs `AMO-7`)*
  * `AMO-14` `[Chandrakanth]` *(needs `AMO-6, AMO-7`)*
  * `AMO-15` `[Chandrakanth]` *(needs `AMO-7, AMO-14`)*
  * `AMO-16` `[Nikhil]` *(needs `AMO-1, AMO-8`)*
  * `AMO-23` `[Nikhil]` *(needs `AMO-13, AMO-14`)*
  * `AMO-17` `[Chandrakanth]` *(needs `AMO-14, AMO-16`)*
* **Milestone 3 (Easy Setup, Benchmarks & `nsCouette` Gate):**
  * `AMO-18` `[Nikhil]` *(needs `AMO-5, AMO-16`)*
  * `AMO-19` `[Chandrakanth]` *(needs `AMO-4, AMO-13, AMO-14`)*
  * `AMO-20` `[Chandrakanth]` *(needs `AMO-16, AMO-17, AMO-18`)*
  * `AMO-21` `[Nikhil]` *(needs `AMO-9, AMO-18, AMO-19`)*
  * `AMO-22` `[Nikhil]` **`nsCouette` Pilot Gate** *(needs `AMO-18, AMO-19, AMO-20, AMO-23`)*
* **Milestone 3.5 (MME — Local Kanban & Manager Agent):**
  * `AMO-24` `[Chandrakanth]` *(needs `AMO-13, AMO-23`)*
  * `AMO-25` `[Nikhil]` *(needs `AMO-14, AMO-24`)* & `AMO-26` `[Chandrakanth]` *(needs `AMO-24`)*
  * `AMO-27` `[Nikhil]` *(needs `AMO-16, AMO-21, AMO-25, AMO-26`)*
* **Milestone 4 (Custom MCP Server — `[Nikhil]`):**
  * `AMO-10` *(needs `AMO-6, AMO-9`)* → `AMO-11` *(needs `AMO-10`)*
* **Milestone 5 (Portfolio Docs Hosting):**
  * `AMO-12` `[Nikhil]` *(needs `AMO-9` + portfolio repo)*
  * `AMO-28` `[Chandrakanth]` *(needs `AMO-9`)*

---

## 1. Change Branches for Every Ticket (One Ticket, One Branch, One PR)
* Every task maps to a Linear ticket (`AMO-<number>`, e.g., `AMO-11`).
* **Never commit directly to `main`** unless the user explicitly tells you to.
* **Always change branches before editing files:** Check your current branch (`git branch --show-current`). Before starting a new ticket, switch to `main`, pull latest changes, and create/checkout a new branch with `AMO-<number>` in the branch name.
* **Rebase existing branches instead of deleting them:** If a branch for the ticket already exists, keep your work and rebase it onto the latest `main` (`git checkout <branch>`, then `git rebase main`). Only delete a branch *after* its PR is merged.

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
