# Porting Progress & Handoff Tracker

> Copy this file to your project work folder (e.g., `examples/<project>/progress.md` or `work/<project>/progress.md`).
> Keep every routine and source line range tracked until it is `verified` or `retired`.

## Project Overview
- **Project:** `<project.name>`
- **Connector:** `connectors/<project.name>/connector.yaml`
- **Legacy -> Target:** `<legacy_language>` -> `<target_language>`
- **License & AI Sharing Confirmed:** `false` *(must be `true` before porting)*
- **Last Updated:** `<YYYY-MM-DD>`

---

## Routine & Task Board (MME-Compatible)

**Allowed `Agent Role`:** `manager` | `mapper` | `extractor` | `porter` | `structurer` | `verifier` | `optimizer`  
**Allowed `Status`:** `unmapped` -> `understood` -> `needs_review` -> `approved` -> `ported` -> `verified` | `retired`

| Task ID | Routine / Scope | Source File & Lines | Agent Role | Status | Human Approved | Verify & Speed Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `T-01` | `<routine_name>` | `<file>:<L1-L2>` | `porter` | `unmapped` | `no` | `pending` |

---

## Speed Benchmark & Accuracy Log

| Stage | Status | Legacy Avg (s) | Modern Avg (s) | Speedup (`legacy / modern`) | Max Abs Error | Max % Error | Runs | Command / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline | `-` | `-` | `-` | `-` | `-` | `-` | `3` | `python tools/verify.py <connector.yaml>` |

---

## Open Questions & Engineer Decisions
*(Stop and ask the engineer before porting any routine with unanswered questions.)*

- [ ] **Q1 (`<Task ID>`):** `<question about units, boundary condition, or tolerance>` — **Answer:** `pending`

---

## Next Session Handoff
- **Current Task:** `<Task ID>` (`<routine_name>`)
- **Blockers / Waiting On:** `<none or waiting for human approval>`
- **Next Command to Run:** `python tools/verify.py connectors/<project.name>/connector.yaml`
