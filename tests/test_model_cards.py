from pathlib import Path

import pytest
import yaml

from benchmark_radar.benchmark_scores import DEFAULT_SCORES_PATH, build_score_progression
from benchmark_radar.model_cards import (
    DEFAULT_REGISTRY_PATH,
    ModelCardRegistryError,
    adoption_rank,
    build_adoption_rank,
    load_registry,
)


def write_registry(tmp_path: Path, document: dict) -> Path:
    path = tmp_path / "model_cards.yml"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    return path


def minimal_registry(**overrides) -> dict:
    document = {
        "schema_version": 1,
        "benchmarks": [
            {
                "id": "alpha",
                "name": "Alpha",
                "domain": "math",
                "url": "https://example.com/a",
                "caveat": "Alpha caveat.",
            },
            {
                "id": "beta",
                "name": "Beta",
                "domain": "coding",
                "url": "https://example.com/b",
                "caveat": "Beta caveat.",
            },
        ],
        "model_cards": [
            {
                "id": "org_one_card",
                "organization": "Org One",
                "model": "One",
                "document_type": "model_card",
                "published": "2025-01-01",
                "url": "https://example.com/one",
                "benchmarks": ["alpha", "beta"],
            },
            {
                "id": "org_two_card",
                "organization": "Org Two",
                "model": "Two",
                "document_type": "system_card",
                "published": "2025-02-01",
                "url": "https://example.com/two",
                "benchmarks": ["alpha"],
            },
        ],
    }
    document.update(overrides)
    return document


def test_shipped_registry_loads_and_ranks():
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    assert board["model_card_count"] > 0
    assert board["benchmark_count"] > 0
    # Every organization named in issue #83 is represented, so the ranking is
    # not an artifact of one vendor's reporting habits.
    assert {
        "OpenAI",
        "Anthropic",
        "Google",
        "Meta",
        "Qwen",
        "DeepSeek",
        "Mistral",
        "xAI",
    } <= set(board["organizations"])


def test_rank_is_total_and_deterministic():
    board = adoption_rank(load_registry(DEFAULT_REGISTRY_PATH))
    entries = board["entries"]

    assert [entry["rank"] for entry in entries] == list(range(1, len(entries) + 1))
    # Cards descending, then organizations descending, then name ascending. No
    # entry may outrank one with a strictly higher card count.
    keys = [
        (-entry["card_count"], -entry["organization_count"], entry["name"]) for entry in entries
    ]
    assert keys == sorted(keys)


def test_repeated_configurations_do_not_inflate_a_single_card(tmp_path):
    # Issue #83's central caveat: one card reporting AIME at pass@1 and
    # consensus@64 is still one card choosing to report AIME. If duplicates
    # counted, a verbose appendix would outvote a whole other vendor.
    document = minimal_registry()
    document["model_cards"][0]["benchmarks"] = ["alpha", "alpha", "alpha", "beta"]
    board = adoption_rank(load_registry(write_registry(tmp_path, document)))

    alpha = next(entry for entry in board["entries"] if entry["benchmark_id"] == "alpha")
    assert alpha["card_count"] == 2
    assert alpha["organization_count"] == 2
    assert len(alpha["adopters"]) == 2


def test_organization_count_distinguishes_a_standard_from_a_house_style(tmp_path):
    document = minimal_registry()
    document["model_cards"].append(
        {
            "id": "org_one_second_card",
            "organization": "Org One",
            "model": "One Plus",
            "document_type": "model_card",
            "published": "2025-03-01",
            "url": "https://example.com/one-plus",
            "benchmarks": ["beta"],
        }
    )
    board = adoption_rank(load_registry(write_registry(tmp_path, document)))

    alpha = next(entry for entry in board["entries"] if entry["benchmark_id"] == "alpha")
    beta = next(entry for entry in board["entries"] if entry["benchmark_id"] == "beta")

    # Both are reported by two cards, but alpha crosses two organizations and
    # beta is one vendor twice. That is precisely the tie the second column
    # exists to break, so alpha must outrank beta.
    assert alpha["card_count"] == beta["card_count"] == 2
    assert alpha["organization_count"] == 2
    assert beta["organization_count"] == 1
    assert alpha["rank"] < beta["rank"]


def test_adoption_share_is_relative_to_the_document_count(tmp_path):
    board = adoption_rank(load_registry(write_registry(tmp_path, minimal_registry())))

    alpha = next(entry for entry in board["entries"] if entry["benchmark_id"] == "alpha")
    beta = next(entry for entry in board["entries"] if entry["benchmark_id"] == "beta")
    assert alpha["adoption_share"] == 1.0
    assert beta["adoption_share"] == 0.5


def test_unknown_benchmark_reference_is_rejected(tmp_path):
    # A typo must not silently mint a benchmark with an adoption count of one,
    # which is indistinguishable from a real benchmark nobody adopted.
    document = minimal_registry()
    document["model_cards"][0]["benchmarks"] = ["alpha", "gamma"]
    path = write_registry(tmp_path, document)

    with pytest.raises(ModelCardRegistryError, match="unknown benchmarks: gamma"):
        load_registry(path)


def test_duplicate_ids_are_rejected(tmp_path):
    document = minimal_registry()
    document["benchmarks"].append(
        {"id": "alpha", "name": "Alpha again", "domain": "math", "caveat": "Dup."}
    )
    with pytest.raises(ModelCardRegistryError, match="duplicate benchmark id"):
        load_registry(write_registry(tmp_path, document))

    document = minimal_registry()
    document["model_cards"].append(dict(document["model_cards"][0]))
    with pytest.raises(ModelCardRegistryError, match="duplicate model card id"):
        load_registry(write_registry(tmp_path, document))


def test_non_http_card_url_is_rejected(tmp_path):
    document = minimal_registry()
    document["model_cards"][0]["url"] = "file:///etc/passwd"
    with pytest.raises(ModelCardRegistryError, match="url must be HTTP"):
        load_registry(write_registry(tmp_path, document))


def test_unsupported_schema_version_is_rejected(tmp_path):
    with pytest.raises(ModelCardRegistryError, match="unsupported schema_version"):
        load_registry(write_registry(tmp_path, minimal_registry(schema_version=99)))


def test_missing_registry_file_is_reported(tmp_path):
    with pytest.raises(ModelCardRegistryError, match="registry file not found"):
        load_registry(tmp_path / "absent.yml")


def test_every_benchmark_states_what_it_does_not_settle():
    registry = load_registry(DEFAULT_REGISTRY_PATH)

    # A ranking that puts a saturated or contaminated benchmark near the top
    # without saying so invites the exact misreading issue #83 warns about, so
    # the caveat is required data rather than optional prose.
    missing = [
        benchmark["id"]
        for benchmark in registry["benchmarks"]
        if not str(benchmark.get("caveat") or "").strip()
    ]
    assert not missing


