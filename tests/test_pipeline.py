from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from benchmark_radar.models import ProducerHealth, RadarItem, SourceHealth
from benchmark_radar.pipeline import (
    _score_and_select,
    apply_watchlist,
    assert_no_boilerplate_summaries,
    canonical_url,
    deduplicate,
    flag_repeated_summaries,
    normalized_title,
    run_pipeline,
    score_item,
    simulate_backfill,
)

WATCHLIST = [
    {"name": "MLE-bench", "aliases": ["mlebench", "mle-bench"], "note": "ML engineering tasks."},
    {"name": "PaperBench", "aliases": ["paperbench"], "note": "Paper replication."},
]


def item(**overrides):
    values = {
        "source": "arXiv",
        "source_id": "1234.5678",
        "title": "A New LLM Evaluation Benchmark",
        "url": "https://arxiv.org/abs/1234.5678",
        "published_at": datetime(2026, 7, 27, tzinfo=UTC),
        "summary": "We release a benchmark dataset for language model evaluation.",
    }
    values.update(overrides)
    return RadarItem(**values)


def test_url_canonicalization_removes_tracking():
    assert (
        canonical_url("HTTPS://Example.COM/a/?utm_source=x&keep=y")
        == "https://example.com/a?keep=y"
    )


def test_title_normalization():
    assert normalized_title("  New: AI-Bench! ") == "new ai bench"


def test_a_missing_title_does_not_abort_the_whole_collection():
    # The 2026-08-08 daily run died here: one OpenAlex row with a null title
    # raised AttributeError inside deduplicate() and threw away every other
    # source's evidence for the day. Connectors reject untitled records, but
    # one slipping through must not be fatal to the entire run.
    assert normalized_title(None) == ""
    untitled = item(title=None, source_id="w1", url="https://openalex.org/W1")
    healthy = item(source_id="w2", url="https://openalex.org/W2", title="Real title")
    assert [record.title for record in deduplicate([untitled, healthy])] == [None, "Real title"]


def test_an_untitled_record_never_reaches_publication():
    # Surviving dedup is not enough: report._escape() raises on None, so an
    # untitled record that scored well would move the same crash from
    # collection to publication. It has to leave the funnel entirely.
    from benchmark_radar.report import _escape

    with pytest.raises(AttributeError):
        _escape(None)

    published, selection = _score_and_select(
        [
            _fresh(source_id="untitled", title=None),
            _fresh(source_id="keep", title="A New Benchmark Dataset For Evaluation"),
        ],
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=2,
        suppressed_count=0,
    )

    assert [record.title for record in published] == ["A New Benchmark Dataset For Evaluation"]
    assert all(record.title for record in published)

    # The drop is billed to its own counter, not silently to dedupe, or the
    # funnel would report a connector bug as ordinary duplicate removal.
    assert selection["suppressed_untitled"] == 1
    assert selection["fetched"] - selection["suppressed_untitled"] == selection["deduplicated"]


def test_a_healthy_run_reports_no_untitled_suppression():
    selection = _select([_fresh(source_id="keep", title="A New Benchmark Dataset For Evaluation")])

    assert selection["suppressed_untitled"] == 0


def test_dedupe_merges_cross_source_urls():
    first = item()
    second = item(source="GitHub", source_id="org/repo", url="https://github.com/org/repo")
    result = deduplicate([first, second])
    assert len(result) == 1
    assert result[0].artifact_urls == ["https://github.com/org/repo"]


def test_scoring_is_explainable_and_bounded():
    taxonomy = {
        "benchmark": ["benchmark"],
        "evaluation": ["evaluation"],
        "dataset": ["dataset"],
    }
    scored = score_item(item(), taxonomy, datetime(2026, 7, 27, 1, tzinfo=UTC))
    assert scored.categories == ["benchmark", "evaluation", "dataset"]
    assert 0 <= scored.total_score <= 100
    assert any("Matched:" in reason for reason in scored.rationale)


def test_source_native_tags_survive_scoring_and_a_cross_source_merge():
    """Issue #380: the XBsleepy digest attaches its own capability themes, and
    `score_item` used to assign `item.categories` wholesale, so the tags a
    connector promised were gone before a snapshot was ever written. A
    connector-level test passes either way, hence this one."""
    taxonomy = {"benchmark": ["benchmark"]}
    now = datetime(2026, 9, 10, tzinfo=UTC)
    digest = {
        "source": "XBsleepy",
        "source_id": "xbsleepy:2609.11115",
        "title": "Benchmark Radar: A Living Database for AI Benchmarks",
        "url": "https://arxiv.org/abs/2609.11115v1",
        "summary": "We present a living database of AI benchmarks.",
        "published_at": datetime(2026, 9, 9, 18, tzinfo=UTC),
        "updated_at": datetime(2026, 9, 9, 18, tzinfo=UTC),
    }
    tags = ["xbsleepy:coding", "xbsleepy:planning"]

    tagged = score_item(item(**digest, source_tags=tags), taxonomy, now)
    untagged = score_item(item(**digest), taxonomy, now)

    assert tagged.source_tags == tags
    assert tagged.categories == ["benchmark"]
    # A source's own tag is provenance, not a keyword match: it must not earn
    # relevance, or a connector could score itself into the corpus.
    assert tagged.relevance_score == untagged.relevance_score

    # The same paper also arrives from arXiv, newer, so dedup keeps that copy
    # and drops the digest row. The themes must not leave with it.
    arxiv_copy = item(
        title=digest["title"],
        url="https://arxiv.org/abs/2609.11115",
        published_at=now,
        updated_at=now,
    )
    merged = deduplicate([arxiv_copy, tagged])

    assert len(merged) == 1
    assert merged[0].source_tags == tags
    assert merged[0].contributing_sources == ["XBsleepy", "arXiv"]
    # And they are on the record a snapshot serializes.
    assert merged[0].to_dict()["source_tags"] == tags


