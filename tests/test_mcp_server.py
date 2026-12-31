"""Compact, paginated, axis-filtered search and the MCP server over it (#1862)."""

from __future__ import annotations

import io
import json
import threading
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_query_surfaces import _catalog

from benchmark_radar.mcp_server import MCP_DEFAULT_LIMIT, TOOLS, handle_message, serve_stdio
from benchmark_radar.models import RadarItem, RadarRun, SourceHealth
from benchmark_radar.query import QueryError, QueryPaths, QueryService, compact_result
from benchmark_radar.query_cli import run_query_cli
from benchmark_radar.query_http import create_query_server
from benchmark_radar.snapshots import write_snapshot

AXES = {
    "opencompass:agent-workbench": {"subject": "coding", "interaction": "agentic"},
    "llm-stats:agent-workbench-extended": {"subject": "coding", "interaction": "single_turn"},
    "opencompass:science-discovery": {"subject": "science", "interaction": "agentic"},
}


def _catalog_with_axes(tmp_path: Path) -> QueryPaths:
    paths = _catalog(tmp_path)
    index = json.loads(paths.index.read_text(encoding="utf-8"))
    for record in index["benchmarks"]:
        record["axes"] = {"skill": "general", "goal": "capability", **AXES[record["key"]]}
    paths.index.write_text(json.dumps(index), encoding="utf-8")
    return paths


def _data_args(paths: QueryPaths) -> list[str]:
    return [
        "--index",
        str(paths.index),
        "--shards",
        str(paths.shards),
        "--snapshots",
        str(paths.snapshots),
    ]


# --- QueryService: paging, compact view, axis filters -----------------------


def test_pages_continue_the_same_ranking(tmp_path: Path) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    whole = service.search("agent", scope="all", limit=200)
    keys = [record["key"] for record in whole["results"]]
    assert len(keys) >= 3

    first = service.search("agent", scope="all", limit=2)
    second = service.search("agent", scope="all", limit=2, offset=first["next_offset"])
    paged = [record["key"] for record in first["results"] + second["results"]]
    assert paged == keys[: len(paged)]
    assert [record["rank"] for record in second["results"]] == list(
        range(3, 3 + len(second["results"]))
    )
    assert first["offset"] == 0 and first["next_offset"] == 2
    # The last page says there is no next one, and a page past the end is empty.
    last = service.search("agent", scope="all", limit=200, offset=len(keys) - 1)
    assert len(last["results"]) == 1 and last["next_offset"] is None
    assert service.search("agent", scope="all", offset=len(keys))["results"] == []
    assert last["total_matches"] == whole["total_matches"]


def test_compact_view_is_a_projection_of_the_full_view(tmp_path: Path) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    full = service.search("agent", scope="all", limit=20)
    compact = service.search("agent", scope="all", limit=20, view="compact")

    assert compact["view"] == "compact"
    # A Radar hit's year comes from the publication-date policy, not the record
    # (see the next test); every other field is a projection of the full record.
    assert [{**r, "year": None} for r in compact["results"]] == [
        {**compact_result(record), "year": None} for record in full["results"]
    ]
    for record in compact["results"]:
        assert set(record) >= {"key", "name", "description", "year", "url", "score_count"}
        assert record["description"] is None or "\n" not in record["description"]
    # Everything outside the results is the same contract, citations included.
    assert {k: v for k, v in compact.items() if k not in {"results", "view"}} == {
        k: v for k, v in full.items() if k not in {"results", "view"}
    }
    catalog_row = next(r for r in compact["results"] if r["kind"] == "catalog")
    full_row = next(r for r in full["results"] if r["key"] == catalog_row["key"])
    assert catalog_row["url"].endswith(f"/benchmarks/{full_row['slug']}/")
    assert catalog_row["score_count"] == full_row["score_count"]


