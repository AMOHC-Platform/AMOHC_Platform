# Overview

**AMOHC** (*Agentic Modernization of High-Performance Computing*) is an open-source harness and workflow framework for converting legacy scientific and HPC codebases (`Fortran`, `C`, `C++`, or mixed `MPI` / `OpenMP` / `GPU` codes) into modern target languages step by step—**without changing the science**.

Instead of asking an AI model to rewrite a multi-file solver in one shot (which leads to silent math drift, broken boundary conditions, and untraceable bugs), AMOHC wraps AI coding editors such as **Google Antigravity** and **Claude Code** in deterministic rules, specialist roles, reusable skills, and strict numerical verification.

---

## Core Design Principles

1. **AI Editors Do the Reasoning; Scripts Enforce the Facts**
   AMOHC does not build custom LLM API wrappers or proprietary model adapters. Your existing AI coding tool reads `.agents/` instructions, while deterministic Python tools (`tools/check_connector.py`, `tools/verify.py`, `tools/sandbox_run.py`) enforce configuration checks, numerical tolerances, and runtime benchmarks.
2. **Legacy Code Is Strictly Read-Only**
   Original files inside `project.legacy_path` are never modified, formatted, or deleted. When running in container sandbox mode (`--sandbox` with Docker or Podman), `project.legacy_path` is mounted `:ro` (read-only) with `--network=none`.
3. **Codebase Adapters Isolate Project Quirks**
   Every codebase plugs in through a small `connectors/<project>/connector.yaml` file holding its paths, build/run commands, and human-approved tolerances (`atol`, `rtol`). Global rules and skills stay 100% codebase-agnostic.
4. **Humans Stay in Charge of Science, Licenses, and Tolerances**
   - Software licenses and AI-sharing permissions must be confirmed (`true`) before onboarding external code.
   - Agents must stop and ask the engineer whenever equations, units, or edge cases are ambiguous.
   - Only human engineers approve tolerances (`atol`, `rtol`) and conversion tasks (`Human Approved: yes` / MME Kanban approval).
5. **Hard to Cheat**
   - Any crash, non-zero exit code, `NaN`, `Inf`, missing output, timeout, or skipped check is an immediate `FAIL`.
   - Every benchmark includes a **planted-bug** fixture that must trigger `FAIL` in GitHub Actions CI.
   - `.github/CODEOWNERS` protects `tools/verify.py`, `tools/sandbox_run.py`, `AGENTS.md`, connector configs, and golden outputs behind peer review.
6. **Lab Code Never Leaves Your Machine**
   All code reading, compilation, execution, and MME Kanban review happen locally. Only sanitized, reviewed **Lesson Cards** and shared skills/templates are served online via the read-only AMOHC MCP Server.

---

## Documentation Map

| Section | What It Covers |
| :--- | :--- |
| **Overview** (`docs/overview.md`) | Goals, safety principles, and capability summary |
| **Quickstart** (`docs/quickstart.md`) | End-to-end walkthrough on the MIT-licensed `heat1d_c` benchmark (`PASS` + planted-bug `FAIL`) |
| **Adapter Setup** (`docs/adapter-setup.md`) | How to configure and validate `connectors/<project>/connector.yaml` and `progress.md` |
| **Workflow** (`docs/workflow.md`) | The 7-step modernization flow, `.agents/` layers (`rules`, `workflows`, `roles`, `skills`), and MME gates |
| **Verification** (`docs/verification.md`) | `atol`/`rtol` math checks, `NaN`/`Inf` guards, speed benchmarking, Docker/WSL sandboxes, and CI locks |
| **MCP Tools** (`docs/mcp-tools.md`) | Read-only online (`mcp.nikhilchakravarthy.me`) and offline (`stdio`) MCP server design & tool reference |
| **Architecture** (`docs/architecture.md`) | Local vs. online boundaries, MME Kanban app, extensible tool harness, and self-evolving central brain |
| **Changelog** (`CHANGELOG.md`) | Versioned release history starting with `v0.1.0` |