def test_a_benchmark_without_a_caveat_is_rejected(tmp_path):
    # Enforced for any registry, not spot-checked on the shipped one: a custom
    # --model-cards file could otherwise publish rows with no qualification at
    # all, which is precisely the misreading the caveat exists to prevent.
    document = minimal_registry()
    document["benchmarks"][0].pop("caveat")
    with pytest.raises(ModelCardRegistryError, match="missing fields: caveat"):
        load_registry(write_registry(tmp_path, document))

    document = minimal_registry()
    document["benchmarks"][0]["caveat"] = "   "
    with pytest.raises(ModelCardRegistryError, match="missing fields: caveat"):
        load_registry(write_registry(tmp_path, document))


def test_measures_statement_travels_with_the_data():
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    # Any consumer of radar.json inherits the disclaimer instead of inferring
    # the ranking's meaning from its column headers.
    # Asserted as the claim rather than the phrasing. Issue #241 rewrote this
    # for a 16-year-old reader ("vendor attention", "saturated" and
    # "contaminated" were vocabulary a reader had to already have), and a test
    # that pins the old words would force the jargon back.
    #
    # The load-bearing part is that popularity is not quality, and that the
    # statement travels with the data rather than living only in the UI.
    assert "not the same as a good one" in board["measures"]
    assert "how many" in board["measures"].lower()


def test_adoption_rank_links_are_exact_inverses():
    """The registry is one edge set published in two directions.

    `entries[].adopters` answers "who reports this benchmark" and
    `model_cards[].reported_benchmarks` answers "what does this card report".
    Both are derived from the same validated `card["benchmarks"]`, and this test
    is what makes that a guarantee rather than a coincidence: if either
    projection is ever filtered, truncated or sorted into a lossy shape, the two
    edge sets diverge and a reader auditing a card against the table above would
    be shown a benchmark list that does not explain the counts.
    """
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    forward = {
        (entry["benchmark_id"], adopter["model_card_id"])
        for entry in board["entries"]
        for adopter in entry["adopters"]
    }
    reverse = {
        (benchmark["benchmark_id"], card["model_card_id"])
        for card in board["model_cards"]
        for benchmark in card["reported_benchmarks"]
    }

    assert forward == reverse
    assert forward, "the shipped registry must publish at least one adoption edge"
    # Every card's own count agrees with the number of edges it contributes.
    # `reported_benchmarks` is ordered by domain for display, so compare as sets
    # against the id list rather than positionally.
    for card in board["model_cards"]:
        assert card["benchmark_count"] == len(card["reported_benchmarks"])
        assert {benchmark["benchmark_id"] for benchmark in card["reported_benchmarks"]} == set(
            card["benchmarks"]
        )


def test_expanded_card_carries_enough_to_audit_against_the_source():
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    # A reader opening a card checks our list against the vendor's own document.
    # That requires the source URL, when a human last read it, and for each
    # benchmark the name and caveat -- not just an id they would have to resolve
    # against another table by hand.
    for card in board["model_cards"]:
        assert card["url"].startswith("https://")
        for benchmark in card["reported_benchmarks"]:
            assert benchmark["name"]
            assert benchmark["domain"]
            assert benchmark["caveat"]


def test_benchmark_release_dates_are_published_and_validated(tmp_path):
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    # Filterable in the dashboard, so it has to survive into the published data.
    assert any(entry["released"] for entry in board["entries"])
    for entry in board["entries"]:
        if entry["released"]:
            assert len(entry["released"]) == 10

    # Validated on the same terms as a card's dates: this value reaches the same
    # browser formatter, and an unparseable one would take every view down.
    document = minimal_registry()
    document["benchmarks"][0]["released"] = "March 2025"
    with pytest.raises(ModelCardRegistryError, match="must be an ISO date"):
        load_registry(write_registry(tmp_path, document))

    document = minimal_registry()
    document["benchmarks"][0]["released"] = "2025-02-30"
    with pytest.raises(ModelCardRegistryError, match="not a real calendar date"):
        load_registry(write_registry(tmp_path, document))


def test_a_card_cannot_report_a_benchmark_that_did_not_exist_yet(tmp_path):
    """A benchmark released after a card cannot have been reported by it.

    Every date involved is individually well-formed, so no other check catches
    the contradiction, and the bad edge is invisible in the ranking: it just
    quietly adds one adoption. The first draft of the 2026 expansion contained
    three such edges, each a different underlying mistake -- one wrong `released`
    date and two benchmarks attributed to cards that reported a different
    instrument -- so this is the check that tells a data error from real data.
    """
    # `beta` is reported only by the first card, so exactly one card violates the
    # chronology and the raised message names it.
    document = minimal_registry()
    document["benchmarks"][1]["released"] = "2025-06-01"
    document["model_cards"][0]["published"] = "2025-01-01"

    with pytest.raises(ModelCardRegistryError, match="'org_one_card'.*released after it"):
        load_registry(write_registry(tmp_path, document))

    # A benchmark with no recorded release date cannot be placed on the
    # timeline, so it is not evidence of a contradiction either way.
    document = minimal_registry()
    document["benchmarks"][1].pop("released", None)
    document["model_cards"][0]["published"] = "2025-01-01"
    load_registry(write_registry(tmp_path, document))

    # Same-day is legitimate: benchmarks are routinely published alongside the
    # card that first reports them (MRCR shipped with GPT-4.1).
    document = minimal_registry()
    document["benchmarks"][1]["released"] = "2025-01-01"
    document["model_cards"][0]["published"] = "2025-01-01"
    load_registry(write_registry(tmp_path, document))


def test_a_revised_document_may_report_a_later_benchmark(tmp_path):
    """An arXiv report at v3 or a living model card is not a data error.

    For those, `published` is the original date while the contents are newer, so
    a benchmark released after publication can be a real mention. The relaxation
    is opt-in per card: the common case is still a mistake, and allowing every
    later benchmark by default would give back the three bad edges the chronology
    check was added to catch.
    """
    # `beta` is reported only by the first card, so the revision under test is
    # the only thing the later release date interacts with.
    document = minimal_registry()
    document["benchmarks"][1]["released"] = "2025-06-01"
    document["model_cards"][0]["published"] = "2025-01-01"
    document["model_cards"][0]["revised"] = "2025-07-01"
    registry = load_registry(write_registry(tmp_path, document))
    assert registry["model_cards"][0]["revised"] == "2025-07-01"

    # The revision date is a real cutoff, not a blanket exemption: a benchmark
    # released after the revision is still impossible.
    document["benchmarks"][1]["released"] = "2025-08-01"
    with pytest.raises(ModelCardRegistryError, match="reports benchmarks released after it"):
        load_registry(write_registry(tmp_path, document))

    # A revision cannot predate the publication it revises.
    document = minimal_registry()
    document["model_cards"][0]["published"] = "2025-06-01"
    document["model_cards"][0]["revised"] = "2025-01-01"
    with pytest.raises(ModelCardRegistryError, match="precedes its published date"):
        load_registry(write_registry(tmp_path, document))

    # And it must be a well-formed date, like every other date in the registry.
    document = minimal_registry()
    document["model_cards"][0]["revised"] = "last Tuesday"
    with pytest.raises(ModelCardRegistryError, match="must be an ISO date"):
        load_registry(write_registry(tmp_path, document))


