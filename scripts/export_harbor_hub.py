"""Export Harbor Hub's public dataset list into a committed snapshot (#478).

Harbor (harbor-framework/harbor, Apache-2.0) runs agent evaluations on
datasets published to Harbor Hub, https://hub.harborframework.com. Each
published dataset version has an organization, a name, a description, a task
count and a publication time. The hub page loads that list in the browser from
Harbor's public API; this script reads the same list and writes it, page by
page and unchanged apart from sorting, to

    data/leaderboard_snapshots/harbor_hub/datasets.json

The build never calls the API: the committed JSON is the source.

THE ENDPOINT

`GET https://api.harborframework.com/functions/v1/api/v1/packages/versions`
with `type=dataset`, as the `harbor datasets list` command calls it. Harbor's
published OpenAPI schema (harbor-framework-client 0.11.0) lists anonymous
access for this operation and caps a page at 100 rows; `next_cursor` is null
on the last page. Only public datasets are returned. Yanked versions are
included and keep their `yanked_at`, so nothing the hub lists is dropped.

Standard library only, so it runs without installing Harbor:

    python scripts/export_harbor_hub.py
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ENDPOINT = "https://api.harborframework.com/functions/v1/api/v1/packages/versions"
# The contract version in harbor-framework-client 0.11.0's OpenAPI schema.
API_VERSION = "2026-12-07.websocket-trial-summary-relay-url-leaderboards"
PAGE_SIZE = 100
# Named, like Harbor's own client: the API gateway refuses Python's default
# "Python-urllib" user agent with HTTP 403.
USER_AGENT = "benchmark-radar-export/1.0 (+https://benchmark-radar.org)"

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/leaderboard_snapshots/harbor_hub/datasets.json"


def _page(cursor: str | None) -> dict:
    query = {"type": "dataset", "page_size": str(PAGE_SIZE), "include_yanked": "true"}
    if cursor:
        query["cursor"] = cursor
    request = urllib.request.Request(
        f"{ENDPOINT}?{urllib.parse.urlencode(query)}",
        headers={
            "Harbor-API-Version": API_VERSION,
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")[:500]
        sys.exit(f"Harbor's API answered HTTP {error.code}: {body}")


def main() -> int:
    rows: list[dict] = []
    cursor = None
    pages = 0
    while True:
        page = _page(cursor)
        pages += 1
        rows.extend(page["items"])
        cursor = page.get("next_cursor")
        if not cursor:
            break
        if pages > 1000:
            sys.exit("Stopped after 1000 pages: the cursor never ended.")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        sys.exit("The API returned the same dataset version twice; rerun the export.")
    rows.sort(key=lambda row: (row["organization_name"], row["name"], row["published_at"] or ""))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": "https://hub.harborframework.com",
        "endpoint": ENDPOINT,
        "harbor_api_version": API_VERSION,
        "exported_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pages": pages,
        "dataset_versions": rows,
    }
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    names = {(row["organization_name"], row["name"]) for row in rows}
    print(f"Wrote {len(rows)} dataset versions ({len(names)} datasets) to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
