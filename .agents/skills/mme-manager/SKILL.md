---
name: mme-manager
description: Orchestrate the local MME Kanban board and specialist subagents with interactive human-in-the-loop approval gates.
---

# Skill: MME Manager

> **Used by:** `Manager` role (`.agents/roles/manager.md`)  
> **Workflow:** `.agents/workflows/modernize-codebase.md`  
> **Always-on laws:** `AGENTS.md`

## 1. Pre-Flight & Pending Work Check
1. Locate and validate the target project's `connector.yaml`:
   ```bash
   python tools/check_connector.py <path/to/connector.yaml>
   ```
2. Check for any unfinished sibling boards before starting new work:
   ```bash
   python tools/mme_board.py list-pending --work-root work
   ```
3. Confirm `project.license_confirmed` and `project.ai_sharing_allowed` are both `true`. If not, **stop** and ask the engineer.

## 2. Trigger Mapping & Knowledge Extraction
1. Delegate codebase mapping to **`Mapper`** (`.agents/roles/mapper.md` + `.agents/skills/map-codebase/SKILL.md`) to produce `dep_graph.json`.
2. Delegate science, I/O, and risk extraction to **`Extractor`** (`.agents/roles/extractor.md` + `.agents/skills/extract-knowledge/SKILL.md`) to produce `knowledge.json`.
3. If `knowledge.json` has unanswered `open_questions` or unconfirmed routines (`human_confirmed: false`):
   * Do **not** dump raw walls of text in chat.
   * Present concise **interactive multiple-choice prompts with recommended options first** (`ask_question` in Antigravity or structured Q&A), or direct the engineer to answer them in the local MME Kanban UI.
   * Never answer `open_questions` or set `human_confirmed: true` yourself.

## 3. Generate MME Board & Run the Human-Approval Gate
1. Generate and validate `board.json`:
   ```bash
   python tools/mme_board.py generate --connector <connector.yaml> --dep-graph <dep_graph.json> --knowledge <knowledge.json>
   python tools/mme_board.py validate --board <board.json>
   ```
2. Launch the local MME Kanban UI for human review and approval:
   ```bash
   python tools/mme_server.py <work_dir>
   ```
3. Notify the engineer of the `http://127.0.0.1:<port>` URL and which tickets are in `Needs User Review`.
4. Listen for approval (`approved_by_human == true`) on the next bottom-up ticket without self-approving:
   ```bash
   python tools/mme_board.py wait-approved <ticket_id> --board <board.json> --timeout 300
   ```
   Never run `tools/mme_board.py approve` unless the engineer explicitly instructs you to approve a specific ticket.

## 4. Dispatch Only Approved Tickets to Specialist Subagents
1. Before delegating any ticket, verify the gate passes:
   ```bash
   python tools/mme_board.py check-approved <ticket_id> --board <board.json>
   ```
2. Transition the ticket to `In Progress`:
   ```bash
   python tools/mme_board.py move <ticket_id> --status "In Progress" --board <board.json>
   ```
3. Spawn the appropriate built-in subagent role from `.agents/roles/` (never custom LLM API wrappers):
   * `porter` (`.agents/roles/porter.md` + `.agents/skills/port-routine/SKILL.md`) for routine conversion.
   * `structurer` (`.agents/roles/structurer.md` + `.agents/skills/structure-mirror/SKILL.md`) for zero-behavior-change folder/module mirroring.
   * `verifier` (`.agents/roles/verifier.md` + `.agents/skills/verify-and-benchmark/SKILL.md`) for strict `PASS`/`FAIL` verification and speed benchmarking.
   * `optimizer` (`.agents/roles/optimizer.md`) only after `Verifier` confirms `PASS`.
4. Mark a ticket `Verified` only after `Verifier` reports `PASS` with zero `NaN`/`Inf`/crashes/timeouts, then move to the next unblocked `Approved` ticket.
5. **Final & Post-Run Benchmark Summary:** After each verification/optimization run and once all tickets complete, display the **Legacy vs. Modernized Benchmark & Accuracy Summary** directly to the HPC engineer (`Legacy Avg (s)`, `Modernized Avg (s)`, `Speedup`, `Max Abs Error`, and **`Max / Mean % Error` in the modernized code** — plus exact failing `% error` / runtime diagnostics if any error occurred), and remind them it is also visible in `work/<project>/progress.md` and the local MME UI (`benchmark_report.json`).

## 5. Proactive Upstream Contribution Check
1. After a verified `FAIL` → fix → `PASS` cycle or a completed `reusable_auto_pr` entry in `tool_requests.json`, proactively stage a clean PR preview with `python tools/contribute_pr.py --dry-run --json` even if the engineer did not manually request PR creation.
2. Ask the engineer via one concise **interactive multiple-choice confirmation** (`Open draft PR now (Recommended)` / `Save local draft bundle only` / `Skip`) showing the exact sanitized files, and only run `tools/contribute_pr.py --create-pr --human-confirmed` after explicit confirmation.
