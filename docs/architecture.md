# Architecture

AMOHC is designed as a **lightweight, codebase-agnostic, self-evolving harness** around modern AI coding editors—keeping private lab code 100% local while compounding shared engineering knowledge online.

---

## 1. Three-Zone System Architecture

```mermaid
flowchart LR
    subgraph Start["1. Engineer & Legacy Repo"]
        Eng["HPC Engineer + AI Editor\n(Antigravity / Claude Code)"]
        Leg["Legacy Codebase (Read-Only)\nFortran / C / C++ / MPI / GPU"]
        Conn["connector.yaml\n+ Golden Baseline"]
        Eng --> Conn
        Leg --> Conn
    end

    subgraph Lab["2. Lab Machine (100% Private — Code Never Leaves)"]
        Map["Mapper & Extractor\ndep_graph.json + knowledge.json"]
        MME["Local MME Kanban App\nEngineer Reviews & Approves"]
        Agents["Manager + Specialist Roles\nPorter -> Verifier -> Optimizer"]
        Sandbox["Deterministic Tools & Sandbox\ncheck_connector / verify / Docker / WSL"]
        Conn --> Map --> MME --> Agents --> Sandbox
    end

    subgraph Cloud["3. Online Ecosystem (Zero Lab Code)"]
        Filter["Privacy Filter\ncheck_lesson.py -> PR Review"]
        Brain["Self-Evolving Central Brain\nReviewed Skills, Tools & Lesson Cards"]
        MCP["AMOHC MCP Server\namohcmcp.vercel.app | stdio"]
        Docs["Auto-Synced Docs\nnikhilchakravarthy.me/amohc"]
        Sandbox -. "Sanitized Lesson / Missing-Tool Auto-PR" .-> Filter --> Brain
        Brain --> MCP
        Brain --> Docs
    end

    MCP -- "Feeds Skills, Templates & Lessons" --> Eng
```

---

## 2. Key Architectural Pillars

### A. Four-Layer `.agents/` Separation (`AMO-33`, `AMO-14`)
Rather than dumping monolithic prompts into one file, AMOHC splits agent guidance into:
- **Rules (`AGENTS.md`, `.agents/rules/`):** Always-on safety and anti-cheat laws.
- **Workflows (`.agents/workflows/`):** End-to-end stage ordering and gate definitions.
- **Roles (`.agents/roles/`):** Explicit ownership and read/write boundaries (`Manager`, `Mapper`, `Extractor`, `Porter`, `Structurer`, `Verifier`, `Optimizer`).
- **Skills (`.agents/skills/`):** Modular `SKILL.md` how-to playbooks loaded on demand.

### B. Host-Independent Sandbox Execution (`AMO-34`)
`tools/sandbox_run.py` abstracts execution across **Docker**, **Podman**, and the **Windows WSL 2 bridge**, giving AI agents a reproducible Linux `gcc` + `gfortran` + Python environment. Container runs enforce `--network=none`, non-root execution, timeout cleanup, and `:ro` mounts over `project.legacy_path`.

### C. Local Migration Management Environment — MME (`AMO-24`–`AMO-27`)
For multi-file HPC solvers (such as `nsCouette`), MME spins up a `127.0.0.1` Kanban board (`board.json` + `knowledge.json`). Engineers review extracted equations and line citations, answer open questions, and click **Approve** (`approved_by_human: true`). `Porter` refuses to convert unapproved tickets.

### D. Extensible Plug-In Tool Harness (`AMO-29`, `AMO-30`)
Because real HPC repos use diverse formats and schedulers (`HDF5`, `NetCDF`, `CMake`, `Slurm`), AMOHC separates:
- **Adapter-local tools (`connectors/<project>/tools/`):** One-repo output extractors or run wrappers hooked into `connector.yaml`.
- **Core harness tools (`tools/` + `tools/registry.yaml`):** Reusable CLI tools following `tools/_template.py` (standard exit codes `0`/`1`/`2`, `--json`, timeout & `NaN` safety). When an engineer approves a missing reusable tool in MME, `create-tool` scaffolds it with tests and opens an **automatic Pull Request**.

### E. Self-Evolving Central Brain & Docs Sync (`AMO-23`, `AMO-28`, `AMO-31`, `AMO-32`)
- **Private vs. Shared Memory:** Project-specific context stays local in `knowledge/`. Universal lessons distilled from real `FAIL` → fix → `PASS` cycles are stripped of local paths/code by `tools/check_lesson.py`, reviewed via PR into `knowledge_base/lessons/` (indexed in `knowledge_base/index.json`), and served globally via the **AMOHC MCP Server** (`search_lessons`, `get_lesson` over `https://amohcmcp.vercel.app` or offline `stdio`). Because only reviewed lessons merged on `main` are indexed and served, the Git repository acts as the version-controlled brain while MCP provides live read-only distribution.
- **Portfolio Docs Sync (`AMO-28`):** Documentation lives in `docs/*.md` and `CHANGELOG.md` inside `AMOHC_Platform`. `.github/workflows/sync-portfolio-docs.yml` triggers `POST https://nikhilchakravarthy.me/api/amohc/sync` on `main` merges to `docs/**` or `CHANGELOG.md` (and via `workflow_dispatch`) using the GitHub Actions secret `AMOHC_SYNC_SECRET` matching Vercel (skipping cleanly if unset while the 5-minute ISR refresh remains active).
