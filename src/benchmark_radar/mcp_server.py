"""A Model Context Protocol server over the local query contract (issue #1862).

Agents search Benchmark Radar for related work and benchmark selection, and a
broad query such as "coding" returns hundreds of records with their full match
explanations. This server exposes the same three questions the CLI answers
(`search`, `show` as `get_record`, and `related_work`) as MCP tools, with
compact, paginated search results by default, so an agent reads a page of short
results first and opens only the records it needs.

Every tool calls `QueryService`, the single source of truth for local search
(docs/query-surfaces.md): the ranking, filters and paging are the ones the CLI
and HTTP surface return for the same arguments, and the payloads keep their
provenance, coverage window and required citations. The server stays offline
like search does; `benchmark-radar sync` is still the only update path.

It speaks JSON-RPC 2.0 over stdio, one message per line, using only the
standard library, so installing the CLI is enough to run it. Nothing but
protocol messages is written to stdout; logs go to stderr.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable
from typing import IO, Any

from . import __version__
from .query import (
    SEARCH_AXES,
    SEARCH_SCOPES,
    SEARCH_SORTS,
    SEARCH_VIEWS,
    QueryError,
    QueryService,
    error_payload,
)

LOGGER = logging.getLogger(__name__)

SERVER_NAME = "benchmark-radar"
# The newest protocol revision this server implements; a client asking for an
# older revision it also understands gets that one back.
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
# A smaller first page than the CLI's 20: an agent asks for the next page by
# passing `next_offset` back as `offset`.
MCP_DEFAULT_LIMIT = 10

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

_FILTER_PROPERTIES: dict[str, Any] = {
    "has_paper": {"type": "boolean", "description": "Keep records with (or without) a paper."},
    "has_repo": {"type": "boolean", "description": "Keep records with (or without) a repository."},
    "has_dataset": {"type": "boolean", "description": "Keep records with (or without) a dataset."},
    "openness": {"type": "string", "description": "Keep records with this openness value."},
    "modality": {"type": "string", "description": "Keep records with this modality field."},
    "source": {"type": "string", "description": "Keep records from this source."},
    "direction": {
        "type": "string",
        "description": "Keep catalog records in this Library direction.",
    },
    **{
        axis: {
            "type": "string",
            "description": f"Keep catalog records whose {axis} axis has this value (#1815).",
        }
        for axis in SEARCH_AXES
    },
}

TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": "search",
        "title": "Search benchmarks",
        "description": (
            "Search the local Benchmark Radar catalog (and optionally daily discovery "
            "records). Returns one ranked page; compact results carry name, one-line "
            "description, year, link and score count. Pass next_offset back as offset "
            "for the next page, and call get_record with a catalog result's key for the "
            "full record. Discovery (radar:) results are leads, not catalog records: "
            "open their url, or search again with view='full' for their details. A "
            "result is a candidate, not a suitability claim, and an empty result is not "
            "evidence of novelty."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Short search query."},
                "scope": {"type": "string", "enum": list(SEARCH_SCOPES), "default": "catalog"},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 200,
                    "default": MCP_DEFAULT_LIMIT,
                },
                "offset": {"type": "integer", "minimum": 0, "default": 0},
                "view": {"type": "string", "enum": list(SEARCH_VIEWS), "default": "compact"},
                "sort": {"type": "string", "enum": list(SEARCH_SORTS), "default": "impact"},
                **_FILTER_PROPERTIES,
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_record",
        "title": "Get a benchmark record",
        "description": (
            "Return the full record for a catalog key or slug (a search result's key), "
            "as `benchmark-radar show` does. To find a record by name, search first. "
            "Discovery (radar:) keys are refused with wrong_layer; search with "
            "view='full' for those."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"key": {"type": "string", "description": "A catalog key or slug."}},
            "required": ["key"],
            "additionalProperties": False,
        },
    },
    {
        "name": "related_work",
        "title": "Draft a related-work section",
        "description": (
            "Draft a cited related-work section and its BibTeX from topic queries, as "
            "`benchmark-radar related-work` does. Each topic is a short query, or "
            "'Label=query' to name the paragraph it becomes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topics": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "per_topic": {"type": "integer", "minimum": 1, "default": 6},
                "include_partial": {"type": "boolean", "default": False},
                "include_radar": {"type": "boolean", "default": True},
            },
            "required": ["topics"],
            "additionalProperties": False,
        },
    },
)


class _ParamsError(ValueError):
    """Arguments a tool's schema does not accept."""


