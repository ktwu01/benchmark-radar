"""Identity grown a day at a time matches identity resolved at once (#1660).

Category trends need the exact-identifier identity as of each day. They used
to call artifact_alias_map over every record seen so far, once per day, which
parsed each record's identifiers again on every later day. ArtifactAliases
adds one day's records at a time; these tests hold it to the same map the
one-shot call builds over the same records, at every step.
"""

from __future__ import annotations

from benchmark_radar.corpus import ArtifactAliases, artifact_alias_map


def _record(*urls: str) -> dict:
    return {"url": urls[0], "artifact_urls": list(urls[1:])}


DAYS = [
    # A paper seen by its arXiv URL only.
    [_record("https://arxiv.org/abs/2601.00001v2")],
    # Its repository, unconnected so far, and an unrelated dataset.
    [
        _record("https://github.com/Lab/Bench"),
        _record("https://huggingface.co/datasets/org/other"),
    ],
    # A record carrying both bridges the first two into one artifact.
    [_record("https://github.com/lab/bench", "https://arxiv.org/pdf/2601.00001.pdf")],
    # A DOI joins the same artifact; a duplicate sighting changes nothing.
    [
        _record("https://doi.org/10.1234/ABC", "https://github.com/lab/bench"),
        _record("https://arxiv.org/abs/2601.00001"),
    ],
]


def test_each_day_matches_resolving_everything_seen_so_far():
    grown = ArtifactAliases()
    seen: list[dict] = []
    for day in DAYS:
        grown.add(day)
        seen.extend(day)
        assert grown.aliases() == artifact_alias_map(seen)


def test_a_later_bridge_joins_identities_already_seen():
    grown = ArtifactAliases()
    grown.add(DAYS[0] + DAYS[1])
    before = grown.aliases()
    assert before["artifact:arxiv:2601.00001"] != before["artifact:github:lab/bench"]
    grown.add(DAYS[2])
    after = grown.aliases()
    # One artifact now, named by its highest-priority identifier (arXiv over
    # GitHub); the unrelated dataset stays apart.
    assert after["artifact:github:lab/bench"] == after["artifact:arxiv:2601.00001"]
    assert after["artifact:huggingface:datasets:org/other"] == (
        "artifact:huggingface:datasets:org/other"
    )


def test_reading_the_map_does_not_change_later_results():
    read_often = ArtifactAliases()
    read_once = ArtifactAliases()
    for day in DAYS:
        read_often.add(day)
        read_often.aliases()
        read_once.add(day)
    assert read_often.aliases() == read_once.aliases()