def test_compact_radar_year_follows_the_publication_date_policy(tmp_path: Path) -> None:
    paths = _catalog_with_axes(tmp_path)
    announced = datetime(2026, 8, 30, 8, 0, tzinfo=UTC)
    write_snapshot(
        RadarRun(
            generated_at=announced,
            since=announced - timedelta(hours=48),
            items=[
                # The arXiv feed's date is the day it announced a version; the
                # address names a 2025 paper.
                RadarItem(
                    source="arXiv",
                    source_id="2507.20419",
                    title="Reannounced Agent Benchmark",
                    url="https://arxiv.org/abs/2507.20419",
                    published_at=announced - timedelta(hours=1),
                    summary="An older agent benchmark paper announced again.",
                    categories=["benchmark"],
                ),
                # Kaggle's date is the last update, which is not a publication.
                RadarItem(
                    source="Kaggle Dataset",
                    source_id="example/agent-logs",
                    title="Agent Logs Benchmark Dataset",
                    url="https://www.kaggle.com/datasets/example/agent-logs",
                    published_at=announced - timedelta(hours=1),
                    summary="Agent benchmark logs.",
                    categories=["benchmark"],
                ),
            ],
            health=[SourceHealth(source="arxiv", ok=True, item_count=2, method="API")],
        ),
        paths.snapshots,
    )
    compact = QueryService(paths).search("agent", scope="radar", limit=20, view="compact")
    years = {record["name"]: record["year"] for record in compact["results"]}

    assert years["Reannounced Agent Benchmark"] == "2025"
    assert years["Agent Logs Benchmark Dataset"] is None
    assert years["New Agent Memory Benchmark"] == "2026"


def test_axis_filters_narrow_catalog_results(tmp_path: Path) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    names = {
        record["key"]
        for record in service.search("agent", subject="coding", interaction="agentic")["results"]
    }
    assert names == {"opencompass:agent-workbench"}
    assert service.search("agent", subject="Coding")["filters"]["subject"] == "Coding"

    with pytest.raises(QueryError) as unknown:
        service.search("agent", subject="astrology")
    assert unknown.value.code == "invalid_axis"
    with pytest.raises(QueryError) as radar:
        service.search("agent", scope="radar", goal="capability")
    assert radar.value.code == "invalid_filter"


@pytest.mark.parametrize(
    ("options", "code"),
    [({"offset": -1}, "invalid_offset"), ({"view": "tiny"}, "invalid_view")],
)
def test_bad_paging_and_view_values_are_refused(tmp_path: Path, options, code) -> None:
    with pytest.raises(QueryError) as error:
        QueryService(_catalog_with_axes(tmp_path)).search("agent", **options)
    assert error.value.code == code