def test_shipped_registry_has_no_chronologically_impossible_mention():
    registry = load_registry(DEFAULT_REGISTRY_PATH)
    released = {
        str(benchmark["id"]): str(benchmark["released"])
        for benchmark in registry["benchmarks"]
        if benchmark.get("released")
    }

    for card in registry["model_cards"]:
        # The revision date when the document has one: that is the version the
        # mentions were read from.
        cutoff = str(card.get("revised") or card.get("published") or "")
        if not cutoff:
            continue
        for ref in {str(ref) for ref in card["benchmarks"]}:
            if ref in released:
                assert released[ref] <= cutoff, (
                    f"{card['id']} ({cutoff}) cannot report {ref} released {released[ref]}"
                )


def test_reported_benchmark_order_is_total():
    """Ordering must not depend on set iteration order.

    Domain and lowercased name can tie between two distinct benchmarks, and the
    input is a set, so without the id as a final key the published order would
    vary with PYTHONHASHSEED. The inverse-property test cannot catch that -- it
    compares sets -- so the ordering is asserted directly.
    """
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    for card in board["model_cards"]:
        keys = [
            (benchmark["domain"], benchmark["name"].lower(), benchmark["benchmark_id"])
            for benchmark in card["reported_benchmarks"]
        ]
        assert keys == sorted(keys)
        # A total order has no duplicate keys to break.
        assert len(set(keys)) == len(keys)


def test_registry_covers_the_2026_frontier():
    """The ranking has to describe current reporting, not 2025's.

    Issue #83 asks which benchmarks vendors put in front of readers. A registry
    whose newest document predates the current model generation answers that
    question about a frontier that no longer exists, so coverage of recent cards
    is a correctness property of this feature rather than a nice-to-have.
    """
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    published = [card["published"] for card in board["model_cards"] if card["published"]]
    assert sum(1 for date in published if date >= "2026-01-01") >= 10

    # Each organization in the registry is represented by at least one document,
    # and the agentic evaluations that headline 2026 cards are present.
    names = {entry["benchmark_id"] for entry in board["entries"] if entry["card_count"]}
    assert {"terminal_bench", "swe_bench_pro", "tau2_bench", "gdpval", "osworld"} <= names


def test_model_cards_are_listed_newest_first(tmp_path):
    """Issue #90: the roster is ordered by date, not by publisher.

    Grouping by organization first buried the newest documents behind whichever
    vendor sorted earliest alphabetically, which is the opposite of what a
    reader scanning a registry of frontier releases wants.
    """
    document = minimal_registry()
    # A third card from the alphabetically-first organization, published last.
    # Under the old publisher-then-date order this sorted second; the date is
    # what has to decide it now.
    document["model_cards"].append(
        {
            "id": "org_one_newer",
            "organization": "Org One",
            "model": "One Point One",
            "document_type": "model_card",
            "published": "2025-06-01",
            "url": "https://example.com/one-newer",
            "benchmarks": ["beta"],
        }
    )
    board = adoption_rank(load_registry(write_registry(tmp_path, document)))

    assert [card["model_card_id"] for card in board["model_cards"]] == [
        "org_one_newer",
        "org_two_card",
        "org_one_card",
    ]


def test_card_order_does_not_depend_on_registry_file_order(tmp_path):
    """Two documents about one model on one day must still order totally.

    Z.ai published a GLM-5 model card and a GLM-5 technical report on the same
    date, tying organization, model and published. Without a unique final key
    their relative order follows their position in the YAML file, so editing an
    unrelated part of the registry could silently reorder the roster.
    """
    document = minimal_registry()
    for suffix in ("model_card", "technical_report"):
        document["model_cards"].append(
            {
                "id": f"org_one_{suffix}",
                "organization": "Org One",
                "model": "Twin",
                "document_type": suffix,
                "published": "2025-03-01",
                "url": f"https://example.com/twin-{suffix}",
                "benchmarks": ["alpha"],
            }
        )
    forward = adoption_rank(load_registry(write_registry(tmp_path, document)))

    reversed_document = minimal_registry()
    reversed_document["model_cards"].extend(reversed(document["model_cards"][2:]))
    backward = adoption_rank(load_registry(write_registry(tmp_path, reversed_document)))

    assert [card["model_card_id"] for card in forward["model_cards"]] == [
        card["model_card_id"] for card in backward["model_cards"]
    ]


def test_undated_model_cards_sort_last_not_first(tmp_path):
    """An unknown date is not evidence of recency.

    A missing `published` normalises to the empty string, which would sort
    ahead of every real date under a plain descending comparison and put the
    least-known documents at the top of a list that claims to be newest-first.
    """
    document = minimal_registry()
    document["model_cards"].append(
        {
            "id": "undated_card",
            "organization": "Org Three",
            "model": "Three",
            "document_type": "model_card",
            "url": "https://example.com/three",
            "benchmarks": ["alpha"],
        }
    )
    board = adoption_rank(load_registry(write_registry(tmp_path, document)))

    assert board["model_cards"][-1]["model_card_id"] == "undated_card"
    assert board["model_cards"][-1]["published"] is None


def test_shipped_registry_is_ordered_by_date():
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    published = [card["published"] for card in board["model_cards"]]
    dated = [value for value in published if value]
    # Every dated card precedes every undated one, and the dated run descends.
    assert published[: len(dated)] == dated
    assert dated == sorted(dated, reverse=True)


def test_fable_mythos_card_records_its_full_comparison_table():
    """Issue #90: the release's benchmark table is an image.

    A text-only reading of the page saw three benchmarks named in prose and
    invented two more that appear nowhere in the release. The table itself
    carries thirteen, and they are the ones the release leads with, so their
    absence understated the adoption of every instrument in it.
    """
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    card = next(
        entry
        for entry in board["model_cards"]
        if entry["model_card_id"] == "anthropic_claude_fable_5_mythos_5"
    )
    reported = set(card["benchmarks"])

    # Transcribed from the comparison table in the release post.
    assert {
        "swe_bench_pro",
        "frontiercode",
        "gdpval",
        "gdp_pdf",
        "blueprint_bench_2",
        "automationbench",
        "osworld",
        "legal_agent_benchmark",
        "hle",
        "biomysterybench",
        "terminal_bench",
        "exploitbench",
        "healthbench_professional",
    } <= reported
    # Named in the prose but not scored in the table. The prose also names
    # Frontier-Bench, which is Terminal-Bench 3.0 under its former name and so
    # resolves to `terminal_bench` (asserted above) rather than an id of its
    # own. FrontierCode, in the table above, is Cognition's separate
    # instrument and keeps its own id despite the shared prefix.
    assert {"cursor_bench", "vibench"} <= reported
    assert "frontier_bench" not in reported
    # Recorded by an earlier pass but absent from the release entirely.
    assert not ({"browsecomp", "swe_bench_verified"} & reported)


