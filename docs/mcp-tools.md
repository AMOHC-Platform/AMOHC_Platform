# MCP Tools Reference

> **Status:** Read-only server (`AMO-10`) and public guardrails (`AMO-11`) are **Ready** in `mcp_server/`. Vercel deployment (`AMO-39`) and Lesson Card tools (`AMO-32`) are next in Milestone 4.

The **AMOHC MCP Server** (*Model Context Protocol*) distributes reviewed, versioned AMOHC workflows, roles, skills, templates, documentation, and sanitized **Lesson Cards** to AI coding tools (**Google Antigravity**, **Claude Code**) working in external lab repositories.

---

## 1. Strict Privacy & Security Boundary

HPC laboratories often work with export-controlled, unpublished, or proprietary solver code. The AMOHC MCP Server is designed around a hard boundary:

- **Strictly Read-Only:** Serves only public, reviewed AMOHC framework assets from versioned releases.
- **Zero Lab Code Accepted:** Never accepts lab source files, golden outputs, or runtime data; never executes shell commands or compilers.
- **Zero Payload Logging:** Logs only operational metadata (`timestamp`, `method`, `path`, `tool`, `status`, `latency_ms`, one-way `client_hash`)—never request arguments, raw IPs, tokens, or user data.
- **Public Guardrails (`AMO-11` Ready):**
  - Per-IP sliding-window rate limiting (`HTTP 429` + `Retry-After`), configurable via `AMOHC_MCP_RATE_LIMIT` (default `60`) and `AMOHC_MCP_RATE_WINDOW` (default `60` seconds).
  - Strict input caps (`MAX_PARAM_LENGTH = 128`, `MAX_PARAMS_COUNT = 8`, scalar-only arguments, `HTTP 400` on oversized/nested inputs, `HTTP 413` above `64 KB` body).
  - Auth-ready middleware hook: public by default, or set `AMOHC_MCP_API_KEY` in hosting env vars to require `Authorization: Bearer <token>` (`HTTP 401` on mismatch)—zero secrets in Git.
  - Cost-capped serverless hosting (`$0/month` Vercel Hobby tier spend cap, wired in `AMO-39`).

---

## 2. Two Transport Modes (Online & Air-Gapped Clusters)

The same server implementation supports two deployment modes:

1. **Remote / Local HTTP Mode:**
   - Planned public endpoint: `https://mcp.nikhilchakravarthy.me` (configurable via `AMOHC_MCP_URL` so any institution can self-host its own internal server).
   - Run locally over HTTP:
     ```bash
     python mcp_server/server.py --transport http --host 127.0.0.1 --port 8765
     ```
2. **Local `stdio` Mode (Air-Gapped HPC Clusters):**
   - Runs locally straight from an offline clone of `AMOHC_Platform` for supercomputing environments with no external internet access:
     ```bash
     python mcp_server/server.py --transport stdio
     ```

---

## 3. Read-Only MCP Tools (`AMO-10` Ready, `AMO-32` Planned)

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

---

## 4. Vercel Serverless Deployment & Client Connection (`AMO-39`)

The repository includes a zero-secret Vercel Python configuration so AMOHC's read-only MCP endpoint runs serverless on Vercel's `$0/month` Hobby tier (with spend caps enabled):

* **Entrypoint:** `api/mcp.py` exposes Vercel's `handler` subclassing `AMOHCMCPHttpHandler` (with fallback per-instance `RateLimiter`, `AMOHC_MCP_API_KEY` hook, `64 KB` body cap, and payload-free audit logs).
* **Routing & Bundle:** `vercel.json` rewrites `/`, `/health`, and `/mcp` to `/api/mcp` and bundles `mcp_server/**`, `.agents/**`, `connectors/_template/**`, `docs/**`, `knowledge_base/**`, and `CHANGELOG.md`.
* **Runtime Dependencies:** Root `requirements.txt` installs only lightweight `pyyaml>=6.0`.
* **Self-Hosting Override:** Set `AMOHC_MCP_URL` in environment variables to advertise your team's Vercel URL or internal lab URL without code edits.

### Smoke-Test Commands
```bash
curl -fsS "${AMOHC_MCP_URL:-https://mcp.nikhilchakravarthy.me}/health"
curl -fsS -X POST "${AMOHC_MCP_URL:-https://mcp.nikhilchakravarthy.me}/mcp" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

### Connecting AI Coding Clients (Remote HTTP & Air-Gapped `stdio`)

**Google Antigravity / Claude Code (`.mcp.json` / MCP config — Remote HTTP):**
```json
{
  "mcpServers": {
    "amohc": {
      "type": "http",
      "url": "https://mcp.nikhilchakravarthy.me/mcp"
    }
  }
}
```
*(Replace the URL with your own `AMOHC_MCP_URL` + `/mcp` if deployed to your own Vercel project or internal lab host. Add `"headers": { "Authorization": "Bearer <token>" }` only if `AMOHC_MCP_API_KEY` is enabled on the server.)*

**Claude Code CLI Quick Add:**
```bash
claude mcp add --transport http amohc https://mcp.nikhilchakravarthy.me/mcp
```

**Air-Gapped HPC Cluster (`stdio` fallback):**
```json
{
  "mcpServers": {
    "amohc-local": {
      "command": "python",
      "args": ["mcp_server/server.py", "--transport", "stdio"]
    }
  }
}
```