def test_agentic_taxonomy_requires_a_scoped_phrase_not_a_bare_word():
    """Regression for issue #52/#57: a bare 'agent' term would match almost
    every 2026 ML paper's related work, the same failure issue #51 hit with
    bare 'benchmark'/'evaluation'. The taxonomy phrase must name an agent
    benchmark/eval itself."""
    taxonomy = {"agentic": ["agent benchmark", "agentic evaluation"]}
    matched = score_item(
        item(
            title="AgentBench-Pro",
            summary="We introduce a new agent benchmark for tool-use reasoning.",
        ),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    unmatched = score_item(
        item(
            title="Scaling Transformers",
            summary="Our agent uses a transformer trained on web-scale data.",
        ),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert matched.categories == ["agentic"]
    assert unmatched.categories == []


AGENTIC_RULE = {
    "within": 15,
    "any_of": ["agent", "agents", "agentic"],
    "near": ["benchmark", "evaluation", "evaluating", "leaderboard", "harness", "bench"],
    "exclude": r"\b(?:position:|survey)",
}


def test_agentic_proximity_rule_matches_non_adjacent_phrasing():
    """Regression for issue #52: the adjacent-phrase list scored 21.7% recall
    because real titles put the agent noun last and interpose qualifiers.
    Neither 'agent benchmark' nor 'benchmark for agent' appears in this title,
    which is the single most common shape in the corpus."""
    scored = score_item(
        item(
            title="DBA-Bench: A Production-Fidelity Benchmark for LLM-Based Database Agents",
            summary="",
        ),
        {"agentic": AGENTIC_RULE},
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert scored.categories == ["agentic"]


def test_agentic_proximity_rule_splits_hyphenated_repository_names():
    """A repository carries its whole description in one hyphenated slug, so
    splitting on whitespace alone hid six real agentic artifacts."""
    scored = score_item(
        item(title="solsticestudioai/agent-failure-atlas-benchmark", summary=""),
        {"agentic": AGENTIC_RULE},
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert scored.categories == ["agentic"]


def test_agentic_proximity_rule_still_rejects_bare_agent_mentions():
    """Issue #51's lesson survives the widening: an artifact that merely
    mentions an agent, with no evaluation noun anywhere near it, must not be
    tagged agentic."""
    scored = score_item(
        item(
            title="Scaling Transformers",
            summary="Our agent uses a transformer trained on web-scale data.",
        ),
        {"agentic": AGENTIC_RULE},
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert scored.categories == []


def test_agentic_proximity_rule_excludes_surveys_and_position_papers():
    """The residual false positives were artifacts that survey or build agents
    rather than evaluate them."""
    scored = score_item(
        item(
            title="Position: Evaluation Scores Are Perishable Knowledge Claims",
            summary="We argue that agent benchmark scores decay.",
        ),
        {"agentic": AGENTIC_RULE},
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert scored.categories == []


def test_phrase_terms_do_not_match_inside_a_longer_word():
    """Regression: bare `corpora` matched inside "incorporates" and
    "corporate", tagging unrelated artifacts as datasets. This is the same
    bare-substring failure mode issue #51 raised."""
    taxonomy = {"dataset": ["corpora$"]}
    inside_word = score_item(
        item(title="LowAux-RDNet", summary="The framework incorporates metallic-aware modeling."),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    standalone = score_item(
        item(title="KletterMix", summary="We release two German pretraining corpora."),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert inside_word.categories == []
    assert standalone.categories == ["dataset"]


def test_stem_terms_keep_matching_their_inflections():
    """The right edge stays open without a trailing `$`, because `evaluat` is
    deliberately a stem covering "evaluating" and "evaluated"."""
    taxonomy = {"evaluation": ["evaluat"]}
    for summary in ("We are evaluating agents.", "The model was evaluated.", "An evaluation."):
        scored = score_item(
            item(title="Study", summary=summary),
            taxonomy,
            datetime(2026, 7, 27, 1, tzinfo=UTC),
        )
        assert scored.categories == ["evaluation"], summary


def test_agentic_exclusion_targets_the_genre_not_the_subject():
    """A bare `survey` in the exclusion would drop a real agent benchmark
    about survey responses, which is an active evaluation area."""
    rule = {
        **AGENTIC_RULE,
        "exclude": r"(?:^|: )(?:position:|a survey|survey of|scoping review)|\bwe survey\b",
    }
    genre = score_item(
        item(title="A Survey of LLM Agent Benchmarks", summary=""),
        {"agentic": rule},
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    subject = score_item(
        item(
            title="When Synthetic Users Fail: A Benchmark of LLM-Simulated Survey Response",
            summary="We evaluate agents answering survey questions.",
        ),
        {"agentic": rule},
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert genre.categories == []
    assert subject.categories == ["agentic"]


def test_taxonomy_still_accepts_plain_phrase_lists():
    """The three categories measured as working keep their exact semantics, so
    both config shapes must stay supported."""
    scored = score_item(
        item(title="A new benchmark", summary="We release a dataset."),
        {"benchmark": ["benchmark"], "dataset": ["dataset"]},
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert scored.categories == ["benchmark", "dataset"]


def test_templated_summaries_fail_the_run():
    """Regression: 26/30 records once shared 'Dataset repository updated on
    Hugging Face.', which told the reader nothing and inflated relevance
    because score_item reads `summary`."""
    templated = [
        item(source_id=f"org/repo-{n}", summary="Dataset repository updated on Hugging Face.")
        for n in range(5)
    ]
    with pytest.raises(RuntimeError, match="templated descriptions"):
        assert_no_boilerplate_summaries(templated)


def test_distinct_and_empty_summaries_are_allowed():
    varied = [item(source_id=f"org/repo-{n}", summary=f"Distinct finding {n}.") for n in range(5)]
    # Many empty summaries are legitimate: those repos published no card.
    varied.extend(item(source_id=f"org/bare-{n}", summary="") for n in range(5))
    assert_no_boilerplate_summaries(varied)


def test_same_owner_upstream_card_bodies_are_allowed():
    from unittest.mock import patch

    from benchmark_radar.sources import fetch_huggingface

    description = (
        "Model-comparison table for this task: one row per evaluated model, written by\n"
        "push_results_table in src/eval/utilities.py. Per-sample predictions are in\n"
        "per_sample/.\n"
    )
    rows = [
        {
            "id": f"bdatm-project/evaluation-results-task{task}",
            "createdAt": "2026-09-06T21:21:35Z",
            "lastModified": "2026-10-04T10:00:00Z",
            "description": description,
        }
        for task in (1, 2, 3)
    ]
    with patch("benchmark_radar.sources.get_json", return_value=rows):
        records = fetch_huggingface(
            {"kinds": ["datasets"], "searches": ["evaluation"]},
            datetime(2026, 10, 3, tzinfo=UTC),
            10,
        )

    assert len(records) == 3
    assert all(record.summary for record in records)
    assert_no_boilerplate_summaries(records)


@pytest.mark.parametrize(
    "invalid_evidence", ["missing", "rewritten", "short", "owner", "source", "suite", "unnumbered"]
)
def test_repeated_summaries_still_require_same_owner_card_bodies(invalid_evidence):
    summary = "Measurements for three evaluation tasks."
    records = [
        item(
            source="Hugging Face",
            source_id=f"lab/evaluation-results-task{task}",
            summary=summary,
            raw={"description": summary},
        )
        for task in range(3)
    ]
    if invalid_evidence == "missing":
        records[0].raw = {}
    elif invalid_evidence == "rewritten":
        records[0].raw = {"description": "Different upstream prose."}
    elif invalid_evidence == "short":
        records[0].raw = {"cardData": {"short_description": summary}}
    elif invalid_evidence == "owner":
        records[0].source_id = "other-lab/evaluation-results-task0"
    elif invalid_evidence == "source":
        records[0].source = "GitHub"
    elif invalid_evidence == "suite":
        records[0].source_id = "lab/other-results-task0"
    else:
        for task, record in enumerate(records):
            record.source_id = f"lab/unrelated-repo-{task}"

    with pytest.raises(RuntimeError, match="templated descriptions"):
        assert_no_boilerplate_summaries(records)


def test_a_small_upstream_cluster_warns_instead_of_failing(capsys):
    """Regression: the 2026-10-06 and 2026-10-07 daily runs aborted because three
    unrelated datasets shared the summary 'Original synthetic data for testing
    ML evaluation assumptions.' Three records must not cost the whole snapshot."""
    shared = "Original synthetic data for testing ML evaluation assumptions."
    records = [
        _fresh(
            source="Hugging Face",
            source_id=f"uploader-{n}/synthetic-{n}",
            title=f"Synthetic Evaluation Dataset {n}",
            summary=shared,
        )
        for n in range(3)
    ]
    records.extend(
        _fresh(source_id=f"distinct-{n}", title=f"Distinct Benchmark {n}", summary=f"Finding {n}.")
        for n in range(3)
    )

    published, selection = _score_and_select(
        records,
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=len(records),
        suppressed_count=0,
    )

    assert selection["summaries_repeated"] == 3
    assert selection["deduplicated"] == 6
    assert selection["published"] == 6
    repeated = [record for record in published if record.source == "Hugging Face"]
    assert len(repeated) == 3
    assert all(record.summary == shared for record in repeated)
    assert "::warning title=Repeated summaries::3 records" in capsys.readouterr().out


def test_repeated_text_keeps_the_categories_it_earned():
    """The shared card text may be a record's only taxonomy signal. Dropping it
    would leave the record uncategorized and remove it from the snapshot."""
    records = [
        _fresh(
            source="Hugging Face",
            source_id=f"lab/opaque-{n}",
            title=f"Opaque Repo {n}",
            summary="A benchmark for code agents.",
        )
        for n in range(3)
    ]

    published, selection = _score_and_select(
        records,
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=len(records),
        suppressed_count=0,
    )

    assert selection["summaries_repeated"] == 3
    assert len(published) == 3
    assert all(record.categories == ["benchmark"] for record in published)


def test_a_systemic_template_still_fails_the_run():
    templated = [
        item(source_id=f"org/repo-{n}", summary="Dataset repository updated on Hugging Face.")
        for n in range(26)
    ]
    templated.extend(item(source_id=f"org/real-{n}", summary=f"Finding {n}.") for n in range(4))
    with pytest.raises(RuntimeError, match="templated descriptions"):
        flag_repeated_summaries(templated)


def test_several_small_clusters_are_not_mistaken_for_a_template():
    records = [
        item(source_id=f"org/{size}-{n}", summary=f"Shared card text {size}.")
        for size in (4, 3, 3)
        for n in range(size)
    ]
    records.extend(item(source_id=f"org/real-{n}", summary=f"Finding {n}.") for n in range(20))

    assert flag_repeated_summaries(records) == 10


def test_a_healthy_run_flags_nothing():
    assert (
        _select([_fresh(source_id="keep", summary="One distinct finding.")])["summaries_repeated"]
        == 0
    )


def test_boilerplate_summary_cannot_earn_relevance():
    """The old template contained taxonomy words, so every Hugging Face record
    scored a free `dataset` category regardless of its content."""
    taxonomy = {"benchmark": ["benchmark"], "dataset": ["dataset"]}
    bare = score_item(
        item(source="Hugging Face", title="Weyaxi/followers-leaderboard", summary=""),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    assert "dataset" not in bare.categories


def test_low_value_follower_leaderboard_is_explicitly_demoted():
    taxonomy = {"benchmark": ["leaderboard"], "dataset": ["dataset"]}
    low_value = score_item(
        item(
            source="Hugging Face",
            source_id="Weyaxi/followers-leaderboard",
            title="Weyaxi/followers-leaderboard",
            summary="Follower Leaderboard's History Dataset.",
        ),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    real_release = score_item(
        item(
            source="Hugging Face",
            source_id="org/model-eval",
            title="Model Evaluation Leaderboard",
            summary="Dataset of verified model evaluation results.",
        ),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )

    assert low_value.relevance_score == 0
    assert real_release.relevance_score == 50
    assert real_release.total_score > low_value.total_score
    assert any("Demoted: follower-count leaderboard" in reason for reason in low_value.rationale)


def test_sponsor_bait_resource_listing_is_suppressed():
    taxonomy = {"dataset": ["dataset"]}
    spam = score_item(
        item(
            source="GitHub",
            source_id="lonlonago/a-large-scale-fish-taxonomy-dataset",
            title="lonlonago/a-large-scale-fish-taxonomy-dataset",
            summary="Dataset / resource listing. Sponsor to obtain the full data files.",
        ),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )

    assert spam.relevance_score == 0
    assert "sponsor-bait resource listing" in spam.suppression_reasons


def test_paper_supplements_are_demoted_never_removed():
    """Issue #936: a deposited supplement ranks lower but stays listed, because some
    carry the benchmark itself; a filtered benchmark is worse than a flagged
    non-benchmark (principle.md). A benchmark whose summary mentions its own
    supplementary material is not touched."""
    taxonomy = {"benchmark": ["benchmark"], "dataset": ["dataset"]}
    now = datetime(2026, 7, 27, 1, tzinfo=UTC)
    summary = "Benchmark dataset tables."
    plain = score_item(item(source="Zenodo", title="Tables", summary=summary), taxonomy, now)
    supplements = [
        "Supplementary Tables S1-S9 and Figure S1, with details of the dataset split",
        'Supporting data for "Agentic design of continuous flow processes"',
        "Supplementary Materials and Dataset for: Digital and AI Tool Adoption",
        "Supporting Information for: From Systematic Review to Framework",
        # Zenodo 23422773, 2026-10-21: 66 clinical cases, prompts and metric code.
        "Supplementary Material — Reliability Evaluation of Open-Weight Large Language "
        "Models for Clinical Diagnosis Assistance",
    ]
    for title in supplements:
        scored = score_item(item(source="Zenodo", title=title, summary=summary), taxonomy, now)
        assert scored.suppression_reasons == [], title
        assert scored.relevance_score == plain.relevance_score - 30, title
    for title, kept_summary in (
        ("TableBench: a benchmark dataset", "See the supplementary material for the full card."),
        ("A benchmark of supplementary data quality", "Benchmark dataset."),
    ):
        kept = score_item(item(title=title, summary=kept_summary), taxonomy, now)
        untouched = score_item(item(title=title, summary="Benchmark dataset."), taxonomy, now)
        assert kept.relevance_score == untouched.relevance_score, title


def test_structural_signals_demote_thin_provenance_without_semantic_guessing():
    taxonomy = {"benchmark": ["benchmark"], "evaluation": ["evaluation"]}
    thin = score_item(
        item(summary="", authors=[], organizations=[], artifact_urls=[], metrics={}),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )
    described = score_item(
        item(summary="A source-authored benchmark description."),
        taxonomy,
        datetime(2026, 7, 27, 1, tzinfo=UTC),
    )

    assert described.relevance_score - thin.relevance_score == 15
    assert thin.suppression_reasons == []
    assert any("Structural demotion: title-only provenance" in reason for reason in thin.rationale)


def test_structural_gate_sets_a_suppression_reason_and_is_counted_by_the_funnel():
    no_source_url = item(url="")
    published, selection = _score_and_select(
        [no_source_url],
        {
            "radar": {
                "lookback_hours": 48,
                "max_items_per_source": 10,
                "minimum_score": 0,
            },
            "taxonomy": {"benchmark": ["benchmark"]},
        },
        now=datetime(2026, 7, 27, 1, tzinfo=UTC),
        fetched_count=1,
        suppressed_count=0,
    )

    assert published == []
    assert no_source_url.suppression_reasons == ["missing primary source URL"]
    assert selection["suppressed_low_value"] == 1
    assert selection["eligible"] == 0


def test_recency_uses_the_configured_collection_window():
    taxonomy = {"benchmark": ["benchmark"]}
    published = datetime(2026, 7, 27, tzinfo=UTC)

    halfway = score_item(
        item(published_at=published),
        taxonomy,
        published + timedelta(hours=24),
        lookback_hours=48,
    )
    expired = score_item(
        item(published_at=published),
        taxonomy,
        published + timedelta(hours=48),
        lookback_hours=48,
    )

    assert halfway.recency_score == 50
    assert expired.recency_score == 0


def test_update_driven_recency_is_discounted_and_rescore_is_idempotent():
    taxonomy = {"benchmark": ["benchmark"]}
    now = datetime(2026, 7, 27, 12, tzinfo=UTC)
    activity_at = now - timedelta(hours=12)
    announcement = score_item(
        item(published_at=activity_at, event_kind="released"),
        taxonomy,
        now,
        lookback_hours=48,
    )
    replacement = item(
        published_at=activity_at - timedelta(days=30),
        updated_at=activity_at,
        event_kind="updated",
    )
    score_item(replacement, taxonomy, now, lookback_hours=48)
    score_item(replacement, taxonomy, now, lookback_hours=48)

    assert announcement.recency_score == 75
    assert replacement.recency_score == 37.5
    assert replacement.rationale.count("Recency discount: updated event ×0.5") == 1


def test_visualization_companion_is_suppressed_from_pipeline(monkeypatch):
    companion = item(
        source="Hugging Face",
        source_id="org/leaderboard-cases",
        title="Leaderboard Case Assets",
        summary=(
            "This dataset stores compact browser assets and is a visualization "
            "companion, not an evaluation dataset."
        ),
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "huggingface",
        lambda config, since, limit: [companion],
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {
            "benchmark": ["leaderboard"],
            "evaluation": ["evaluation"],
            "dataset": ["dataset"],
        },
        "sources": {"huggingface": {"enabled": True, "required": True}},
    }

    run = run_pipeline(config, datetime(2026, 7, 27, tzinfo=UTC))

    assert run.items == []
    assert run.selection["suppressed_low_value"] == 1


def test_watchlist_matches_aliases_across_fields():
    by_title = item(title="PaperBench: replicating research")
    by_source_id = item(source="GitHub", source_id="openai/mle-bench", title="openai/mle-bench")
    unrelated = item(title="An unrelated corpus release")

    tagged = apply_watchlist([by_title, by_source_id, unrelated], WATCHLIST)

    assert [record.watchlist for record in tagged] == ["PaperBench", "MLE-bench", None]
    assert tagged[0].watchlist_note == "Paper replication."
    assert "Watchlist: PaperBench" in tagged[0].rationale


def test_watchlist_ignores_passing_mentions_in_the_summary():
    # A watchlisted name inside an abstract is related work, not a release.
    mention = item(
        title="A survey of agent evaluation practice",
        summary="We compare against PaperBench and other suites.",
    )

    assert apply_watchlist([mention], WATCHLIST)[0].watchlist is None


def test_watchlist_matches_on_word_boundaries_and_separators():
    spaced = item(title="MLE bench results", source_id="a/b")
    underscored = item(title="mle_bench harness", source_id="a/c")
    embedded = item(title="Nonmlebenchmarking of models", source_id="a/d")

    tagged = apply_watchlist([spaced, underscored, embedded], WATCHLIST)

    assert [record.watchlist for record in tagged] == ["MLE-bench", "MLE-bench", None]


def test_watchlist_does_not_alter_scores():
    taxonomy = {"benchmark": ["benchmark"]}
    scored = score_item(item(title="PaperBench"), taxonomy, datetime(2026, 7, 27, tzinfo=UTC))
    before = scored.total_score

    apply_watchlist([scored], WATCHLIST)

    assert scored.watchlist == "PaperBench"
    assert scored.total_score == before


def test_watchlist_record_publishes_below_threshold(monkeypatch):
    # Named artifacts are published even when the generic score would drop them.
    tracked = item(title="mlebench release", summary="", source="GitHub", source_id="o/mlebench")
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        lambda config, since, limit: [tracked],
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 99,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"github": {"enabled": True, "required": True}},
        "watchlist": WATCHLIST,
    }

    run = run_pipeline(config, datetime(2026, 7, 27, tzinfo=UTC))

    assert [record.watchlist for record in run.items] == ["MLE-bench"]


def test_all_eligible_records_are_retained_without_a_snapshot_cap(monkeypatch):
    records = [
        item(
            source="GitHub",
            source_id=f"org/repo{index}",
            title=f"A distinct benchmark repository number {index}",
            url=f"https://github.com/org/repo{index}",
            summary=f"Benchmark suite number {index} for language model evaluation.",
        )
        for index in range(5)
    ]
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        lambda config, since, limit: records,
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 2,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"github": {"enabled": True, "required": True}},
    }

    run = run_pipeline(config, datetime(2026, 7, 27, tzinfo=UTC))

    assert run.selection["fetched"] == 5
    assert run.selection["eligible"] == 5
    assert run.selection["published"] == 5
    assert len(run.items) == 5


def test_pipeline_quarantines_future_dated_records_before_scoring(monkeypatch):
    current = item(
        source="GitHub",
        source_id="org/current",
        url="https://github.com/org/current",
        published_at=datetime(2026, 7, 27, 11, tzinfo=UTC),
    )
    future = item(
        source="GitHub",
        source_id="org/future",
        url="https://github.com/org/future",
        published_at=datetime(2050, 1, 1, tzinfo=UTC),
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        lambda config, since, limit: [current, future],
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"github": {"enabled": True, "required": True}},
    }

    run = run_pipeline(config, datetime(2026, 7, 27, 12, tzinfo=UTC))

    assert [record.source_id for record in run.items] == ["org/current"]
    assert run.health[0].item_count == 1
    assert run.health[0].error == "Discarded 1 future-dated record(s)"
    assert run.selection["fetched"] == 2
    assert run.selection["suppressed_future_dated"] == 1


def test_pipeline_keeps_a_record_one_local_day_ahead_in_utc_plus_eight(monkeypatch):
    # #907: a record carrying its uploader's next calendar day in UTC+8 is
    # current, not future-dated, and must not leave the corpus.
    ahead = item(
        source="Hugging Face",
        source_id="org/ahead",
        url="https://huggingface.co/datasets/org/ahead",
        published_at=datetime(2026, 10, 21, 0, tzinfo=UTC),
    )
    pipeline = __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"])
    monkeypatch.setitem(pipeline.SOURCE_FETCHERS, "huggingface", lambda c, s, n: [ahead])
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"huggingface": {"enabled": True, "required": True}},
    }

    run = run_pipeline(config, datetime(2026, 10, 20, 17, tzinfo=UTC))

    assert [record.source_id for record in run.items] == ["org/ahead"]
    assert run.health[0].error is None
    assert run.selection["suppressed_future_dated"] == 0


def test_pipeline_accounts_for_future_records_rejected_inside_a_connector(monkeypatch):
    current = item(
        source="Hugging Face",
        source_id="org/current",
        published_at=datetime(2026, 7, 27, 11, tzinfo=UTC),
    )

    def fetch(config, since, limit):
        config["_future_rejections"] = 1
        return [current]

    pipeline = __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"])
    monkeypatch.setitem(pipeline.SOURCE_FETCHERS, "huggingface", fetch)
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"huggingface": {"enabled": True, "required": True}},
    }

    run = run_pipeline(config, datetime(2026, 7, 27, 12, tzinfo=UTC))

    assert run.health[0].item_count == 1
    assert run.health[0].error == "Discarded 1 future-dated record(s)"
    assert run.selection["fetched"] == 2
    assert run.selection["suppressed_future_dated"] == 1


def test_optional_source_failure_streak_persists_and_resets(monkeypatch):
    pipeline = __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"])

    def fail(config, since, limit):
        raise RuntimeError("upstream unavailable")

    monkeypatch.setitem(pipeline.SOURCE_FETCHERS, "optional_fixture", fail)
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"optional_fixture": {"enabled": True}},
    }
    previous = None
    for hour in range(3):
        run = run_pipeline(
            config,
            datetime(2026, 7, 27, hour, tzinfo=UTC),
            previous_snapshot=previous,
        )
        previous = {"discovery_state": run.discovery_state}

    assert run.discovery_state["source_failure_streaks"] == {'["evidence","optional_fixture"]': 3}

    monkeypatch.setitem(pipeline.SOURCE_FETCHERS, "optional_fixture", lambda c, s, limit: [])
    recovered = run_pipeline(
        config,
        datetime(2026, 7, 27, 4, tzinfo=UTC),
        previous_snapshot=previous,
    )
    assert recovered.discovery_state["source_failure_streaks"] == {}


def test_attention_failure_participates_in_persistent_streaks(monkeypatch):
    pipeline = __import__("benchmark_radar.pipeline", fromlist=["fetch_attention_feeds"])
    monkeypatch.setattr(
        pipeline,
        "fetch_attention_feeds",
        lambda *args, **kwargs: (
            [],
            [
                SourceHealth(
                    source="Hacker News collector",
                    kind="attention",
                    ok=False,
                    error="HTTP 503",
                )
            ],
            [],
            {},
        ),
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {},
        "attention": {"hacker_news": {"enabled": True}},
    }
    previous = None
    for hour in range(3):
        run = run_pipeline(
            config,
            datetime(2026, 7, 27, hour, tzinfo=UTC),
            previous_snapshot=previous,
        )
        previous = {"discovery_state": run.discovery_state}

    assert run.discovery_state["source_failure_streaks"] == {
        '["attention","Hacker News collector"]': 3
    }


def test_attention_producer_failure_participates_in_persistent_streaks(monkeypatch):
    pipeline = __import__("benchmark_radar.pipeline", fromlist=["fetch_attention_feeds"])
    monkeypatch.setattr(
        pipeline,
        "fetch_attention_feeds",
        lambda *args, **kwargs: (
            [],
            [SourceHealth(source="Fixture feed", kind="attention", ok=True)],
            [
                ProducerHealth(
                    producer="fixture-producer",
                    source="Hacker News",
                    ok=False,
                    error="HTTP 503",
                )
            ],
            {},
        ),
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {},
    }
    previous = {
        "discovery_state": {
            "source_failure_streaks": {'["producer","fixture-producer","Hacker News"]': 2}
        }
    }

    run = run_pipeline(
        config,
        datetime(2026, 7, 27, tzinfo=UTC),
        previous_snapshot=previous,
    )

    assert run.discovery_state["source_failure_streaks"] == {
        '["producer","fixture-producer","Hacker News"]': 3
    }


def test_attention_producer_streaks_do_not_cross_producer_boundaries(monkeypatch):
    pipeline = __import__("benchmark_radar.pipeline", fromlist=["fetch_attention_feeds"])
    monkeypatch.setattr(
        pipeline,
        "fetch_attention_feeds",
        lambda *args, **kwargs: (
            [],
            [],
            [
                ProducerHealth(
                    producer="producer-b",
                    source="Hacker News",
                    ok=False,
                    error="HTTP 503",
                )
            ],
            {},
        ),
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {},
        "sources": {},
    }
    previous = {
        "discovery_state": {
            "source_failure_streaks": {'["producer","producer-a","Hacker News"]': 2}
        }
    }

    run = run_pipeline(
        config,
        datetime(2026, 7, 27, tzinfo=UTC),
        previous_snapshot=previous,
    )

    assert run.discovery_state["source_failure_streaks"] == {
        '["producer","producer-b","Hacker News"]': 1
    }


def test_attention_producer_streak_key_is_unambiguous():
    from benchmark_radar.pipeline import _failure_streak_key

    first = ProducerHealth(producer="a:b", source="c", ok=False)
    second = ProducerHealth(producer="a", source="b:c", ok=False)

    assert _failure_streak_key("producer", first) != _failure_streak_key("producer", second)


def test_funnel_counts_suppressed_arxiv_records_as_fetched(monkeypatch):
    # Source health counts these as fetched, so the funnel must agree rather
    # than reporting zero for a source that plainly returned records.
    seen = item(source_id="2607.12345", updated_at=datetime(2026, 7, 26, 18, tzinfo=UTC))
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "arxiv",
        lambda config, since, limit: [seen],
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"arxiv": {"enabled": True, "required": True}},
    }
    previous = {
        "discovery_state": {
            "arxiv": {
                "2607.12345": {
                    "discovered_at": "2026-07-26T19:00:00+00:00",
                    "last_activity_at": "2026-07-26T18:00:00+00:00",
                }
            }
        }
    }

    run = run_pipeline(config, datetime(2026, 7, 27, tzinfo=UTC), previous_snapshot=previous)

    assert run.items == []
    assert run.health[0].item_count == 1
    assert run.selection["fetched"] == 1
    assert run.selection["suppressed_as_seen"] == 1