def _check_arguments(tool: dict[str, Any], arguments: Any) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise _ParamsError("arguments must be an object")
    schema = tool["inputSchema"]
    unknown = sorted(set(arguments) - set(schema["properties"]))
    if unknown:
        raise _ParamsError(f"unknown argument(s): {', '.join(unknown)}")
    missing = [name for name in schema["required"] if name not in arguments]
    if missing:
        raise _ParamsError(f"missing argument(s): {', '.join(missing)}")
    expected = {"string": str, "integer": int, "boolean": bool, "array": list}
    for name, value in arguments.items():
        kind = schema["properties"][name]["type"]
        # bool is an int in Python; an integer argument must not accept true.
        if kind == "integer" and isinstance(value, bool):
            raise _ParamsError(f"{name} must be an integer")
        if not isinstance(value, expected[kind]):
            raise _ParamsError(f"{name} must be {'an' if kind == 'integer' else 'a'} {kind}")
    return arguments


def call_tool(service: QueryService, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Run one tool and return the query payload it produces."""
    if name == "search":
        options = dict(arguments)
        query = options.pop("query")
        options.setdefault("limit", MCP_DEFAULT_LIMIT)
        options.setdefault("view", "compact")
        return service.search(query, **options)
    if name == "get_record":
        return service.show(arguments["key"])
    if name == "related_work":
        topics = arguments["topics"]
        if not all(isinstance(topic, str) for topic in topics):
            raise _ParamsError("topics must be strings")
        return service.related_work(
            topics,
            per_topic=arguments.get("per_topic", 6),
            include_partial=arguments.get("include_partial", False),
            include_radar=arguments.get("include_radar", True),
        )
    raise _ParamsError(f"unknown tool {name!r}")


def _tool_result(payload: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "structuredContent": payload,
        "isError": is_error,
    }


def handle_message(service: QueryService, message: Any) -> dict[str, Any] | None:
    """Answer one JSON-RPC message; notifications get no answer."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, INVALID_REQUEST, "expected a JSON-RPC 2.0 object")
    method = message.get("method")
    request_id = message.get("id")
    is_notification = "id" not in message
    params = message.get("params") or {}
    if not isinstance(method, str):
        return None if is_notification else _error(request_id, INVALID_REQUEST, "no method")
    if is_notification:
        # notifications/initialized, cancellations and the like need no reply.
        return None
    if method == "initialize":
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        return _result(
            request_id,
            {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
                "instructions": (
                    "Search Benchmark Radar's local catalog. Start with `search` (compact, "
                    "paginated), open records with `get_record`, and keep the "
                    "required_citations each payload carries."
                ),
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": list(TOOLS)})
    if method == "tools/call":
        if not isinstance(params, dict):
            return _error(request_id, INVALID_PARAMS, "params must be an object")
        tool = next((tool for tool in TOOLS if tool["name"] == params.get("name")), None)
        if tool is None:
            return _error(request_id, INVALID_PARAMS, f"unknown tool {params.get('name')!r}")
        try:
            arguments = _check_arguments(tool, params.get("arguments") or {})
            payload = call_tool(service, tool["name"], arguments)
        except _ParamsError as error:
            return _error(request_id, INVALID_PARAMS, str(error))
        except QueryError as error:
            # A query the service refuses (bad filter value, missing data) is a
            # tool-level error the agent can read and correct, not a protocol fault.
            return _result(request_id, _tool_result(error_payload(error), is_error=True))
        return _result(request_id, _tool_result(payload))
    return _error(request_id, METHOD_NOT_FOUND, f"method {method!r} is not supported")


def _result(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _utf8(stream: IO[str]) -> IO[str]:
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8", errors="strict", newline="\n")
    return stream


def serve_stdio(
    service: QueryService,
    *,
    stdin: IO[str] | None = None,
    stdout: IO[str] | None = None,
    handler: Callable[[QueryService, Any], dict[str, Any] | None] = handle_message,
) -> None:
    """Read JSON-RPC messages from stdin until it closes, answering each on stdout.

    MCP messages are UTF-8 whatever the locale, so the process's own streams are
    switched to UTF-8 first: on Windows a piped stream otherwise uses cp1252 or
    cp936, which misreads a query such as "café" and writes bytes a client
    cannot decode.
    """
    reader = stdin or _utf8(sys.stdin)
    writer = stdout or _utf8(sys.stdout)
    for line in reader:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as error:
            reply: dict[str, Any] | None = _error(None, PARSE_ERROR, f"invalid JSON: {error}")
        else:
            if isinstance(message, list):
                replies = [r for r in (handler(service, item) for item in message) if r]
                reply = replies or None  # type: ignore[assignment]
            else:
                reply = handler(service, message)
        if reply is not None:
            writer.write(json.dumps(reply, ensure_ascii=False) + "\n")
            writer.flush()
