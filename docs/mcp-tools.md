# MCP Tools Reference

> **Roadmap Status:** Planned in Milestone 4 (`AMO-10`, `AMO-11`, `AMO-32`). Core workflows, roles, skills, and local verification tools already run directly inside this repository today.

The **AMOHC MCP Server** (*Model Context Protocol*) distributes reviewed, versioned AMOHC workflows, roles, skills, templates, documentation, and sanitized **Lesson Cards** to AI coding tools (**Google Antigravity**, **Claude Code**) working in external lab repositories.

---

## 1. Strict Privacy & Security Boundary

HPC laboratories often work with export-controlled, unpublished, or proprietary solver code. The AMOHC MCP Server is designed around a hard boundary:

- **Strictly Read-Only:** Serves only public, reviewed AMOHC framework assets from versioned releases.
- **Zero Lab Code Accepted:** Never accepts lab source files, golden outputs, or runtime data; never executes shell commands or compilers.
- **Zero Payload Logging:** Logs only operational metrics (timestamp, tool name, status code, latency)—never request arguments or user data.
- **Hardened Public Guardrails (`AMO-11`):** Per-IP rate limiting, strict input-parameter size caps, semantic versioning, cost-capped serverless hosting (`$0/month` free tier target), and auth-ready middleware so login/API keys can be enabled later without breaking clients.

---

## 2. Two Transport Modes (Online & Air-Gapped Clusters)

The same server implementation supports two deployment modes:

1. **Remote HTTP Mode (Default Online):**
   - Planned endpoint: `https://mcp.nikhilchakravarthy.me` (configurable via `AMOHC_MCP_URL` so any institution can self-host its own internal server).
   - Public read-only access with zero setup required in individual lab repositories.
2. **Local `stdio` Mode (Air-Gapped HPC Clusters):**
   - Runs locally straight from an offline clone of `AMOHC_Platform` for supercomputing environments with no external internet access.

---

## 3. Planned Read-Only MCP Tools (`AMO-10` & `AMO-32`)

| Tool Name | Arguments | Returns |
| :--- | :--- | :--- |
| `get_version` | *(none)* | Current AMOHC framework, schema, and knowledge-base version |
| `get_workflow` | `name` (e.g., `"modernize-codebase"`) | Reviewed end-to-end workflow definition from `.agents/workflows/` |
| `list_roles` | *(none)* | Available specialist role names and summaries from `.agents/roles/` |
| `get_role` | `name` (e.g., `"porter"`, `"verifier"`) | Full role card including permissions and forbidden paths |
| `list_skills` | *(none)* | Available reusable skill names and descriptions from `.agents/skills/` |
| `get_skill` | `name` (e.g., `"port-routine"`) | Full step-by-step `SKILL.md` playbook |
| `get_connector_template` | `profile` (e.g., `"default"`, `"mpi"`) | Commented `connector.yaml` and `progress_template.md` starter templates |
| `list_docs` | *(none)* | Slugs and titles of AMOHC documentation pages |
| `get_doc` | `slug` (e.g., `"verification"`) | Markdown content of the requested documentation guide |
| `search_lessons` | `language`, `topic`, `limit` | Matching sanitized **Lesson Cards** from AMOHC's Self-Evolving Central Brain (`AMO-32`) |
| `get_lesson` | `id` | Full reviewed Lesson Card (`symptom`, `root_cause`, `rule`, `regression_check`) |