def test_funnel_names_watchlist_bypasses_separately(monkeypatch):
    tracked = item(title="mlebench release", summary="", source="GitHub", source_id="o/mlebench")
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        lambda config, since, limit: [tracked],
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 99,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"github": {"enabled": True, "required": True}},
        "watchlist": WATCHLIST,
    }

    run = run_pipeline(config, datetime(2026, 7, 27, tzinfo=UTC))

    assert run.selection["eligible"] == 1
    assert run.selection["watchlisted"] == 1
    assert run.selection["recommended"] == 0


def test_every_required_source_must_return_records(monkeypatch):
    def empty_fetcher(config, since, limit):
        return []

    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "required_fixture",
        empty_fetcher,
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"required_fixture": {"enabled": True, "required": True}},
    }

    with pytest.raises(
        RuntimeError,
        match="required_fixture returned no records",
    ):
        run_pipeline(config, datetime(2026, 7, 27, tzinfo=UTC))


def test_required_source_can_explicitly_allow_empty(monkeypatch):
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "required_fixture",
        lambda config, since, limit: [],
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {
            "required_fixture": {
                "enabled": True,
                "required": True,
                "allow_empty": True,
            }
        },
    }

    run = run_pipeline(config, datetime(2026, 8, 1, tzinfo=UTC))

    assert run.items == []
    assert run.health[0].ok is True
    assert run.health[0].item_count == 0