def test_new_benchmarks_do_not_reuse_an_existing_benchmarks_alias():
    """A spelling must not resolve to two different benchmarks.

    Aliases exist so a future extractor can map vendor spellings onto one id.
    Splitting a benchmark out of a broader entry -- HealthBench Professional
    out of HealthBench -- leaves that spelling claimed by both unless it is
    removed from the entry it left, and the extractor would then have no way
    to decide which id a card meant.

    Scoped to the benchmarks touched here: three older collisions predate this
    change and resolving them means deciding what those cards actually
    reported, which is a separate piece of work.
    """
    registry = load_registry(DEFAULT_REGISTRY_PATH)

    claimed: dict[str, set[str]] = {}
    for benchmark in registry["benchmarks"]:
        spellings = {str(benchmark["name"])} | {
            str(alias) for alias in benchmark.get("aliases") or []
        }
        for spelling in spellings:
            claimed.setdefault(spelling.strip().lower(), set()).add(str(benchmark["id"]))

    # "vbench" is the one that matters here: the registry already carries
    # MVbench, LVBench and JointAVBench, and a lowercased substring match
    # would have made the video-generation suite indistinguishable from the
    # video-understanding benchmarks it is unrelated to.
    for spelling in (
        "healthbench professional",
        "frontiercode",
        "vibench",
        "vbench",
        "vbench++",
        "vbench-2.0",
        "evaluation agent",
        "uni-mmmu",
    ):
        assert len(claimed.get(spelling, set())) == 1, (
            f"{spelling!r} resolves to more than one benchmark id"
        )


def test_adopters_link_back_to_the_source_document():
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    for entry in board["entries"]:
        for adopter in entry["adopters"]:
            assert adopter["url"].startswith("https://")
            assert adopter["organization"]
            assert adopter["model"]


def test_benchmarks_reported_by_no_card_are_kept_and_ranked_last(tmp_path):
    document = minimal_registry()
    document["benchmarks"].append(
        {"id": "gamma", "name": "Gamma", "domain": "agent", "caveat": "Not yet adopted."}
    )
    board = adoption_rank(load_registry(write_registry(tmp_path, document)))

    gamma = next(entry for entry in board["entries"] if entry["benchmark_id"] == "gamma")
    # Kept: "tracked but reported by nobody" is a finding about vendor
    # attention. Ranked last, and excluded from the adopted-domain tally so a
    # zero cannot inflate a domain's apparent coverage.
    assert gamma["card_count"] == 0
    assert gamma["adopters"] == []
    assert gamma["rank"] == len(board["entries"])
    assert "agent" not in board["domains"]


def test_unparseable_publication_date_fails_the_build(tmp_path):
    # These values reach Intl.DateTimeFormat unmodified, which throws on an
    # unparseable one. The dashboard treats that as an unusable data file and
    # hides every view, so one typo in an optional field would take Today and
    # Trends down with the leaderboard.
    document = minimal_registry()
    document["model_cards"][0]["published"] = "Aug 7th 2025"
    with pytest.raises(ModelCardRegistryError, match="published must be an ISO date"):
        load_registry(write_registry(tmp_path, document))

    document = minimal_registry()
    document["model_cards"][0]["retrieved_at"] = "yesterday"
    with pytest.raises(ModelCardRegistryError, match="retrieved_at must be an ISO date"):
        load_registry(write_registry(tmp_path, document))


def test_dates_parsed_by_yaml_into_date_objects_are_accepted(tmp_path):
    # Unquoted YYYY-MM-DD is a date, not a string, after yaml.safe_load. The
    # shipped registry is written that way, so rejecting it would fail on the
    # file this module exists to read.
    path = tmp_path / "model_cards.yml"
    path.write_text(
        "schema_version: 1\n"
        "benchmarks:\n"
        "  - {id: alpha, name: Alpha, domain: math, caveat: Caveat.}\n"
        "model_cards:\n"
        "  - id: card\n"
        "    organization: Org\n"
        "    model: One\n"
        "    published: 2025-08-07\n"
        "    retrieved_at: 2026-08-02\n"
        "    url: https://example.com/one\n"
        "    benchmarks: [alpha]\n",
        encoding="utf-8",
    )
    board = adoption_rank(load_registry(path))

    assert board["model_cards"][0]["published"] == "2025-08-07"


def test_every_shipped_date_is_browser_formattable():
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    from datetime import date as date_type

    for card in board["model_cards"]:
        if card["published"] is not None:
            assert date_type.fromisoformat(card["published"])
        assert date_type.fromisoformat(card["retrieved_at"])


@pytest.mark.parametrize("value", ["20250807", "2025-W32-4", "2025-220"])
def test_iso_variants_the_browser_cannot_parse_are_rejected(tmp_path, value):
    # date.fromisoformat accepts all of these on Python 3.11+, and JavaScript's
    # Date turns every one into Invalid Date. Validating against the standard
    # rather than against the browser would let the build pass and the whole
    # dashboard fail at load.
    document = minimal_registry()
    document["model_cards"][0]["published"] = value
    with pytest.raises(ModelCardRegistryError, match="must be an ISO date"):
        load_registry(write_registry(tmp_path, document))


def test_a_well_formed_but_impossible_date_is_rejected(tmp_path):
    document = minimal_registry()
    document["model_cards"][0]["published"] = "2025-02-30"
    with pytest.raises(ModelCardRegistryError, match="not a real calendar date"):
        load_registry(write_registry(tmp_path, document))


def test_the_same_document_registered_twice_is_rejected(tmp_path):
    # The counting unit is the document. Two ids pointing at one URL would add
    # two adoptions to every benchmark that document lists and reorder the
    # ranking, which is exactly the inflation the per-document rule prevents.
    document = minimal_registry()
    document["model_cards"].append(
        {
            **document["model_cards"][0],
            "id": "org_one_card_again",
        }
    )
    with pytest.raises(ModelCardRegistryError, match="repeats the document URL"):
        load_registry(write_registry(tmp_path, document))


def test_a_scalar_alias_is_rejected_rather_than_split_into_characters(tmp_path):
    # `aliases: Alias` is the natural thing to write and is a YAML scalar,
    # which iterates per character into ['A', 'l', 'i', 'a', 's'].
    document = minimal_registry()
    document["benchmarks"][0]["aliases"] = "Alpha Bench"
    with pytest.raises(ModelCardRegistryError, match="aliases must be a list"):
        load_registry(write_registry(tmp_path, document))


def test_shipped_registry_has_no_repeated_documents_or_scalar_aliases():
    registry = load_registry(DEFAULT_REGISTRY_PATH)

    urls = [str(card["url"]) for card in registry["model_cards"]]
    assert len(urls) == len(set(urls))
    for benchmark in registry["benchmarks"]:
        aliases = benchmark.get("aliases")
        assert aliases is None or isinstance(aliases, list)


