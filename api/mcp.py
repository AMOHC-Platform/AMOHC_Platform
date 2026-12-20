"""Vercel Python serverless entrypoint for AMOHC's read-only MCP HTTP server."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp_server.server import AMOHCMCPHttpHandler  # noqa: E402


class handler(AMOHCMCPHttpHandler):
    """Vercel serverless HTTP handler exposing GET /health, GET /, and POST /mcp."""