def test_arxiv_discovery_state_suppresses_unchanged_overlap(monkeypatch):
    unchanged = item(
        source_id="2607.12345",
        updated_at=datetime(2026, 7, 26, 18, tzinfo=UTC),
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "arxiv",
        lambda config, since, limit: [unchanged],
    )
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {"arxiv": {"enabled": True, "required": True}},
    }
    previous = {
        "discovery_state": {
            "arxiv": {
                "2607.12345": {
                    "discovered_at": "2026-07-26T19:00:00+00:00",
                    "last_activity_at": "2026-07-26T18:00:00+00:00",
                }
            }
        }
    }

    run = run_pipeline(
        config,
        datetime(2026, 7, 27, tzinfo=UTC),
        previous_snapshot=previous,
    )

    assert run.items == []
    assert run.health[0].item_count == 1
    assert run.discovery_state["arxiv"]["2607.12345"]["discovered_at"] == (
        "2026-07-26T19:00:00+00:00"
    )


def test_dedupe_merges_short_titles_across_sources():
    # A title under the 24-character threshold used to fall back to a URL key,
    # which can never match across sources, so well-known short-named repos
    # were the ones dedup could not merge.
    repo = item(
        source="GitHub",
        source_id="torchgeo/torchgeo",
        title="torchgeo/torchgeo",
        url="https://github.com/torchgeo/torchgeo",
    )
    mirror = item(
        source="Hugging Face",
        source_id="x/y",
        title="torchgeo/torchgeo",
        url="https://huggingface.co/datasets/x/y",
        artifact_urls=["https://github.com/torchgeo/torchgeo"],
    )
    result = deduplicate([repo, mirror])

    assert len(result) == 1
    assert any("Also found via" in reason for reason in result[0].rationale)


