"""Public deployment guardrails for AMOHC MCP server: rate limits, input caps, safe logging, and auth hook."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

MAX_PARAM_LENGTH = 128
MAX_PARAMS_COUNT = 8
DEFAULT_RATE_LIMIT = 60
DEFAULT_RATE_WINDOW_SECONDS = 60.0

audit_logger = logging.getLogger("amohc.mcp.audit")


class InputCapError(ValueError):
    """Raised when tool arguments exceed allowed size or complexity caps."""


class RateLimiter:
    """Thread-safe per-IP sliding-window rate limiter."""

    def __init__(
        self,
        max_requests: int = DEFAULT_RATE_LIMIT,
        window_seconds: float = DEFAULT_RATE_WINDOW_SECONDS,
    ) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, client_ip: str, now: float | None = None) -> tuple[bool, int]:
        """Record a hit for client_ip; return (allowed, retry_after_seconds)."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        key = client_ip or "unknown"

        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (ts - bucket[0])) + 1)
                return False, retry_after
            bucket.append(ts)
            return True, 0


def validate_tool_arguments(arguments: Any) -> None:
    """Enforce strict size and scalar-only caps on MCP tool arguments."""
    if not isinstance(arguments, dict):
        raise InputCapError("Tool `arguments` must be a JSON object.")
    if len(arguments) > MAX_PARAMS_COUNT:
        raise InputCapError(f"Too many arguments (max {MAX_PARAMS_COUNT}).")

    for key, val in arguments.items():
        if not isinstance(key, str) or len(key) > MAX_PARAM_LENGTH:
            raise InputCapError(f"Argument name exceeds max length ({MAX_PARAM_LENGTH}).")
        if isinstance(val, (dict, list)):
            raise InputCapError(f"Argument `{key}` must be a scalar value, not a nested object/list.")
        if isinstance(val, str) and len(val) > MAX_PARAM_LENGTH:
            raise InputCapError(
                f"Argument `{key}` exceeds max length ({len(val)} > {MAX_PARAM_LENGTH})."
            )


def authenticate_request(authorization_header: str | None) -> tuple[bool, str | None]:
    """Optional Bearer-token auth hook controlled by AMOHC_MCP_API_KEY env var.

    When AMOHC_MCP_API_KEY is unset/empty, public read-only access is allowed.
    When set, requests must present a matching `Authorization: Bearer <token>` header.
    """
    expected = os.environ.get("AMOHC_MCP_API_KEY", "").strip()
    if not expected:
        return True, None

    if not authorization_header or not authorization_header.startswith("Bearer "):
        return False, "Missing or invalid Authorization Bearer token."
    provided = authorization_header[len("Bearer ") :].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        return False, "Invalid API token."
    return True, None


def hash_client_ip(client_ip: str) -> str:
    """Return a short one-way hash prefix so logs never store raw client IPs."""
    return hashlib.sha256((client_ip or "unknown").encode("utf-8")).hexdigest()[:12]


def emit_audit_log(
    *,
    method: str,
    path: str,
    status: int,
    latency_ms: float,
    client_ip: str,
    tool_name: str | None = None,
) -> dict[str, Any]:
    """Emit a structured JSON audit record without request payloads, arguments, or tokens."""
    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "method": method,
        "path": path,
        "tool": tool_name,
        "status": status,
        "latency_ms": round(latency_ms, 2),
        "client_hash": hash_client_ip(client_ip),
    }
    audit_logger.info(json.dumps(record, sort_keys=True))
    return record
