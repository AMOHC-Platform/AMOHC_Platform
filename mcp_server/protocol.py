"""MCP JSON-RPC 2.0 protocol dispatcher for strictly read-only AMOHC tools."""

from __future__ import annotations

import json
from typing import Any, Callable

from mcp_server import FRAMEWORK_VERSION, SERVER_NAME, content
from mcp_server.guardrails import InputCapError, validate_tool_arguments

MCP_PROTOCOL_VERSION = "2024-11-05"

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_version",
        "description": "Return current AMOHC framework, schema, and knowledge-base versions.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "list_skills",
        "description": "List available reviewed AMOHC skills from .agents/skills/.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_skill",
        "description": "Fetch the full SKILL.md playbook for a named AMOHC skill.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Skill name (e.g., port-routine)."}
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_roles",
        "description": "List available reviewed specialist agent roles from .agents/roles/.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_role",
        "description": "Fetch the full role card (mission, permissions, boundaries) for a named role.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Role name (e.g., porter, verifier, manager)."}
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_workflow",
        "description": "Fetch a reviewed end-to-end workflow definition from .agents/workflows/.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Workflow name (defaults to modernize-codebase).",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_connector_template",
        "description": "Fetch starter connector.yaml and progress_template.md templates.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {
                    "type": "string",
                    "enum": ["default", "mpi"],
                    "description": "Template profile ('default' or 'mpi').",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "list_docs",
        "description": "List slugs and titles of reviewed AMOHC documentation pages.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_doc",
        "description": "Fetch markdown content for a reviewed documentation page or changelog.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Documentation slug (e.g., verification, changelog)."}
            },
            "required": ["slug"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_lessons",
        "description": "Search reviewed Lesson Cards from AMOHC's Central Brain by language and/or topic.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "language": {"type": "string", "description": "Optional language filter (e.g., fortran, c, python)."},
                "topic": {"type": "string", "description": "Optional keyword/topic substring filter."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25, "description": "Max results (default 10)."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_lesson",
        "description": "Fetch a full reviewed Lesson Card (symptom, root_cause, rule, regression_check) by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Lesson Card ID (e.g., fortran-one-based-column-major)."}
            },
            "required": ["id"],
            "additionalProperties": False,
        },
    },
]

_TOOL_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "get_version": lambda args: _call_no_args(args, content.get_version),
    "list_skills": lambda args: _call_no_args(args, content.list_skills),
    "get_skill": lambda args: _call_one_required(args, "name", content.get_skill),
    "list_roles": lambda args: _call_no_args(args, content.list_roles),
    "get_role": lambda args: _call_one_required(args, "name", content.get_role),
    "get_workflow": lambda args: _call_one_optional(args, "name", "modernize-codebase", content.get_workflow),
    "get_connector_template": lambda args: _call_one_optional(
        args, "profile", "default", content.get_connector_template
    ),
    "list_docs": lambda args: _call_no_args(args, content.list_docs),
    "get_doc": lambda args: _call_one_required(args, "slug", content.get_doc),
    "search_lessons": lambda args: _call_search_lessons(args),
    "get_lesson": lambda args: _call_one_required(args, "id", content.get_lesson),
}


def _call_search_lessons(args: dict[str, Any]) -> dict[str, Any]:
    unexpected = set(args.keys()) - {"language", "topic", "limit"}
    if unexpected:
        raise ValueError(f"Unexpected argument(s): {', '.join(sorted(unexpected))}")
    return content.search_lessons(
        language=args.get("language"),
        topic=args.get("topic"),
        limit=args.get("limit", content.DEFAULT_LESSON_SEARCH_LIMIT),
    )


def _call_no_args(args: dict[str, Any], fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    if args:
        unexpected = ", ".join(sorted(args.keys()))
        raise ValueError(f"Unexpected argument(s): {unexpected}")
    return fn()


def _call_one_required(
    args: dict[str, Any], key: str, fn: Callable[[str], dict[str, Any]]
) -> dict[str, Any]:
    unexpected = set(args.keys()) - {key}
    if unexpected:
        raise ValueError(f"Unexpected argument(s): {', '.join(sorted(unexpected))}")
    if key not in args:
        raise ValueError(f"Missing required argument: `{key}`")
    return fn(args[key])


def _call_one_optional(
    args: dict[str, Any], key: str, default: str, fn: Callable[[str], dict[str, Any]]
) -> dict[str, Any]:
    unexpected = set(args.keys()) - {key}
    if unexpected:
        raise ValueError(f"Unexpected argument(s): {', '.join(sorted(unexpected))}")
    value = args.get(key, default)
    return fn(value)


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_jsonrpc_request(payload: Any) -> dict[str, Any] | None:
    """Handle one MCP JSON-RPC 2.0 request or notification."""
    if not isinstance(payload, dict):
        return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object.")
    if payload.get("jsonrpc") != "2.0":
        return _jsonrpc_error(payload.get("id"), -32600, "Invalid Request: jsonrpc must be '2.0'.")

    method = payload.get("method")
    req_id = payload.get("id")
    params = payload.get("params")
    if params is None:
        params = {}

    if not isinstance(method, str) or not method:
        return _jsonrpc_error(req_id, -32600, "Invalid Request: method must be a non-empty string.")
    if not isinstance(params, dict):
        return _jsonrpc_error(req_id, -32602, "Invalid params: expected JSON object.")

    # Notifications have no id and expect no JSON-RPC response.
    if method == "notifications/initialized":
        return None if req_id is None else _jsonrpc_result(req_id, {})

    if req_id is None and method.startswith("notifications/"):
        return None

    if method == "initialize":
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": FRAMEWORK_VERSION,
                },
            },
        )

    if method == "ping":
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(tool_name, str) or tool_name not in _TOOL_HANDLERS:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name!r}")
        if arguments is None:
            arguments = {}
        try:
            validate_tool_arguments(arguments)
        except InputCapError as exc:
            return _jsonrpc_error(req_id, -32602, str(exc))
        try:
            data = _TOOL_HANDLERS[tool_name](arguments)
        except (ValueError, FileNotFoundError) as exc:
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            )
        return _jsonrpc_result(
            req_id,
            {
                "content": [{"type": "text", "text": json.dumps(data, indent=2)}],
                "isError": False,
            },
        )

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")