def test_dedupe_matches_on_a_weaker_shared_identifier():
    # The paper resolves to its arXiv id and the repository to its owner/repo,
    # so comparing only the strongest identifier never merges them.
    paper = item(artifact_urls=["https://github.com/org/repo"])
    repo = item(
        source="GitHub",
        source_id="org/repo",
        title="A Completely Different Repository Name",
        url="https://github.com/org/repo",
    )

    assert len(deduplicate([paper, repo])) == 1


def test_dedupe_transitively_absorbs_clusters_joined_by_a_later_bridge():
    paper = item(
        source_id="2608.12345",
        title="A Paper Record With Its Own Distinct Name",
        url="https://arxiv.org/abs/2608.12345",
        published_at=datetime(2026, 8, 5, 12, tzinfo=UTC),
        authors=["Alice"],
    )
    repo = item(
        source="GitHub",
        source_id="example/eval-suite",
        title="Example Evaluation Suite Repository",
        url="https://github.com/example/eval-suite",
        published_at=datetime(2026, 8, 5, 11, tzinfo=UTC),
        organizations=["Example Lab"],
    )
    bridge = item(
        source="Semantic Scholar",
        source_id="S2-bridge",
        title="A Third Source With Different Metadata",
        url="https://www.semanticscholar.org/paper/S2-bridge",
        artifact_urls=[
            "https://arxiv.org/abs/2608.12345",
            "https://github.com/example/eval-suite",
        ],
        published_at=datetime(2026, 8, 5, 10, tzinfo=UTC),
        authors=["Bob"],
    )
    repo_followup = item(
        source="Hugging Face",
        source_id="example/eval-suite-mirror",
        title="A Later Mirror With Yet Another Distinct Name",
        url="https://huggingface.co/datasets/example/eval-suite-mirror",
        artifact_urls=["https://github.com/example/eval-suite"],
        published_at=datetime(2026, 8, 5, 9, tzinfo=UTC),
        authors=["Carol"],
    )

    merged = deduplicate([paper, repo, bridge, repo_followup])

    assert len(merged) == 1
    assert set(merged[0].authors) == {"Alice", "Bob", "Carol"}
    assert merged[0].organizations == ["Example Lab"]
    assert "https://github.com/example/eval-suite" in merged[0].artifact_urls


def test_dedupe_keeps_unrelated_records_apart():
    first = item(
        source_id="1111.2222",
        title="First Distinct Benchmark Paper About Things",
        url="https://arxiv.org/abs/1111.2222",
    )
    second = item(
        source_id="3333.4444",
        title="Second Unrelated Dataset Paper Entirely",
        url="https://arxiv.org/abs/3333.4444",
    )

    assert len(deduplicate([first, second])) == 2


def test_dedupe_preserves_authors_and_summary_from_the_absorbed_copy():
    described = item(
        source="GitHub",
        source_id="org/repo2",
        title="Same Long Title For Merge Testing Purposes",
        url="https://github.com/org/repo2",
        authors=["Alice"],
        organizations=["Example Lab"],
        summary="A real card.",
    )
    bare = item(
        title="Same Long Title For Merge Testing Purposes",
        url="https://arxiv.org/abs/9999.1111",
        source_id="9999.1111",
        summary="",
        authors=["Bob"],
        organizations=["Example University"],
        published_at=datetime(2026, 7, 27, 6, tzinfo=UTC),
    )
    merged = deduplicate([described, bare])[0]

    assert set(merged.authors) == {"Alice", "Bob"}
    assert set(merged.organizations) == {"Example Lab", "Example University"}
    assert merged.summary == "A real card."


def test_dedupe_keeps_metrics_split_by_contributing_source():
    # Issue #841 / Codex P1 on #1171: one pass observes an artifact through
    # arXiv and XBsleepy. The merged record must remember which source
    # reported each metric, or a later same-day revision from the envelope
    # source drops the other contributor's measurement it omits.
    primary = item(
        source_id="2607.0027",
        title="A New Evaluation Benchmark For Merge Testing",
        url="https://arxiv.org/abs/2607.0027",
        metrics={"citations": 12, "stars": 3},
        published_at=datetime(2026, 7, 27, 12, tzinfo=UTC),
        updated_at=datetime(2026, 7, 27, 12, tzinfo=UTC),
    )
    digest = item(
        source="XBsleepy",
        source_id="xbsleepy:2607.0027",
        title="A New Evaluation Benchmark For Merge Testing",
        url="https://xbsleepy.example/2607.0027",
        artifact_urls=["https://arxiv.org/abs/2607.0027"],
        metrics={"citations": 5000},
        published_at=datetime(2026, 7, 27, 11, tzinfo=UTC),
        updated_at=datetime(2026, 7, 27, 11, tzinfo=UTC),
    )
    merged = deduplicate([digest, primary])[0]

    assert merged.source == "arXiv"
    assert merged.metrics == {"citations": 5000, "stars": 3}
    assert merged.metrics_by_source == {
        "XBsleepy": {"citations": 5000},
        "arXiv": {"citations": 12, "stars": 3},
    }
    # And the split is on the record a snapshot serializes.
    assert merged.to_dict()["metrics_by_source"] == merged.metrics_by_source
    # Unmerged records carry no empty map.
    assert "metrics_by_source" not in item().to_dict()


def test_suppression_is_not_bypassed_by_the_watchlist():
    # `item.watchlist or (not item.suppression_reasons and ...)` short-circuited,
    # so a watchlisted record published even after matching a suppress rule.
    source = Path("src/benchmark_radar/pipeline.py").read_text(encoding="utf-8")

    assert "if not item.suppression_reasons" in source
    index = source.index("if not item.suppression_reasons")
    assert "item.watchlist" in source[index : index + 400]
    assert "if item.watchlist\n        or (" not in source


def _backfill_config():
    return {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {
            "arxiv": {"enabled": True, "required": True},
            "github": {"enabled": True, "required": True},
            "huggingface": {"enabled": True, "required": True},
        },
    }


def test_simulate_backfill_fetches_each_source_once_for_every_date(monkeypatch):
    calls = []

    def fake_github(config, since, limit):
        calls.append(since)
        return [
            item(
                source="GitHub",
                source_id="org/repo",
                title="A benchmark repository for evaluation",
                url="https://github.com/org/repo",
                summary="Benchmark suite for language model evaluation.",
                published_at=datetime(2026, 7, 10, tzinfo=UTC),
            )
        ]

    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        fake_github,
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "huggingface",
        lambda config, since, limit: [],
    )
    dates = [datetime(2026, 7, 11, tzinfo=UTC), datetime(2026, 7, 12, tzinfo=UTC)]

    runs = simulate_backfill(_backfill_config(), dates)

    assert len(calls) == 1, "each connector must be queried once, not once per simulated date"
    assert [run.generated_at for run in runs] == dates
    assert all(
        item_.title.startswith("A benchmark repository") for run in runs for item_ in run.items
    )


def test_simulate_backfill_keeps_each_days_items_independent(monkeypatch):
    source_item = item(
        source="GitHub",
        source_id="org/repo",
        title="A benchmark repository for evaluation",
        url="https://github.com/org/repo",
        published_at=datetime(2026, 7, 10, tzinfo=UTC),
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        lambda config, since, limit: [source_item],
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "huggingface",
        lambda config, since, limit: [],
    )
    dates = [datetime(2026, 7, 11, tzinfo=UTC), datetime(2026, 7, 12, tzinfo=UTC)]

    runs = simulate_backfill(_backfill_config(), dates)

    first = runs[0].items[0]
    second = runs[1].items[0]
    assert first is not second
    assert first.discovered_at == dates[0]
    assert second.discovered_at == dates[1]
    assert first.recency_score > second.recency_score


def test_simulate_backfill_excludes_items_published_after_the_simulated_date(monkeypatch):
    early = item(
        source="GitHub",
        source_id="org/early",
        title="An early benchmark repository release",
        url="https://github.com/org/early",
        summary="Benchmark suite released early for language model evaluation.",
        published_at=datetime(2026, 7, 4, tzinfo=UTC),
    )
    late = item(
        source="GitHub",
        source_id="org/late",
        title="A later benchmark repository release",
        url="https://github.com/org/late",
        summary="Benchmark suite released later for language model evaluation.",
        published_at=datetime(2026, 7, 20, tzinfo=UTC),
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        lambda config, since, limit: [early, late],
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "huggingface",
        lambda config, since, limit: [],
    )

    [run] = simulate_backfill(_backfill_config(), [datetime(2026, 7, 5, tzinfo=UTC)])

    titles = {item_.source_id for item_ in run.items}
    assert titles == {"org/early"}