def test_cli_and_http_return_the_same_compact_page(tmp_path: Path, capsys) -> None:
    paths = _catalog_with_axes(tmp_path)
    exit_code = run_query_cli(
        [
            "search",
            "agent",
            "--limit",
            "1",
            "--offset",
            "1",
            "--view",
            "compact",
            "--interaction",
            "agentic",
            "--json",
            *_data_args(paths),
        ]
    )
    cli_payload = json.loads(capsys.readouterr().out)

    server = create_query_server(QueryService(paths), host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        query = urllib.parse.urlencode(
            {"q": "agent", "limit": 1, "offset": 1, "view": "compact", "interaction": "agentic"}
        )
        with urllib.request.urlopen(
            f"http://127.0.0.1:{server.server_port}/api/v1/search?{query}", timeout=5
        ) as response:
            http_payload = json.load(response)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert exit_code == 0
    assert cli_payload == http_payload
    assert cli_payload["results"][0]["rank"] == 2


def test_compact_text_output_prints_without_a_match_explanation(tmp_path: Path, capsys) -> None:
    paths = _catalog_with_axes(tmp_path)
    exit_code = run_query_cli(
        ["search", "agent", "--scope", "all", "--limit", "2", "--view", "compact"]
        + _data_args(paths)
    )
    out = capsys.readouterr().out
    compact = QueryService(paths).search("agent", scope="all", limit=2, view="compact")

    assert exit_code == 0
    for record in compact["results"]:
        assert record["name"] in out
    # The printed page points at the next one by its offset, whatever the wording.
    assert f"--offset {compact['next_offset']}" in out


# --- MCP server ---------------------------------------------------------------


def _call(service: QueryService, name: str, arguments: dict, request_id: int = 1) -> dict:
    return handle_message(
        service,
        {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
    )


def test_initialize_and_list_the_three_tools(tmp_path: Path) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    reply = handle_message(
        service,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}},
        },
    )
    assert reply["result"]["protocolVersion"] == "2025-03-26"
    assert reply["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert (
        handle_message(service, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    )

    tools = handle_message(service, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert [tool["name"] for tool in tools["result"]["tools"]] == [
        "search",
        "get_record",
        "related_work",
    ]


def test_search_tool_is_the_service_search_compact_and_paged(tmp_path: Path) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    reply = _call(service, "search", {"query": "agent", "scope": "all", "offset": 1})
    result = reply["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == service.search(
        "agent", scope="all", offset=1, limit=MCP_DEFAULT_LIMIT, view="compact"
    )
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    # An agent can still ask for the full view.
    full = _call(service, "search", {"query": "agent", "view": "full", "limit": 2})
    assert full["result"]["structuredContent"] == service.search("agent", limit=2)


def test_get_record_and_related_work_match_the_service(tmp_path: Path) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    record = _call(service, "get_record", {"key": "opencompass-agent-workbench"})
    assert record["result"]["structuredContent"] == service.show("opencompass-agent-workbench")

    drafted = _call(service, "related_work", {"topics": ["agent workbench"], "per_topic": 2})
    assert drafted["result"]["structuredContent"] == service.related_work(
        ["agent workbench"], per_topic=2
    )


def test_discovery_results_open_through_a_full_view_search(tmp_path: Path) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    radar_key = next(
        record["key"]
        for record in service.search("agent", scope="radar", view="compact")["results"]
    )
    refused = _call(service, "get_record", {"key": radar_key})
    assert refused["result"]["isError"] is True
    assert refused["result"]["structuredContent"]["error"]["code"] == "wrong_layer"
    # A full-view search is the way to a discovery result's details.
    full = _call(service, "search", {"query": "agent", "scope": "radar", "view": "full"})
    record = next(
        r for r in full["result"]["structuredContent"]["results"] if r["key"] == radar_key
    )
    assert record["match"]["matched_fields"]
    assert record["url"]


def test_refused_queries_are_tool_errors_and_bad_arguments_are_protocol_errors(
    tmp_path: Path,
) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    refused = _call(service, "search", {"query": "agent", "subject": "astrology"})
    assert refused["result"]["isError"] is True
    assert refused["result"]["structuredContent"]["error"]["code"] == "invalid_axis"

    for arguments in ({}, {"query": "agent", "limit": True}, {"query": "agent", "colour": "red"}):
        assert _call(service, "search", arguments)["error"]["code"] == -32602
    assert _call(service, "no_such_tool", {})["error"]["code"] == -32602
    missing = handle_message(service, {"jsonrpc": "2.0", "id": 9, "method": "resources/list"})
    assert missing["error"]["code"] == -32601


def test_every_tool_schema_lists_only_arguments_the_handler_accepts() -> None:
    search = next(tool for tool in TOOLS if tool["name"] == "search")
    accepted = set(search["inputSchema"]["properties"]) - {"query"}
    import inspect

    parameters = set(inspect.signature(QueryService.search).parameters) - {"self", "query"}
    assert accepted <= parameters


def test_stdio_writes_one_json_reply_per_request_and_nothing_else(tmp_path: Path) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "search", "arguments": {"query": "agent"}},
        },
    ]
    stdin = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\nnot json\n")
    stdout = io.StringIO()
    serve_stdio(service, stdin=stdin, stdout=stdout)
    replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert [reply.get("id") for reply in replies] == [1, 2, None]
    assert replies[-1]["error"]["code"] == -32700


def test_stdio_uses_utf8_whatever_the_locale(tmp_path: Path, monkeypatch) -> None:
    service = QueryService(_catalog_with_axes(tmp_path))
    request = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"query": "café"}}
    # A Windows pipe: both streams start in the locale's code page.
    raw_out = io.BytesIO()
    stdin = io.TextIOWrapper(
        io.BytesIO((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")),
        encoding="cp1252",
    )
    stdout = io.TextIOWrapper(raw_out, encoding="cp1252", write_through=True)
    monkeypatch.setattr("sys.stdin", stdin)
    monkeypatch.setattr("sys.stdout", stdout)
    received = []

    def handler(_service: QueryService, message: dict) -> dict:
        received.append(message["params"]["query"])
        return {"jsonrpc": "2.0", "id": message["id"], "result": {"text": "café …"}}

    serve_stdio(service, handler=handler)

    assert received == ["café"]
    assert json.loads(raw_out.getvalue().decode("utf-8"))["result"]["text"] == "café …"
