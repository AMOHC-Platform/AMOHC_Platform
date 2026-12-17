# AMOHC Platform

An agentic workflow workspace for converting legacy high-performance computing (HPC) codebases into modern code while keeping math, behavior, and results verified step by step.

Designed to be used inside agentic tools such as Google Antigravity or Claude Code, where the tool handles model execution and agents follow structured rules, skills, and verification scripts.

## How AMOHC Works (System Design)

![AMOHC End-State System Design](docs/assets/amohc-system-design.jpg)

1. **Auto-Connect (`Start`):** An HPC engineer opens Antigravity or Claude Code on any legacy repo (`Fortran / C / C++ / MPI / GPU / Slurm`), confirms the license, captures a **Golden Baseline**, and plugs in custom lab tools if needed via the **Extensible Tool Harness**.
2. **Understand Before Coding (`Lab Machine`):** AMOHC builds the dependency graph, extracts science and exact source line citations into a private Knowledge Base.
3. **Human Gate (`Local MME Kanban App`):** Extracted context and conversion tickets appear on a local Kanban board—agents work **only** after the engineer reviews and clicks **APPROVE**.
4. **Manager + Specialist Agents (`Lab Machine`):** The **Manager** dispatches approved tickets to **Porter** (1 routine at a time), **Verifier** (`atol`/`rtol`, `NaN`/Crash/Timeout = `FAIL`, runtime speedup), and **Optimizer** (*only* after `PASS`), protected by planted-bug benchmarks and CI locks.
5. **Privacy Filter → Central Evolving Brain (`Online`):** Sanitized Lesson Cards (with zero lab code) go through PR review into the shared brain so AMOHC learns from every project.
6. **MCP Server & Auto-Synced Docs (`Online`):** The read-only **AMOHC MCP Server** (`mcp.nikhilchakravarthy.me` or offline `stdio`) feeds reviewed skills, templates, and past lessons back into any AI editor, while `nikhilchakravarthy.me/amohc` stays auto-synced.

## What We Are Building
Instead of asking an AI to rewrite an entire legacy codebase in one go, we are building a structured environment where AI agents can:
1. Follow shared rules and reusable step-by-step skills.
2. Work on small pieces of legacy code without modifying original sources in place.
3. Run automated checks to verify math, outputs, and behavior against a baseline.
4. Iterate on failures before a human reviews and approves the result.

## Where to Start (Home Base)
Whenever you open this repository, start here and follow the current stage:

- **Current branch:** `main` (`clean-start` is merged into `main`)
- **Current stage:** Stage 1 — Clean slate & pick one small sample program to test

## How We Process Work (One Loop at a Time)
We do not build everything at once. Every cycle follows four simple steps:
1. **Pick one small legacy example** and see how it runs today.
2. **Record its baseline results** so we know what "correct" looks like.
3. **Add rules, skills, and checks**, then let the agent convert that single example and verify it.
4. **Review together**, commit what works, and repeat on the next example.

## Using Your Own Legacy Codebase
Because every legacy codebase and domain is different, do not append codebase-specific notes or rules into global instruction files:
- Keep global rules and reusable skills focused on general workflow safety and verification.
- Keep user- or codebase-specific settings (such as source paths, build/run commands, test inputs, and tolerances) isolated in per-target or local config files.

## Planned Layout (Added Gradually as Needed)
As we complete each step, we will add only what we need next:
- `legacy/` — Original code (kept untouched as reference)
- `modern/` — Newly converted code
- `tests/` — Baseline/reference outputs and test inputs
- `tools/` — Scripts that check math/results or map code
- `AGENTS.md` — Global rules the AI agent must always follow
- `.agents/skills/` — Reusable step-by-step instructions for specific tasks like porting code

## Local Dev Setup
1. **Python test tools (`pytest`):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   .\.venv\Scripts\python.exe -m pytest
   ```
   *(On macOS/Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.)*

2. **C compiler (`gcc` on Windows):**
   ```powershell
   # Option A (WinLibs via winget):
   winget install BrechtSanders.WinLibs.POSIX.UCRT
   # Option B (WSL Ubuntu): wsl sudo apt update && sudo apt install -y gcc
   gcc --version
   ```
   *(If using MSYS2 UCRT64, ensure `C:\msys64\ucrt64\bin` is on your `PATH`.)*