def test_simulate_backfill_places_an_openaire_product_on_its_publication_day(monkeypatch):
    """A product must land on the day a live run would have collected it.

    `fetch_openaire` decides membership on `publicationDate`, while this
    function places an item by `updated_at or published_at`. The row also
    carries `dateOfCollection`, the day OpenAIRE indexed the product, which is
    routinely months later; dating the record by it would hide the product on
    its publication day and surface it on a day the connector's own window
    guard rejects. The real connector runs here so both halves of that
    contract are checked against each other.
    """
    monkeypatch.setattr(
        "benchmark_radar.sources.get_json",
        lambda url, **kwargs: {
            "header": {"numFound": 1},
            "results": [
                {
                    "id": "openaire____::radar99001",
                    "mainTitle": "A Federated Benchmark Dataset",
                    "publicationDate": "2026-07-05",
                    "dateOfCollection": "2026-07-20T00:00:00Z",
                    "pids": [{"scheme": "doi", "value": "10.5281/zenodo.99001"}],
                }
            ],
        },
    )
    config = _backfill_config()
    config["sources"]["openaire"] = {"enabled": True, "searches": ["benchmark"]}
    dates = [datetime(2026, 7, 5, 12, tzinfo=UTC), datetime(2026, 7, 20, 12, tzinfo=UTC)]

    publication_day, collection_day = simulate_backfill(config, dates)

    assert [item_.source_id for item_ in publication_day.items] == ["openaire____::radar99001"]
    assert [item_.source_id for item_ in collection_day.items] == []


def test_simulate_backfill_places_a_datacite_doi_on_its_registration_day(monkeypatch):
    """A metadata edit must not move a DOI to a day its own window rejects.

    `fetch_datacite` decides membership on `registered`, while this function
    places an item by `updated_at or published_at`. While the connector put
    DataCite's mutable `updated` there, a DOI registered on the 5th and edited
    on the 20th disappeared from the 5th, the day a live run would have
    published it, and appeared on the 20th, which the connector's own window
    guard rejects. The real connector runs here so the two halves of that
    contract are checked against each other rather than separately.
    """
    monkeypatch.setattr(
        "benchmark_radar.sources.get_json",
        lambda url, **kwargs: {
            "data": [
                {
                    "id": "10.5281/zenodo.99001",
                    "attributes": {
                        "doi": "10.5281/ZENODO.99001",
                        "titles": [{"title": "A Deposited Benchmark Dataset"}],
                        "registered": "2026-07-05T09:00:00.000Z",
                        "updated": "2026-07-20T10:00:00.000Z",
                    },
                }
            ]
        },
    )
    config = _backfill_config()
    config["sources"]["datacite"] = {"enabled": True, "searches": ["benchmark"]}
    dates = [datetime(2026, 7, 5, 12, tzinfo=UTC), datetime(2026, 7, 20, 12, tzinfo=UTC)]

    registration_day, edit_day = simulate_backfill(config, dates)

    assert [item_.source_id for item_ in registration_day.items] == ["10.5281/zenodo.99001"]
    assert [item_.source_id for item_ in edit_day.items] == []


def test_simulate_backfill_asks_each_source_for_the_span_it_simulates(monkeypatch):
    """A backfilled day must not be empty because the query ran up to today.

    Every backfill connector takes its upper bound from `_collection_now` and
    returns one page of its newest matches. Called without it, each one queried
    up to real now, so a historical span came back full of rows published this
    week; the per-date filter discarded all of them and the rows that actually
    belonged in the requested windows were never fetched. The day then looked
    like a quiet day rather than an unasked question.
    """
    seen: dict[str, datetime] = {}

    def fake_datacite(config, since, limit):
        seen["upper"] = config["_collection_now"]
        seen["since"] = since
        return []

    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "datacite",
        fake_datacite,
    )
    config = _backfill_config()
    config["sources"]["datacite"] = {"enabled": True, "searches": ["benchmark"]}
    dates = [datetime(2026, 7, 5, 12, tzinfo=UTC), datetime(2026, 7, 20, 12, tzinfo=UTC)]

    simulate_backfill(config, dates)

    # The newest day being simulated, not whenever this happens to run.
    assert seen["upper"] == dates[-1]
    assert seen["since"] < dates[0]


def test_simulate_backfill_marks_arxiv_as_a_known_limitation(monkeypatch):
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        lambda config, since, limit: [],
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "huggingface",
        lambda config, since, limit: [],
    )

    [run] = simulate_backfill(_backfill_config(), [datetime(2026, 7, 5, tzinfo=UTC)])

    arxiv_health = [health for health in run.health if health.source == "arxiv"]
    assert arxiv_health and arxiv_health[0].ok is False
    assert run.selection["simulated"] is True


def test_simulate_backfill_requires_dates_sorted_oldest_first():
    with pytest.raises(ValueError):
        simulate_backfill(
            _backfill_config(),
            [datetime(2026, 7, 12, tzinfo=UTC), datetime(2026, 7, 11, tzinfo=UTC)],
        )


def test_simulate_backfill_chains_discovery_state_across_simulated_dates(monkeypatch):
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "github",
        lambda config, since, limit: [],
    )
    monkeypatch.setitem(
        __import__("benchmark_radar.pipeline", fromlist=["SOURCE_FETCHERS"]).SOURCE_FETCHERS,
        "huggingface",
        lambda config, since, limit: [],
    )
    previous = {
        "discovery_state": {"arxiv": {"seed": {"discovered_at": "2026-07-01T00:00:00+00:00"}}}
    }

    runs = simulate_backfill(
        _backfill_config(),
        [datetime(2026, 7, 11, tzinfo=UTC), datetime(2026, 7, 12, tzinfo=UTC)],
        previous_snapshot=previous,
    )

    assert all(run.discovery_state["arxiv"]["seed"] for run in runs)


def _funnel_config(**radar):
    settings = {
        "lookback_hours": 48,
        "max_items_per_source": 300,
        "report_limit": 300,
        "minimum_score": 40,
    }
    settings.update(radar)
    return {
        "radar": settings,
        "taxonomy": {"benchmark": ["benchmark"], "dataset": ["dataset"]},
    }


FUNNEL_NOW = datetime(2026, 8, 5, 12, tzinfo=UTC)


def _fresh(**overrides):
    """A record inside the lookback window, with an identity of its own.

    The shared `item()` helper dates records nine days before these tests' `now`,
    so recency alone would drop them under the threshold, and it reuses one URL,
    so several records would dedupe into one before the funnel ever saw them.
    """
    values = {"published_at": FUNNEL_NOW - timedelta(hours=6)}
    values.update(overrides)
    values.setdefault("url", f"https://example.test/{values.get('source_id', 'x')}")
    return item(**values)


def _select(items, **radar):
    now = FUNNEL_NOW
    return _score_and_select(
        items,
        _funnel_config(**radar),
        now=now,
        fetched_count=len(items),
        suppressed_count=0,
        future_dated_count=0,
    )[1]


def test_the_eligibility_counters_sum_to_the_drop():
    items = [
        # On topic and well above the threshold.
        _fresh(source_id="keep-1", title="A New Benchmark Dataset For Evaluation"),
        # Off topic but widely adopted, so it clears the score on adoption alone
        # and is dropped purely for matching no taxonomy category. This is the
        # branch the old single counter could never distinguish.
        _fresh(
            source_id="drop-uncategorized",
            title="Assorted Utilities For Unrelated Work",
            summary="A grab bag of helper scripts.",
            metrics={"stars": 900},
            authors=["A", "B", "C"],
        ),
        # On topic but thin enough to fall below the recommendation threshold.
        # It remains eligible and is retained without a badge.
        _fresh(source_id="keep-thin", title="benchmark", summary=""),
    ]

    selection = _select(items)

    gap = selection["scored"] - selection["eligible"]
    parts = (
        selection["suppressed_low_value"]
        + selection["suppressed_self_reference"]
        + selection["suppressed_uncategorized"]
    )
    assert gap == parts
    assert selection["suppressed_uncategorized"] == 1
    assert selection["recommended"] == 1
    assert selection["not_recommended"] == 1
    assert gap == 1


def test_the_fetch_funnel_accounts_for_merged_duplicate_observations():
    first = _fresh(
        source_id="paper",
        title="The Same Benchmark Observation Across Two Sources",
        url="https://arxiv.org/abs/2608.12345",
    )
    second = _fresh(
        source="GitHub",
        source_id="org/repo",
        title="The Same Benchmark Observation Across Two Sources",
        url="https://github.com/org/repo",
    )

    selection = _select([first, second])

    assert selection["merged_as_duplicate"] == 1
    assert selection["deduplicated"] == 1
    assert selection["fetched"] == (
        selection["suppressed_as_seen"]
        + selection["suppressed_future_dated"]
        + selection["suppressed_untitled"]
        + selection["merged_as_duplicate"]
        + selection["deduplicated"]
    )


def test_score_threshold_only_marks_recommendation():
    high = _fresh(source_id="high", title="A New Benchmark Dataset For Evaluation")
    low = _fresh(source_id="low", title="benchmark", summary="")

    retained, selection = _score_and_select(
        [high, low],
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=2,
        suppressed_count=0,
        future_dated_count=0,
    )

    assert [item.source_id for item in retained] == ["high", "low"]
    assert [item.recommended for item in retained] == [True, False]
    assert selection["eligible"] == 2
    assert selection["recommended"] == 1
    assert selection["not_recommended"] == 1
    assert selection["report_limit"] == 0