def test_a_yaml_timestamp_is_rejected_rather_than_shifted_a_day(tmp_path):
    # datetime subclasses date, and PyYAML returns one for any value carrying a
    # time. "2025-08-07T00:00:00+05:30" would serialize with its offset and the
    # dashboard's UTC formatter would render August 6: silently wrong rather
    # than rejected.
    path = tmp_path / "model_cards.yml"
    path.write_text(
        "schema_version: 1\n"
        "benchmarks:\n"
        "  - {id: alpha, name: Alpha, domain: math, caveat: Caveat.}\n"
        "model_cards:\n"
        "  - id: card\n"
        "    organization: Org\n"
        "    model: One\n"
        "    published: 2025-08-07T00:00:00+05:30\n"
        "    url: https://example.com/one\n"
        "    benchmarks: [alpha]\n",
        encoding="utf-8",
    )
    with pytest.raises(ModelCardRegistryError, match="published must be an ISO date"):
        load_registry(path)


def test_a_fragment_does_not_make_one_document_look_like_two(tmp_path):
    # "#results" names a location inside a document, not another document, so
    # both forms are one card and must not each add an adoption.
    document = minimal_registry()
    document["model_cards"].append(
        {
            **document["model_cards"][0],
            "id": "org_one_card_anchor",
            "url": f"{document['model_cards'][0]['url']}#results",
        }
    )
    with pytest.raises(ModelCardRegistryError, match="repeats the document URL"):
        load_registry(write_registry(tmp_path, document))


def test_merging_frontier_bench_did_not_double_count_terminal_bench():
    """Issue #94: the merge must absorb those mentions, not add them.

    Frontier-Bench was folded into `terminal_bench` as Terminal-Bench 3.0 under
    its former name. Three cards had named it, which invites the reading that
    the merge should lift Terminal-Bench's count by three. It must not: all
    three also report Terminal-Bench in the same document, and the counting
    unit is the document, so each contributes exactly one adoption either way.
    Counting the merged alias separately would put the series above instruments
    that genuinely appear in more cards.
    """
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)

    # The merged id is gone, and no card can still reference it.
    assert all("frontier_bench" not in card["benchmarks"] for card in board["model_cards"])

    by_card = {card["model_card_id"]: set(card["benchmarks"]) for card in board["model_cards"]}
    # The three cards that named Frontier-Bench, each already reporting the
    # series under its own name -- which is why the merge is absorptive.
    for card_id in (
        "anthropic_claude_opus_5_system_card",
        "anthropic_claude_fable_5_mythos_5",
        "moonshot_kimi_k3_model_card",
    ):
        assert "terminal_bench" in by_card[card_id]

    entry = next(row for row in board["entries"] if row["benchmark_id"] == "terminal_bench")
    # One adoption per citing document, not one per alias spelling it used.
    assert entry["card_count"] == len(
        [card for card in board["model_cards"] if "terminal_bench" in card["benchmarks"]]
    )
    # The merged spellings still resolve, so a future extractor can map them.
    assert {"Frontier-Bench", "Terminal-Bench 3.0"} <= set(entry["aliases"])


def test_shipped_registry_tracks_frontierchallenge_without_claiming_adoption():
    registry = load_registry(DEFAULT_REGISTRY_PATH)

    benchmark = next(item for item in registry["benchmarks"] if item["id"] == "frontier_challenge")
    assert benchmark["name"] == "FrontierChallenge"
    assert benchmark["domain"] == "scientific_agent"
    assert str(benchmark["released"]) == "2026-08-25"
    assert (
        str(benchmark["url"])
        == "https://apodexai.github.io/FrontierAgent/benchmarks/FrontierChallenge/"
    )
    assert "97" in benchmark["caveat"]
    assert "one trajectory per system-task pair" in benchmark["caveat"]

    board = adoption_rank(registry)
    entry = next(item for item in board["entries"] if item["benchmark_id"] == "frontier_challenge")
    assert entry["card_count"] == 0
    assert entry["organization_count"] == 0
    assert entry["adopters"] == []
    assert all("frontier_challenge" not in card["benchmarks"] for card in board["model_cards"])

    score_record = build_score_progression(DEFAULT_SCORES_PATH, registry)["benchmarks"][
        "frontier_challenge"
    ]
    assert score_record["observation_count"] == 13
    assert score_record["organization_count"] == 9
    assert score_record["saturation"]["best_value"] == 20.6
    assert {row["value"] for row in score_record["observations"]} == {
        20.6,
        17.5,
        15.5,
        13.4,
        12.4,
        10.3,
        4.1,
        3.1,
    }
    assert all("97 released tasks" in row["protocol"] for row in score_record["observations"])
    assert {
        row["protocol"].rsplit("agent scaffold: ", 1)[1] for row in score_record["observations"]
    } == {
        "Claude Code",
        "Codex",
        "Frontier Agent (Agent Team)",
    }


def test_the_registrys_vbench_is_linked_to_the_crawl_record_of_the_same_benchmark():
    # The committed OpenCompass crawl already holds VBench (opencompass:1375,
    # the same Vchitect/VBench repository and the same introducing paper), with
    # a release date and publisher the registry entry has none of. Without a
    # reviewed group the catalog publishes two VBench rows that do not name each
    # other and the registry row stays undated, which hides it from every dated
    # leaderboard era. The group names the crawl as the donor so the date and
    # publisher arrive by inheritance rather than being copied in unsourced.
    identity = yaml.safe_load(
        (Path("data/catalog/identity.yml")).read_text(encoding="utf-8"),
    )
    groups = [
        group
        for group in identity["equivalent"]
        if "model-reports:vbench" in (group.get("members") or [])
    ]

    assert len(groups) == 1, "the registry's VBench belongs to exactly one equivalence group"
    group = groups[0]
    assert set(group["members"]) == {"model-reports:vbench", "opencompass:1375"}
    assert group["inherit_from"] == "opencompass:1375"
    # VBench++ and VBench-2.0 are separate instruments, never members here.
    assert not {member for member in group["members"] if member.startswith("model-reports:vbench_")}


def test_shipped_registry_tracks_brain_to_text_score_evidence():
    registry = load_registry(DEFAULT_REGISTRY_PATH)
    benchmarks = {item["id"]: item for item in registry["benchmarks"]}

    assert benchmarks["brain_to_text_24"]["name"] == "Brain-to-Text Benchmark '24"
    assert benchmarks["brain_to_text_25"]["name"] == "Brain-to-Text '25"

    progression = build_score_progression(DEFAULT_SCORES_PATH, registry)["benchmarks"]
    btot24 = progression["brain_to_text_24"]
    assert btot24["observation_count"] >= 4
    assert btot24["evidence"]["id"] == "same_day_comparison"
    assert btot24["saturation"]["best_value"] == 5.81

    btot25 = progression["brain_to_text_25"]
    assert btot25["observation_count"] >= 6
    assert btot25["evidence"]["id"] == "same_day_comparison"
    assert btot25["first_reported_at"] == "2026-09-19"
    assert btot25["last_reported_at"] == "2026-09-19"
    assert btot25["saturation"]["best_value"] == 0.01537
    assert [point["value"] for point in btot25["historical_best_frontier"]["points"]][-1] == 0.01537
    assert {row["organization"] for row in btot25["observations"]} == {
        "BIT",
        "EPFL-INL",
        "Infera-Neuro",
        "Stanford NPTL",
        "UC Davis Neuroprosthetics Lab",
    }


