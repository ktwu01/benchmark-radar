"""Every large data download shows the reader that the page is working (#1128).

The first homepage search pulls the full archive (radar.json, tens of
megabytes) and the catalog views wait on benchmark-index.json. With no visual
cue the page looked dead for seconds to minutes on a slow line.
"""

import re
from pathlib import Path

APP = Path("site/assets/app.js").read_text(encoding="utf-8")
STYLES = Path("site/assets/styles.css").read_text(encoding="utf-8")


def test_every_site_data_fetch_goes_through_the_load_tracker():
    # A /data/ fetch outside trackLoad would bring back a silent wait.
    for match in re.finditer(r"fetch\((?P<arg>[^,)]+)", APP):
        arg = match.group("arg")
        if "/data/" not in arg and arg.strip() != "path":
            continue
        preceding = APP[max(0, match.start() - 400) : match.start()]
        assert "trackLoad(" in preceding, f"untracked data fetch: {arg}"


def test_split_payloads_name_themselves_while_downloading():
    assert '"/data/radar.json"' not in APP
    assert '"/data/radar-search.json": ["Loading search results…"' in APP
    assert 'trackLoad("Loading this day…", ["today"]' in APP
    assert 'trackLoad("Loading relationship graph…", ["map"]' in APP


def test_loads_keep_the_browsers_own_json_reader():
    # Streaming the body through JavaScript to count megabytes kept a second
    # copy of the 344 MB archive: Chromium's peak renderer memory rose from
    # 1.40 GB to 1.76-1.93 GB, enough to kill a phone tab (#1142 review).
    assert "getReader()" not in APP
    # The one exception inflates a gzip search shard of a few hundred KB, not
    # a dashboard payload (#1183).
    shard_reader = APP.split("async function readSearchShard(", 1)[1].split("\n}\n", 1)[0]
    assert "pipeThrough(" not in APP.replace(shard_reader, "")
    assert "JSON.parse(parts" not in APP


def test_load_labels_have_chinese_translations():
    table = APP.split("const I18N = {", 1)[1].split("\nconst state = {", 1)[0]
    for key in (
        "Loading this day…",
        "Loading relationship graph…",
        "Loading the benchmark catalog…",
        "Loading the latest scan…",
        "Loading trends…",
        "{s} s",
    ):
        assert f'"{key}":' in table, key


def test_waiting_views_mark_their_results_as_stale():
    assert '.view[aria-busy="true"]' in STYLES
    dimmed = STYLES.split('.view[aria-busy="true"] :is(', 1)[1].split("{", 1)[0]
    assert "#today-list" in dimmed
    # The Trends direction table is rebuilt from the catalog (#1142 review).
    assert "#direction-trends-table" in dimmed


def test_detail_shards_mark_only_the_views_that_show_them():
    # A null scope would dim whichever view the reader moved on to (#1142 review).
    assert 'trackLoad("Loading benchmark details…", ["saturation", "models"]' in APP