def test_the_funnel_reconciles_when_nothing_is_eligible():
    items = [_fresh(source_id=f"thin-{index}", title="x", summary="") for index in range(12)]

    selection = _select(items)

    assert selection["eligible"] == 0
    assert (
        selection["suppressed_low_value"]
        + selection["suppressed_self_reference"]
        + selection["suppressed_uncategorized"]
        == selection["scored"]
    )


def test_the_funnel_reconciles_when_everything_is_eligible():
    items = [
        _fresh(
            source_id=f"keep-{index}",
            title=f"Benchmark Dataset {index} For Language Model Evaluation",
            # Distinct summaries: an identical one across records trips the
            # templated-description guard before the funnel is reached.
            summary=f"Benchmark {index} covers a distinct evaluation dataset.",
        )
        for index in range(6)
    ]

    selection = _select(items)

    assert selection["eligible"] == selection["scored"]
    assert selection["suppressed_below_minimum"] == 0
    assert selection["suppressed_uncategorized"] == 0
    assert selection["suppressed_low_value"] == 0


def test_uncategorized_records_are_the_only_score_independent_soft_drop():
    uncategorized = _fresh(
        source_id="off-topic",
        title="Assorted Utilities For Unrelated Work",
        summary="A grab bag of helper scripts.",
        metrics={"stars": 900},
        authors=["A", "B", "C"],
    )

    selection = _select([uncategorized])

    assert selection["suppressed_uncategorized"] == 1
    assert selection["suppressed_below_minimum"] == 0


def test_a_watchlisted_record_is_not_counted_as_dropped():
    # A watchlist hit qualifies despite the score and taxonomy, so it never
    # enters the drop counters and the identity still has to hold.
    watchlisted = _fresh(source_id="mle", title="MLE-bench update", summary="")
    config = _funnel_config()
    config["watchlist"] = WATCHLIST

    selection = _score_and_select(
        [watchlisted],
        config,
        now=datetime(2026, 8, 5, 12, tzinfo=UTC),
        fetched_count=1,
        suppressed_count=0,
        future_dated_count=0,
    )[1]

    assert selection["eligible"] == 1
    assert selection["suppressed_below_minimum"] == 0
    assert selection["suppressed_uncategorized"] == 0
    assert selection["recommended"] == 0


def test_a_non_finite_minimum_score_is_rejected():
    # NaN makes both `< minimum_score` and `>= minimum_score` false, so every
    # record would fail the predicate while entering none of the counters and the
    # funnel identity would break silently. `float()` accepts `.nan` from YAML.
    with pytest.raises(ValueError, match="finite"):
        _select([_fresh(source_id="a")], minimum_score=float("nan"))


def test_this_repository_is_excluded_from_its_own_ranking():
    """Issue #278: benchmark-radar reached the top 5 on 9 of the first 27 days.

    Its description is wall-to-wall benchmark vocabulary and it is committed to
    daily, so relevance and recency carried it past artifacts the field
    actually uses. A radar that recommends itself is not reporting.
    """
    us = _fresh(
        source="GitHub",
        source_id="ktwu01/benchmark-radar",
        url="https://github.com/ktwu01/benchmark-radar",
        title="Benchmark Radar: a daily dataset and benchmark radar",
    )

    retained, selection = _score_and_select(
        [us],
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=1,
        suppressed_count=0,
        future_dated_count=0,
    )

    assert retained == []
    assert selection["suppressed_self_reference"] == 1
    # Billed to its own counter, not to the taxonomy's low-value deductions.
    assert selection["suppressed_low_value"] == 0


def test_self_exclusion_takes_precedence_over_other_suppression_reasons():
    us = _fresh(
        source="GitHub",
        source_id="ktwu01/benchmark-radar",
        url="https://github.com/ktwu01/benchmark-radar",
        title="Benchmark Radar results dump and dataset index",
    )

    retained, selection = _score_and_select(
        [us],
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=1,
        suppressed_count=0,
    )

    assert retained == []
    assert selection["suppressed_self_reference"] == 1
    assert selection["suppressed_low_value"] == 0
    assert selection["scored"] - selection["eligible"] == 1


def _removed_dataset_url():
    from benchmark_radar.removed_records import load_removed_records

    return str(load_removed_records()[0]["url"])


def test_a_record_removed_at_its_authors_request_is_not_published_again():
    """Issue #1438: a removed record must not return with a later crawl.

    The removed page comes from the shipped removal list, so the test follows
    whatever is listed there rather than a copy of it.
    """
    removed_url = _removed_dataset_url()
    removed = _fresh(
        source="Hugging Face",
        source_id=removed_url.split("/datasets/", 1)[-1],
        url=removed_url,
        title="Benchmark evaluation dataset",
    )
    kept = _fresh(source_id="keep", title="Benchmark evaluation dataset")

    retained, selection = _score_and_select(
        [removed, kept],
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=2,
        suppressed_count=0,
    )

    assert [item.source_id for item in retained] == ["keep"]
    assert selection["suppressed_on_request"] == 1
    # Dropped before dedupe, so it is neither merged nor scored.
    assert selection["merged_as_duplicate"] == 0
    assert selection["scored"] == 1


def test_a_removed_record_cannot_survive_inside_a_merged_record():
    # A paper that links the removed dataset shares its exact identity, so
    # deduplication would merge the two. The removed record must be dropped
    # first, and the paper kept without the link to the removed page.
    removed_url = _removed_dataset_url()
    removed = _fresh(
        source="Hugging Face",
        source_id=removed_url.split("/datasets/", 1)[-1],
        url=removed_url,
        title="Benchmark evaluation dataset",
        published_at=FUNNEL_NOW - timedelta(hours=1),
    )
    paper = _fresh(
        source="OpenReview",
        source_id="paper-note",
        url="https://openreview.net/forum?id=paper-note",
        title="A benchmark paper with an evaluation dataset",
        artifact_urls=[removed_url, "https://github.com/example/paper-code"],
        published_at=FUNNEL_NOW - timedelta(hours=8),
    )

    retained, selection = _score_and_select(
        [removed, paper],
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=2,
        suppressed_count=0,
    )

    assert [item.source_id for item in retained] == ["paper-note"]
    assert retained[0].url == "https://openreview.net/forum?id=paper-note"
    assert retained[0].artifact_urls == ["https://github.com/example/paper-code"]
    assert selection["suppressed_on_request"] == 1


def test_self_exclusion_matches_the_repository_not_the_name():
    """`H20Zhang/Agent-Benchmark-Radar` is a real record in the corpus.

    A substring match on "benchmark-radar" would silently delete it, so the
    rule matches the exact `owner/name` pair.
    """
    others = [
        _fresh(
            source="GitHub",
            source_id="H20Zhang/Agent-Benchmark-Radar",
            url="https://github.com/H20Zhang/Agent-Benchmark-Radar",
            title="Agent Benchmark Radar dataset",
        ),
        _fresh(
            source="GitHub",
            source_id="someone/benchmark-radar-fork",
            url="https://github.com/someone/benchmark-radar-fork",
            title="A benchmark dataset fork",
        ),
    ]

    retained, selection = _score_and_select(
        others,
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=len(others),
        suppressed_count=0,
        future_dated_count=0,
    )

    assert selection["suppressed_self_reference"] == 0
    assert len(retained) == 2


def test_self_exclusion_recognizes_the_repository_from_its_url_alone():
    """A release record's `source_id` is a tag, not the `owner/name` pair."""
    release = _fresh(
        source="GitHub Release",
        source_id="ktwu01/benchmark-radar:v1.2.0",
        url="https://github.com/ktwu01/benchmark-radar/releases/tag/v1.2.0",
        title="Benchmark Radar v1.2.0 dataset release",
    )

    retained, selection = _score_and_select(
        [release],
        _funnel_config(),
        now=FUNNEL_NOW,
        fetched_count=1,
        suppressed_count=0,
        future_dated_count=0,
    )

    assert retained == []
    assert selection["suppressed_self_reference"] == 1


def test_self_exclusion_survives_a_watchlist_hit():
    """Suppression is checked before the watchlist, so it cannot be overridden."""
    us = _fresh(
        source="GitHub",
        source_id="ktwu01/benchmark-radar",
        url="https://github.com/ktwu01/benchmark-radar",
        title="Benchmark Radar dataset",
    )
    config = _funnel_config()
    config["watchlist"] = [
        {"name": "Benchmark Radar", "aliases": ["benchmark radar", "benchmark-radar"]}
    ]

    retained, selection = _score_and_select(
        [us],
        config,
        now=FUNNEL_NOW,
        fetched_count=1,
        suppressed_count=0,
        future_dated_count=0,
    )

    # The record really did match the watchlist; suppression still won.
    assert selection["watchlisted"] == 0
    assert retained == []