def test_audits_travel_with_the_entry_and_the_card_link(tmp_path):
    # An audit recorded only in the YAML is evidence nobody downstream can
    # see: the ranking entry and the card->benchmark link are the two
    # projections every consumer reads, so both must carry it.
    import json
    from datetime import date

    document = minimal_registry()
    document["benchmarks"][0]["audits"] = [
        {
            "auditor": "June Kim",
            # A real date object: the shipped registry writes audit dates
            # unquoted, PyYAML hands back a date, and the published surfaces
            # are JSON, which cannot carry one.
            "audit_date": date(2026, 5, 24),
            "audit_url": "https://example.com/alpha-audit",
            "finding": "Some Alpha instances cannot run.",
            "receipts": ["https://example.com/alpha-receipt"],
        }
    ]
    board = adoption_rank(load_registry(write_registry(tmp_path, document)))

    alpha = next(entry for entry in board["entries"] if entry["benchmark_id"] == "alpha")
    assert alpha["audits"] == [
        {
            "auditor": "June Kim",
            "audit_date": "2026-05-24",
            "audit_url": "https://example.com/alpha-audit",
            "finding": "Some Alpha instances cannot run.",
            "receipts": ["https://example.com/alpha-receipt"],
        }
    ]
    # No audit recorded: the entry still carries the field, empty, exactly
    # as it carries an empty aliases list.
    beta = next(entry for entry in board["entries"] if entry["benchmark_id"] == "beta")
    assert beta["audits"] == []

    # The Org One card is the one that reports both benchmarks; the roster
    # is sorted newest first, so it is not model_cards[0].
    card = next(item for item in board["model_cards"] if item["model_card_id"] == "org_one_card")
    summaries = {item["benchmark_id"]: item for item in card["reported_benchmarks"]}
    assert summaries["alpha"]["audits"] == alpha["audits"]
    assert summaries["beta"]["audits"] is None

    # The whole board is a published JSON document; a date object anywhere
    # in it would fail the build at serialization time.
    json.dumps(board)


def _registry_with_audit(tmp_path, audit):
    document = minimal_registry()
    document["benchmarks"][0]["audits"] = [audit]
    return write_registry(tmp_path, document)


def test_a_malformed_audit_date_is_rejected(tmp_path):
    # The projection stringifies a YAML date object, but a malformed string
    # would pass straight through to the browser formatter that throws on
    # it, so the loader rejects it like any other bad registry date. A real
    # calendar date in either form loads: see the audits-travel test above,
    # which uses a date object.
    path = _registry_with_audit(
        tmp_path,
        {
            "auditor": "June Kim",
            "audit_date": "2026-13-40",
            "audit_url": "https://example.com/audit",
            "finding": "Some Alpha instances cannot run.",
            "receipts": ["https://example.com/receipt"],
        },
    )
    with pytest.raises(ModelCardRegistryError, match="audit_date"):
        load_registry(path)


def test_a_non_http_audit_link_is_rejected(tmp_path):
    # Audit and receipt links are published as hrefs; anything that is not
    # HTTP(S) would render as a dead or unsafe link on every surface.
    audit = {
        "auditor": "June Kim",
        "audit_date": "2026-05-24",
        "audit_url": "https://example.com/audit",
        "finding": "Some Alpha instances cannot run.",
        "receipts": ["https://example.com/receipt"],
    }
    path = _registry_with_audit(tmp_path, {**audit, "audit_url": "ftp://example.com/audit"})
    with pytest.raises(ModelCardRegistryError, match="audit_url must be HTTP"):
        load_registry(path)

    path = _registry_with_audit(tmp_path, {**audit, "receipts": ["javascript:alert(1)"]})
    with pytest.raises(ModelCardRegistryError, match="receipt must be HTTP"):
        load_registry(path)


def test_a_hostless_audit_link_is_rejected(tmp_path):
    # A scheme alone is not a link: `https:///path` and `http:foo` carry an
    # HTTP scheme but no host, so the published href would name no server.
    # The scheme prefix check this replaces let both through.
    audit = {
        "auditor": "June Kim",
        "audit_date": "2026-05-24",
        "audit_url": "https://example.com/audit",
        "finding": "Some Alpha instances cannot run.",
        "receipts": ["https://example.com/receipt"],
    }
    path = _registry_with_audit(tmp_path, {**audit, "audit_url": "https:///no-host"})
    with pytest.raises(ModelCardRegistryError, match="audit_url must be HTTP"):
        load_registry(path)

    path = _registry_with_audit(tmp_path, {**audit, "receipts": ["http:foo"]})
    with pytest.raises(ModelCardRegistryError, match="receipt must be HTTP"):
        load_registry(path)


def test_a_non_list_audits_field_is_rejected(tmp_path):
    # A mapping in place of the list would otherwise be iterated by key at
    # projection time and publish garbage audit records.
    document = minimal_registry()
    document["benchmarks"][0]["audits"] = {"auditor": "June Kim"}
    with pytest.raises(ModelCardRegistryError, match="audits must be a list"):
        load_registry(write_registry(tmp_path, document))


def test_shipped_registry_publishes_every_recorded_audit():
    import json

    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)
    audited = {
        entry["benchmark_id"]: entry["audits"] for entry in board["entries"] if entry["audits"]
    }

    # The seven benchmarks carrying June Kim's audit records, named so a
    # future audit addition updates this test deliberately rather than
    # slipping into the published ranking unnoticed. Frontier-Bench has no
    # entry of its own: it is Terminal-Bench's next version, so its audit
    # rides on terminal_bench below. tau-bench carries none: the paper once
    # recorded there covers Kim's own generative-tau-bench extension, so it
    # is not an audit of tau-bench and stays out of the audits field.
    # SWE-bench Verified carries none either: the record once filed there is
    # Kim's own agent pipeline run, which he calls a leaderboard
    # configuration rather than an audit, so it stays out too.
    assert sorted(audited) == [
        "deepswe",
        "frontiercode",
        "mirrorcode",
        "programbench",
        "slopcodebench",
        "swe_bench_pro",
        "terminal_bench",
    ]
    # DeepSWE was audited twice: the original run and the v1.1 re-audit.
    assert len(audited["deepswe"]) == 2
    # Terminal-Bench carries its own 2.1 frame audit plus the Frontier-Bench
    # frame audit.
    assert len(audited["terminal_bench"]) == 2
    for audits in audited.values():
        for audit in audits:
            assert audit["auditor"] == "June Kim"
            # Stringified at the projection: a YAML date object here would
            # break every JSON consumer of the ranking.
            assert isinstance(audit["audit_date"], str)
            assert audit["audit_url"].startswith("https://")
            assert audit["finding"]
            assert audit["receipts"]
    json.dumps(board)


def _registry_with_openness(tmp_path, openness):
    document = minimal_registry()
    document["benchmarks"][0]["openness"] = openness
    return write_registry(tmp_path, document)


REVIEWED_OPENNESS = {
    "status": "open",
    "basis": "reviewed_code_and_licensed_data_public",
    "code_license": "CC-BY-4.0",
    "data_license": "CC-BY-4.0",
    "data_located": "found",
    "evidence": ["https://example.com/alpha/LICENSE"],
}


def test_reviewed_openness_travels_with_the_entry(tmp_path):
    # Issue #1310: a reviewed openness block in the YAML must reach the
    # catalog, in the evidence shape the record page renders, while an
    # unreviewed benchmark carries None so the catalog keeps `unknown`.
    import json

    board = adoption_rank(load_registry(_registry_with_openness(tmp_path, REVIEWED_OPENNESS)))
    entries = {entry["benchmark_id"]: entry for entry in board["entries"]}
    assert entries["alpha"]["openness"] == {
        "status": "open",
        "basis": "reviewed_code_and_licensed_data_public",
        "code_license": "CC-BY-4.0",
        "code_license_note": None,
        "data_license": "CC-BY-4.0",
        "data_license_note": None,
        "data_located": "found",
        "access_gate": None,
        "link_status": None,
        "evidence": [{"evidence_url": "https://example.com/alpha/LICENSE", "locator": None}],
    }
    assert entries["beta"]["openness"] is None
    json.dumps(board)


def test_catalog_record_uses_reviewed_openness_and_keeps_unknown_otherwise(tmp_path):
    from benchmark_radar.catalog_reports import normalize_reports

    registry = load_registry(_registry_with_openness(tmp_path, REVIEWED_OPENNESS))
    records = {
        record["source_benchmark_id"]: record
        for record in normalize_reports(registry, {"results": []})["source_records"]
    }
    assert records["alpha"]["openness"]["status"] == "open"
    assert records["alpha"]["openness"]["data_license"] == "CC-BY-4.0"
    assert records["beta"]["openness"] == {
        "status": "unknown",
        "code_license": None,
        "data_license": None,
        "evidence": [],
    }


@pytest.mark.parametrize(
    ("openness", "message"),
    [
        ("open", "must be a mapping"),
        ({**REVIEWED_OPENNESS, "status": "public"}, "status must be one of"),
        ({**REVIEWED_OPENNESS, "licence": "MIT"}, "unexpected fields"),
        ({**REVIEWED_OPENNESS, "code_license": ""}, "code_license must be"),
        ({**REVIEWED_OPENNESS, "evidence": "https://example.com/x"}, "evidence must be a list"),
        ({**REVIEWED_OPENNESS, "evidence": ["ftp://example.com/x"]}, "evidence"),
    ],
)
def test_a_malformed_openness_block_is_rejected(tmp_path, openness, message):
    with pytest.raises(ModelCardRegistryError, match=message):
        load_registry(_registry_with_openness(tmp_path, openness))


def test_shipped_registry_changes_openness_for_reviewed_benchmarks_only():
    # The issue's count: on the shipped corpus, exactly the benchmarks with a
    # reviewed block leave `unknown`.
    from benchmark_radar.benchmark_scores import load_scores
    from benchmark_radar.catalog_reports import normalize_reports

    registry = load_registry(DEFAULT_REGISTRY_PATH)
    reviewed = {str(b["id"]) for b in registry["benchmarks"] if b.get("openness")}
    records = normalize_reports(registry, load_scores(DEFAULT_SCORES_PATH))["source_records"]
    changed = {
        record["source_benchmark_id"]
        for record in records
        if record["openness"]["status"] != "unknown"
    }
    assert (
        changed
        == reviewed
        == {
            "ai_professions_prompt_benchmark",
            "confidencebench",
            "continual_arc",
            "deepshop",
            "frontierai4s",
            "limbo",
            "openphysics_bench",
            "openphysics_bench_lite",
            "roadmapbench",
            "webtailbench",
        }
    )


@pytest.mark.parametrize("placeholder", ["unknown", "none", "none_found", "other", "NOASSERTION"])
def test_license_placeholders_read_as_no_established_license(tmp_path, placeholder):
    # Codex review on #1358: the OpenCompass records treat these values as
    # no licence, so a model-report record must too, or one catalog field
    # would mean different things depending on the source.
    openness = {**REVIEWED_OPENNESS, "code_license": placeholder, "data_license": placeholder}
    board = adoption_rank(load_registry(_registry_with_openness(tmp_path, openness)))
    alpha = next(entry for entry in board["entries"] if entry["benchmark_id"] == "alpha")
    assert alpha["openness"]["code_license"] is None
    assert alpha["openness"]["data_license"] is None
    expected_note = "file_present_unparsed" if placeholder == "NOASSERTION" else None
    assert alpha["openness"]["code_license_note"] == expected_note
    assert alpha["openness"]["data_license_note"] == expected_note


def test_reviewed_licenses_take_spdx_casing(tmp_path):
    openness = {**REVIEWED_OPENNESS, "code_license": "mit", "data_license": "cc-by-4.0"}
    board = adoption_rank(load_registry(_registry_with_openness(tmp_path, openness)))
    alpha = next(entry for entry in board["entries"] if entry["benchmark_id"] == "alpha")
    assert (alpha["openness"]["code_license"], alpha["openness"]["data_license"]) == (
        "MIT",
        "CC-BY-4.0",
    )


def test_an_evaluation_paper_is_citable_but_never_an_adopter(tmp_path):
    # A third party's paper scoring other labs' models (benchmark-radar-paper#125)
    # must not add a lab or an adoption, but its score rows need a document to cite.
    paper = {
        "id": "third_party_eval",
        "name": "A third-party evaluation",
        "publisher": "Some Lab",
        "document_type": "evaluation_paper",
        "url": "https://example.com/eval-paper",
        "benchmarks": ["beta"],
    }
    path = write_registry(tmp_path, minimal_registry(source_documents=[paper]))
    entries = {e["benchmark_id"]: e for e in adoption_rank(load_registry(path))["entries"]}

    assert entries["beta"]["organization_count"] == 1

    paper["document_type"] = "technical_report"
    path = write_registry(tmp_path, minimal_registry(source_documents=[paper]))
    with pytest.raises(ModelCardRegistryError, match="non-adoption document_type"):
        load_registry(path)


def test_model_kind_and_release_id_validate_and_propagate(tmp_path):
    document = minimal_registry()
    document["model_cards"][0]["release_id"] = "org_one_v1"
    document["model_cards"].append(
        {
            "id": "org_one_paper",
            "organization": "Org One",
            "model": "One",
            "release_id": "org_one_v1",
            "document_type": "technical_report",
            "published": "2025-01-15",
            "url": "https://example.com/one-paper",
            "benchmarks": ["alpha"],
        }
    )
    document["model_cards"][1]["model_kind"] = "speech_audio"
    board = adoption_rank(load_registry(write_registry(tmp_path, document)))

    cards = {c["model_card_id"]: c for c in board["model_cards"]}
    assert cards["org_one_card"]["model_kind"] == "language_agent"
    assert cards["org_one_card"]["release_id"] == "org_one_v1"
    assert cards["org_one_paper"]["release_id"] == "org_one_v1"
    assert cards["org_two_card"]["model_kind"] == "speech_audio"
    assert cards["org_two_card"]["release_id"] == "org_two_card"

    alpha = next(e for e in board["entries"] if e["benchmark_id"] == "alpha")
    adopters = {a["model_card_id"]: a for a in alpha["adopters"]}
    assert adopters["org_one_paper"]["release_id"] == "org_one_v1"
    assert adopters["org_two_card"]["model_kind"] == "speech_audio"