def test_sources_fetch_concurrently_but_shared_hosts_stay_serial(monkeypatch):
    """Fetching sixteen sources in turn was most of the daily run. Separate
    hosts now overlap; GitHub's three connectors still share one lane so the
    token's rate limit sees them one at a time."""
    import threading
    import time

    from benchmark_radar import pipeline

    active: dict[str, int] = {"github": 0}
    overlap = {"github": 0}
    lock = threading.Lock()
    started = threading.Barrier(2, timeout=5)

    def github_fetcher(name):
        def fetch(config, since, limit):
            with lock:
                active["github"] += 1
                overlap["github"] = max(overlap["github"], active["github"])
            time.sleep(0.05)
            with lock:
                active["github"] -= 1
            return [item(source_id=f"{name}/1", url=f"https://github.com/{name}/1")]

        return fetch

    def barrier_fetcher(name):
        def fetch(config, since, limit):
            # Both separate-host sources must be in flight at once to pass.
            started.wait()
            return [item(source_id=f"{name}/1", url=f"https://example.test/{name}")]

        return fetch

    names = ["github", "zenodo", "github_releases", "crossref", "github_organizations"]
    for name in names:
        fetcher = github_fetcher(name) if name.startswith("github") else barrier_fetcher(name)
        monkeypatch.setitem(pipeline.SOURCE_FETCHERS, name, fetcher)
    config = {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {name: {"enabled": True} for name in names},
    }

    run = run_pipeline(config, datetime(2026, 7, 27, tzinfo=UTC))

    assert overlap["github"] == 1
    # Health stays in config order, exactly as a sequential fetch reported it.
    assert [source.source for source in run.health] == names
    assert all(source.ok for source in run.health)


def _digest_config():
    return {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 1,
            "report_limit": 10,
            "minimum_score": 40,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {
            "xbsleepy": {
                "index_url": "https://digest.example/index.json",
                "enabled": True,
                "allow_empty": True,
            }
        },
    }


def _digest_row(identifier="2607.1", activity="2026-07-27"):
    return {
        "id": identifier,
        "title": "An agent planning benchmark",
        "links": {"abs": f"https://arxiv.org/abs/{identifier}"},
        "published": "2026-07-01T12:00:00Z",
        "first_seen": activity,
        "abstract": "We introduce a benchmark for planning agents.",
        "authors": ["Researcher"],
        "tags": ["planning"],
    }


def test_digest_overlap_is_suppressed_after_durable_snapshot_roundtrip(monkeypatch, tmp_path):
    import json

    from benchmark_radar.snapshots import write_snapshot

    row = _digest_row()
    monkeypatch.setattr("benchmark_radar.sources.get_json", lambda *a, **kw: {"papers": [row]})
    previous = None
    for day in (27, 28, 29):
        run = run_pipeline(
            _digest_config(), datetime(2026, 7, day, 5, tzinfo=UTC), previous_snapshot=previous
        )
        assert len(run.items) == (1 if day == 27 else 0)
        assert run.selection["suppressed_as_seen"] == (0 if day == 27 else 1)
        assert run.selection["fetched"] == 1
        path = write_snapshot(run, tmp_path)
        previous = json.loads(path.read_text())
    assert previous["discovery_state"]["xbsleepy"]["xbsleepy:2607.1"]["last_activity_at"] == (
        "2026-07-27T00:00:00+00:00"
    )


def test_digest_overlap_recovers_a_missed_collection_then_emits_changes_once(monkeypatch):
    from benchmark_radar.snapshots import snapshot_for_run

    row = _digest_row()
    monkeypatch.setattr("benchmark_radar.sources.get_json", lambda *a, **kw: {"papers": [row]})
    now = datetime(2026, 7, 29, 5, tzinfo=UTC)
    first = run_pipeline(_digest_config(), now)
    assert len(first.items) == 1
    original_discovery = first.items[0].discovered_at
    row["citations"] = 7
    engagement_only = run_pipeline(
        _digest_config(), now + timedelta(minutes=30), previous_snapshot=snapshot_for_run(first)
    )
    assert engagement_only.items == []
    row["abstract"] = "An updated planning benchmark description"
    second = run_pipeline(
        _digest_config(), now + timedelta(hours=1), previous_snapshot=snapshot_for_run(first)
    )
    assert len(second.items) == 1
    assert second.items[0].event_kind == "updated"
    assert second.items[0].discovered_at == original_discovery
    third = run_pipeline(
        _digest_config(), now + timedelta(hours=2), previous_snapshot=snapshot_for_run(second)
    )
    assert third.items == []


def test_seen_digest_rows_do_not_consume_the_cap_for_unseen_rows(monkeypatch):
    from benchmark_radar.snapshots import snapshot_for_run

    rows = [_digest_row(activity="2026-07-28")]
    monkeypatch.setattr("benchmark_radar.sources.get_json", lambda *a, **kw: {"papers": rows})
    now = datetime(2026, 7, 28, 5, tzinfo=UTC)
    first = run_pipeline(_digest_config(), now)
    rows.append(_digest_row("2607.2", activity="2026-07-27"))
    second = run_pipeline(
        _digest_config(), now + timedelta(hours=1), previous_snapshot=snapshot_for_run(first)
    )
    assert [item.source_id for item in second.items] == ["xbsleepy:2607.2"]
    assert second.selection["suppressed_as_seen"] == 1
    assert second.selection["fetched"] == 2


def test_digest_cursor_survives_failure_and_ignores_older_activity(monkeypatch):
    from benchmark_radar.snapshots import snapshot_for_run

    row = _digest_row(activity="2026-07-28")
    monkeypatch.setattr("benchmark_radar.sources.get_json", lambda *a, **kw: {"papers": [row]})
    now = datetime(2026, 7, 28, 5, tzinfo=UTC)
    first = run_pipeline(_digest_config(), now)
    previous = snapshot_for_run(first)
    monkeypatch.setattr("benchmark_radar.sources.get_json", lambda *a, **kw: {"papers": [{}]})
    failed = run_pipeline(_digest_config(), now + timedelta(hours=1), previous_snapshot=previous)
    assert not failed.health[0].ok
    assert failed.discovery_state["xbsleepy"] == first.discovery_state["xbsleepy"]
    row["first_seen"] = "2026-07-27"
    row["citations"] = 100
    monkeypatch.setattr("benchmark_radar.sources.get_json", lambda *a, **kw: {"papers": [row]})
    stale = run_pipeline(
        _digest_config(), now + timedelta(hours=2), previous_snapshot=snapshot_for_run(failed)
    )
    assert stale.items == []
    assert stale.discovery_state["xbsleepy"] == first.discovery_state["xbsleepy"]


def test_a_dataset_declaring_itself_a_copy_is_demoted_not_suppressed():
    """Issue #1232: a Hugging Face copy whose own card names the original and
    marks itself "（複製）" (copy) ranks below the original, but stays in the
    corpus: for most copies the radar holds no original (review on #1368)."""
    taxonomy = {"benchmark": ["benchmark"], "dataset": ["dataset"]}
    now = datetime(2026, 11, 17, 1, tzinfo=UTC)
    copy = score_item(
        item(
            source="Hugging Face",
            source_id="HYUKI5/nvidia__cvdp-benchmark-dataset",
            title="HYUKI5/nvidia__cvdp-benchmark-dataset",
            url="https://huggingface.co/datasets/HYUKI5/nvidia__cvdp-benchmark-dataset",
            summary="nvidia/cvdp-benchmark-dataset（複製） データの内容 CVDP ベンチマーク。",
        ),
        taxonomy,
        now,
    )
    original = score_item(
        item(
            source="Hugging Face",
            source_id="nvidia/cvdp-benchmark-dataset",
            title="nvidia/cvdp-benchmark-dataset",
            url="https://huggingface.co/datasets/nvidia/cvdp-benchmark-dataset",
            summary="Verilog design problems: the CVDP benchmark dataset.",
        ),
        taxonomy,
        now,
    )
    assert copy.suppression_reasons == []
    assert "Demoted: declared copy of another dataset (-30 relevance)" in copy.rationale
    assert copy.relevance_score == original.relevance_score - 30
    assert original.suppression_reasons == []


def test_the_copy_rule_never_starts_in_the_records_own_title():
    """Review on #1368: a slash-named title followed by a summary that only
    mentions copying is the original, not a copy."""
    taxonomy = {"benchmark": ["benchmark"], "dataset": ["dataset"]}
    original = score_item(
        item(
            source="Hugging Face",
            source_id="org/bench",
            title="org/bench",
            summary="複製を禁止（複製）不可。A benchmark dataset.",
        ),
        taxonomy,
        datetime(2026, 11, 17, 1, tzinfo=UTC),
    )
    assert original.suppression_reasons == []


def test_the_copy_rule_demotes_only_hugging_face_datasets():
    """Review on #1368: a Space whose card opens like a dataset copy is a
    separate artifact, so it is not demoted."""
    taxonomy = {"benchmark": ["benchmark"], "dataset": ["dataset"]}
    now = datetime(2026, 11, 17, 1, tzinfo=UTC)
    summary = "org/foo（複製） データの内容 ベンチマーク dataset。"
    dataset_copy = score_item(
        item(
            source="Hugging Face",
            source_id="HYUKI5/org__foo",
            title="HYUKI5/org__foo",
            url="https://huggingface.co/datasets/HYUKI5/org__foo",
            summary=summary,
        ),
        taxonomy,
        now,
    )
    space = score_item(
        item(
            source="Hugging Face",
            source_id="someone/foo-demo",
            title="someone/foo-demo",
            url="https://huggingface.co/spaces/someone/foo-demo",
            summary=summary,
        ),
        taxonomy,
        now,
    )
    assert "Demoted: declared copy of another dataset (-30 relevance)" in dataset_copy.rationale
    assert not any("declared copy" in reason for reason in space.rationale)