def test_model_kind_and_release_id_reject_invalid_values(tmp_path):
    bad_kind = minimal_registry()
    bad_kind["model_cards"][0]["model_kind"] = "video_only"
    with pytest.raises(ModelCardRegistryError, match="model_kind"):
        load_registry(write_registry(tmp_path, bad_kind))

    cross_org = minimal_registry()
    cross_org["model_cards"][0]["release_id"] = "shared_release"
    cross_org["model_cards"][1]["release_id"] = "shared_release"
    with pytest.raises(ModelCardRegistryError, match="spans organizations"):
        load_registry(write_registry(tmp_path, cross_org))

    cross_kind = minimal_registry()
    cross_kind["model_cards"][0]["release_id"] = "shared_release"
    cross_kind["model_cards"][1]["organization"] = "Org One"
    cross_kind["model_cards"][1]["release_id"] = "shared_release"
    cross_kind["model_cards"][1]["model_kind"] = "embedding"
    with pytest.raises(ModelCardRegistryError, match="spans model_kinds"):
        load_registry(write_registry(tmp_path, cross_kind))


def test_shipped_registry_records_non_language_kinds_and_multi_document_releases():
    board = build_adoption_rank(DEFAULT_REGISTRY_PATH)
    non_language = {
        c["model_card_id"]: c["model_kind"]
        for c in board["model_cards"]
        if c["model_kind"] != "language_agent"
    }
    assert len(non_language) >= 12
    assert non_language["issen_eot_v1_3_model_card"] == "speech_audio"
    assert {"speech_audio", "embedding", "image_video"} <= set(non_language.values())
    by_release: dict[str, list[str]] = {}
    for card in board["model_cards"]:
        by_release.setdefault(card["release_id"], []).append(card["model_card_id"])
    multi = {rid: sorted(ids) for rid, ids in by_release.items() if len(ids) > 1}
    assert multi == {
        "deepseek_v4": ["deepseek_v4_model_card", "deepseek_v4_technical_report"],
        "openai_gpt_5_6": ["openai_gpt_5_6_release", "openai_gpt_5_6_system_card"],
        "zai_glm_5": ["zai_glm_5_model_card", "zai_glm_5_paper"],
        # Imported launches split into their post and second document (#1698).
        "jw_anthropic_claude_fable_5_1_claude_mythos_5_1": [
            "anthropic_claude_fable_5_1_mythos_5_1_system_card",
            "jw_anthropic_claude_fable_5_1_claude_mythos_5_1",
        ],
        "jw_anthropic_claude_haiku_5_5": [
            "anthropic_claude_haiku_5_5_system_card",
            "jw_anthropic_claude_haiku_5_5",
        ],
        "jw_anthropic_claude_opus_4_6": [
            "anthropic_claude_opus_4_6_system_card",
            "jw_anthropic_claude_opus_4_6",
        ],
        "jw_anthropic_claude_opus_4_7": [
            "anthropic_claude_opus_4_7_system_card",
            "jw_anthropic_claude_opus_4_7",
        ],
        "jw_anthropic_claude_opus_4_8": [
            "anthropic_claude_opus_4_8_system_card",
            "jw_anthropic_claude_opus_4_8",
        ],
        "jw_anthropic_claude_opus_5_5": [
            "anthropic_claude_opus_5_5_system_card",
            "jw_anthropic_claude_opus_5_5",
        ],
        "jw_anthropic_claude_sonnet_5": [
            "anthropic_claude_sonnet_5_system_card",
            "jw_anthropic_claude_sonnet_5",
        ],
        "jw_anthropic_claude_sonnet_5_5": [
            "anthropic_claude_sonnet_5_5_system_card",
            "jw_anthropic_claude_sonnet_5_5",
        ],
        "jw_deepseek_deepseek_ocr_2": [
            "deepseek_ocr_2_paper",
            "jw_deepseek_deepseek_ocr_2",
        ],
        "jw_google_gemini_3_5_flash": [
            "google_gemini_3_5_flash_model_card",
            "jw_google_gemini_3_5_flash",
        ],
        "jw_google_gemini_3_7_flash": [
            "google_gemini_3_7_flash_model_card",
            "jw_google_gemini_3_7_flash",
        ],
        "jw_meta_muse_wonder_muse_wonder_full": [
            "jw_meta_muse_wonder_muse_wonder_full",
            "meta_muse_wonder_model_card",
        ],
        "jw_nvidia_nemotron_3_ultra": [
            "jw_nvidia_nemotron_3_ultra",
            "nvidia_nemotron_3_ultra_model_card",
        ],
        "jw_openai_gpt_5_4_gpt_5_4_pro": [
            "jw_openai_gpt_5_4_gpt_5_4_pro",
            "openai_gpt_5_4_thinking_system_card",
        ],
        "jw_openai_gpt_5_5_gpt_5_5_pro": [
            "jw_openai_gpt_5_5_gpt_5_5_pro",
            "openai_gpt_5_5_system_card",
        ],
        "jw_openai_gpt_6_1_sol": [
            "jw_openai_gpt_6_1_sol",
            "openai_gpt_6_1_sol_release_post",
        ],
        "jw_openai_gpt_6_1_terra": [
            "jw_openai_gpt_6_1_terra",
            "openai_gpt_6_1_terra_system_card",
        ],
        "jw_openai_gpt_6_astra": [
            "jw_openai_gpt_6_astra",
            "openai_gpt_6_astra_system_card",
        ],
        "jw_reflection_ai_beam": [
            "jw_reflection_ai_beam",
            "reflection_beam_model_card",
        ],
        "jw_thinking_machines_lab_inkling": [
            "jw_thinking_machines_lab_inkling",
            "thinking_machines_inkling_model_card",
        ],
        "jw_thinking_machines_lab_inkling_2_small": [
            "jw_thinking_machines_lab_inkling_2_small",
            "thinking_machines_inkling_2_small_model_card",
        ],
        "jw_thinking_machines_lab_inkling_small": [
            "jw_thinking_machines_lab_inkling_small",
            "thinking_machines_inkling_small_model_card",
        ],
        "jw_xai_grok_4_6": [
            "jw_xai_grok_4_6",
            "xai_grok_4_6_model_card",
        ],
        "jw_xai_grok_4_7": [
            "jw_xai_grok_4_7",
            "xai_grok_4_7_model_card",
        ],
    }
