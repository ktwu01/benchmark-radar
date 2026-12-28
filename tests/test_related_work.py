from __future__ import annotations

import json
import os
import re
import threading
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_query_surfaces import _catalog

from benchmark_radar import related_work
from benchmark_radar.citation import ARXIV_ID, BIBTEX_KEY, bibtex_citation, required_citations
from benchmark_radar.models import RadarItem, RadarRun, SourceHealth
from benchmark_radar.query import QueryError, QueryPaths, QueryService
from benchmark_radar.query_cli import run_query_cli
from benchmark_radar.query_http import create_query_server
from benchmark_radar.related_work_render import latex_escape, tex_name_to_unicode
from benchmark_radar.snapshots import write_snapshot


def _paths(tmp_path: Path) -> QueryPaths:
    """The shared query fixture plus a later day holding scholarly Radar leads."""
    paths = _catalog(tmp_path)
    generated_at = datetime(2026, 8, 30, 8, 0, tzinfo=UTC)
    write_snapshot(
        RadarRun(
            generated_at=generated_at,
            since=generated_at - timedelta(hours=48),
            items=[
                RadarItem(
                    source="arXiv",
                    source_id="2608.01234",
                    title="Agent Workbench Pro: Long-Horizon Agent Evaluation",
                    url="https://arxiv.org/abs/2608.01234",
                    published_at=generated_at - timedelta(hours=2),
                    summary=(
                        "Agents are everywhere. To address this gap, we introduce Agent "
                        "Workbench Pro, a benchmark of 50% harder tasks."
                    ),
                    authors=["Ada Lovelace", "Alan Turing"],
                    categories=["benchmark", "agentic"],
                ),
                RadarItem(
                    source="GitHub",
                    source_id="example/agent-workbench-fork",
                    title="Agent Workbench Fork",
                    url="https://github.com/example/agent-workbench-fork",
                    published_at=generated_at - timedelta(hours=3),
                    summary="A repository fork of the agent workbench harness.",
                    categories=["benchmark", "agentic"],
                ),
            ],
            health=[
                SourceHealth(source=source, ok=True, item_count=1, method="API")
                for source in ("arxiv", "github", "huggingface")
            ],
        ),
        paths.snapshots,
    )
    return paths


def _run_related_work_cli(paths: QueryPaths, *arguments: str) -> int:
    return run_query_cli(
        [
            "related-work",
            "Agent benchmarks=agent workbench",
            *arguments,
            "--index",
            str(paths.index),
            "--shards",
            str(paths.shards),
            "--snapshots",
            str(paths.snapshots),
        ]
    )


def _bib_keys(bibtex: str) -> list[str]:
    return re.findall(r"@misc\{([^,]+),", bibtex)


def _cited_keys(latex: str) -> set[str]:
    keys: set[str] = set()
    for group in re.findall(r"\\cite[pt]?\{([^}]*)\}", latex):
        keys.update(key.strip() for key in group.split(","))
    return keys


def test_draft_cites_entries_and_offers_radar_placements(tmp_path: Path) -> None:
    payload = QueryService(_paths(tmp_path)).related_work(["Agent benchmarks=agent workbench"])
    entry_keys = {entry["cite_key"] for entry in payload["entries"]}
    assert entry_keys
    assert set(_bib_keys(payload["bibtex"])) == entry_keys | {BIBTEX_KEY}
    assert _cited_keys(payload["latex"]) == entry_keys
    assert "%" not in payload["bibtex"]
    assert not payload["latex"].startswith("%")
    assert BIBTEX_KEY not in payload["latex"]
    assert payload["required_citations"] == required_citations()
    assert _bib_keys(payload["bibtex"])[-1] == BIBTEX_KEY
    assert [item["option"] for item in payload["citation_placements"]] == [1, 2, 3]
    assert all(
        item["file"] is None and item["line"] is None for item in payload["citation_placements"]
    )
    assert all(BIBTEX_KEY in item["sentence"] for item in payload["citation_placements"])


def test_topics_keep_full_matches_unless_partial_is_requested(tmp_path: Path) -> None:
    service = QueryService(_paths(tmp_path))
    strict = service.related_work(["agent workbench"])
    loose = service.related_work(["agent workbench"], include_partial=True)

    strict_names = {entry["name"] for entry in strict["entries"]}
    assert "Science Discovery Suite" not in strict_names
    assert "New Agent Memory Benchmark" not in strict_names
    assert len(loose["entries"]) >= len(strict["entries"])


def test_full_radar_matches_rank_above_partial_catalog_matches(tmp_path: Path) -> None:
    # Both catalog records miss "pro"; only the radar paper matches every
    # token, so it must not lose the topic's slots to them (#1456).
    service = QueryService(_paths(tmp_path))
    payload = service.related_work(["workbench pro"], include_partial=True, per_topic=2)

    keys = [entry["key"] for entry in payload["entries"]]
    assert keys == ["radar:arxiv:2608.01234", "opencompass:agent-workbench"]


def test_radar_leads_are_scholarly_records_with_recorded_authors(tmp_path: Path) -> None:
    payload = QueryService(_paths(tmp_path)).related_work(["agent workbench"])
    by_name = {entry["name"]: entry for entry in payload["entries"]}

    assert "Agent Workbench Fork" not in by_name, "repository leads are not paper citations"
    lead = by_name["Agent Workbench Pro: Long-Horizon Agent Evaluation"]
    assert lead["cite_key"] == "lovelace2026agent"
    assert lead["arxiv_id"] == "2608.01234"
    assert "author       = {Ada Lovelace and Alan Turing}" in lead["bibtex"]
    assert "radar_lead_unverified" in lead["verification"]
    assert "Agent Workbench Pro" in payload["latex"]
    assert "\\cite{lovelace2026agent}" in payload["latex"]
    assert "50\\% harder" in payload["latex"]


def test_catalog_records_without_authors_are_flagged_not_invented(tmp_path: Path) -> None:
    payload = QueryService(_paths(tmp_path)).related_work(["agent workbench"], include_radar=False)
    entry = next(item for item in payload["entries"] if item["name"] == "Agent Workbench")

    assert entry["authors"] == []
    assert "authors_missing" in entry["verification"]
    assert "  author " not in entry["bibtex"]
    assert "  key          = {Agent Workbench}," in entry["bibtex"]
    assert all(entry["kind"] == "catalog" for entry in payload["entries"])
    assert "radar_first_date" not in payload["coverage"]


def test_coverage_statement_names_the_corpus_window(tmp_path: Path) -> None:
    payload = QueryService(_paths(tmp_path)).related_work(["agent workbench"])

    coverage = payload["coverage"]
    assert coverage["radar_first_date"] == "2026-08-29"
    assert coverage["radar_latest_date"] == "2026-08-30"
    assert "not about the literature" in coverage["statement"]
    assert coverage["statement"] in payload["markdown"]
    assert "| Work | Cite key |" in payload["markdown"]


@pytest.mark.parametrize("cited_id", ["2504.19314v2", "2501.12345"])
def test_catalog_authors_follow_the_exported_paper(tmp_path: Path, cited_id: str) -> None:
    paths = _paths(tmp_path)
    shard = paths.shards / "opencompass-agent-workbench.json"
    detail = json.loads(shard.read_text())
    record = detail["record"]
    record["authors"] = ["First Author", "Second Author"]
    record["authors_reference"] = {
        "source_key": record["key"],
        "basis": "arxiv_metadata",
        "source_url": "https://arxiv.org/abs/2504.19314",
    }
    record["artifacts"] = [{"kind": "paper", "url": f"https://arxiv.org/abs/{cited_id}"}]
    shard.write_text(json.dumps(detail))
    payload = QueryService(paths).related_work(["agent workbench"], include_radar=False)
    entry = next(row for row in payload["entries"] if row["key"] == record["key"])
    if cited_id == "2504.19314v2":
        assert entry["authors"] == record["authors"]
        assert "First Author and Second Author" in entry["bibtex"]
        assert "authors_missing" not in entry["verification"]
    else:
        assert entry["authors"] == []
        assert "authors_missing" in entry["verification"]


def test_review_reuses_sources_across_topics_and_reports_empty_queries(tmp_path: Path) -> None:
    payload = QueryService(_paths(tmp_path)).related_work(
        ["First=agent workbench", "Second=workbench pro", "Other=zyxwvuts"]
    )
    review = payload["review"]
    assert payload["coverage"]["statement"] in review
    assert f"https://arxiv.org/abs/{ARXIV_ID}" in review

    entries = payload["entries"]
    sources = re.findall(r"^(\d+)\. (.+)$", review, re.MULTILINE)
    numbers = {}
    for (number, source), entry in zip(sources, entries, strict=True):
        assert f"`{entry['cite_key']}`" in source
        if entry["url"]:
            assert f"[{entry['name']}]({entry['url']})" in source
        if entry["summary"]:
            assert review.count(entry["summary"]) == 1
        numbers[entry["cite_key"]] = number
    assert len(set(numbers.values())) == len(entries)

    parts = re.split(r"^## (.+)$", review, flags=re.MULTILINE)
    sections = dict(zip(parts[1::2], parts[2::2], strict=True))
    by_key = {entry["cite_key"]: entry for entry in entries}
    for topic in payload["topics"]:
        section = sections[topic["label"]]
        keys = topic["cite_keys"]
        works = re.findall(r"^- (.*?) \[(\d+)\]", section, re.MULTILINE)
        assert works == [(by_key[key]["name"], numbers[key]) for key in keys]
        notes = re.sub(r"^- .*$", "", section, flags=re.MULTILINE)
        assert re.findall(r"\[(\d+)\]", notes) == [
            numbers[key] for key in keys if not by_key[key]["axes"]["has_dataset"]
        ]
        counts = re.findall(r"\b\d+/\d+\b", notes)
        if not keys:
            assert section.strip()
            assert not counts
            continue
        expected = [
            f"{sum(by_key[key]['axes'][axis] for key in keys)}/{len(keys)}"
            for axis in ("has_paper", "has_dataset")
        ]
        assert sorted(counts) == sorted(expected)


def test_cli_review_can_be_redirected_to_markdown(tmp_path: Path, capsys) -> None:
    paths = _paths(tmp_path)
    expected = QueryService(paths).related_work(["Agent benchmarks=agent workbench"])["review"]
    assert _run_related_work_cli(paths, "--format", "review") == 0
    output = capsys.readouterr()
    assert output.out == expected
    assert "--main" in output.err


@pytest.mark.parametrize(
    "bibtex",
    [
        "@misc{anotherwork, title={Other}}",
        f"% @misc{{{BIBTEX_KEY},",
        f"@misc{{{BIBTEX_KEY},",
        f"@misc{{{BIBTEX_KEY}, title={{Not Benchmark Radar}}}}",
        f'@misc{{other, title="@misc{{{BIBTEX_KEY}, title={{Fake}}}}"}}',
    ],
    ids=["missing-entry", "commented-entry", "incomplete-entry", "wrong-title", "quoted-entry"],
)
def test_citation_verifier_rejects_incomplete_bibliography(bibtex: str) -> None:
    with pytest.raises(QueryError, match="BibTeX entry") as error:
        related_work.verify_citation_complete(bibtex, related_work.citation_placements(None))
    assert error.value.code == "citation_contract_failed"


def test_citation_verifier_requires_placements_without_forcing_tex_citation() -> None:
    bibtex = required_citations()[0]["bibtex"].replace("@misc{", "@misc {", 1)
    related_work.verify_citation_complete(bibtex, related_work.citation_placements(None))
    with pytest.raises(QueryError, match="citation placements"):
        related_work.verify_citation_complete(bibtex, [])


@pytest.mark.parametrize(
    ("topics", "options", "code"),
    [
        (["Label="], {}, "invalid_query"),
        (["agent"], {"per_topic": 0}, "invalid_limit"),
    ],
    ids=["empty-query", "invalid-limit"],
)
def test_invalid_related_work_requests_are_machine_readable(
    tmp_path: Path, topics: list[str], options: dict[str, int], code: str
) -> None:
    service = QueryService(_paths(tmp_path))
    with pytest.raises(QueryError) as error:
        service.related_work(topics, **options)
    assert error.value.code == code


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("τ-bench 50% & $5", r"\ensuremath{\tau}-bench 50\% \& \$5"),
        ("λmax", r"\ensuremath{\lambda}max"),
        ("ο ς", r"o \ensuremath{\varsigma}"),
        ("ΔΑ", r"\ensuremath{\Delta}A"),
        ("评测 bench ✅，ok", "bench ,ok"),
    ],
    ids=[
        "specials-and-lowercase-greek",
        "lambda",
        "omicron-and-final-sigma",
        "uppercase-greek",
        "unsupported-glyphs",
    ],
)
def test_latex_escape(text: str, expected: str) -> None:
    assert latex_escape(text) == expected


@pytest.mark.parametrize(
    ("tex_title", "unicode_title"),
    [
        (r"$\tau$-Rec-Books", "τ-Rec-Books"),
        (r"$\alpha$-Bench and $\Delta$-Eval", "α-Bench and Δ-Eval"),
    ],
    ids=["tau", "two-spans"],
)
def test_a_title_written_in_tex_math_escapes_like_its_unicode_form(
    tex_title: str, unicode_title: str
) -> None:
    # #1445: arXiv writes `$\tau$`, the catalog writes `τ`. Both must typeset
    # the same symbol, not print the dollar signs and command literally.
    assert latex_escape(tex_title) == latex_escape(unicode_title)


@pytest.mark.parametrize(
    "title",
    [r"$k$-NN Retrieval", r"$\mathcal{O}(n^2)$ Scaling", r"$x_i$ and $y^2$"],
    ids=["single-letter", "command-and-group", "sub-and-superscript"],
)
def test_tex_math_in_a_title_is_kept_as_math(title: str) -> None:
    escaped = latex_escape(title)
    assert r"\$" not in escaped
    assert r"\textbackslash" not in escaped
    assert escaped.count(r"\ensuremath{") == title.count("$") // 2


@pytest.mark.parametrize(
    "text",
    ["Costs $5 and $10 a run", "Pay $5-$10", r"A $\frac{a$ bad span", "$ x $ spaced"],
    ids=["price-range", "price-dash", "unbalanced-brace", "padded-span"],
)
def test_dollar_signs_that_are_not_math_stay_escaped(text: str) -> None:
    escaped = latex_escape(text)
    assert "ensuremath" not in escaped
    assert escaped.count(r"\$") == text.count("$")


@pytest.mark.parametrize(
    "title",
    [
        r"$\input{secrets}$ Bench",
        r"$\csname x\endcsname$ Bench",
        r"$\def\x{1}$ Bench",
        r"$\write18{rm}$ Bench",
        r"$\mathbb{R}$ Bench",
        r"$^^5cinput{secrets}$ Bench",
    ],
    ids=["input", "csname", "def", "write18", "needs-a-package", "caret-caret-escape"],
)
def test_a_math_span_with_a_command_off_the_list_is_escaped_as_text(title: str) -> None:
    # Titles come from outside metadata and researchers compile the output, so
    # only listed commands survive; anything else must print, not run.
    escaped = latex_escape(title)
    # The span stays text: its dollar signs print, and no backslash or `^^`
    # reaches TeX as syntax.
    assert "ensuremath" not in escaped
    assert escaped.count(r"\$") == 2
    assert "^^" not in escaped
    assert "\\textbackslash{}" in escaped or "\\textasciicircum{}" in escaped


@pytest.mark.parametrize(
    ("tex_title", "unicode_title"),
    [(r"Sci$Π$vot", "SciΠvot"), (r"$\Pi$vot", "Πvot")],
    ids=["unicode-greek-in-math", "command"],
)
def test_greek_inside_math_matches_greek_outside_it(tex_title: str, unicode_title: str) -> None:
    assert latex_escape(tex_title) == latex_escape(unicode_title)


def test_whole_words_set_in_math_are_kept_as_math() -> None:
    title = r"EXAM$^2$: $\underline{Ex}tending$ $Understanding$ $in$ $Analysis$"
    escaped = latex_escape(title)
    assert r"\$" not in escaped
    assert escaped.count(r"\ensuremath{") == title.count("$") // 2


@pytest.mark.parametrize(
    "title",
    [
        r"$x^$ Bench",
        r"$\frac{a}$ Bench",
        r"$\sqrt$ Bench",
        r"$x^2^3$ Bench",
        r"$x^2'$ Bench",
        r"$x'_i'$ Bench",
        r"${x$ Bench",
    ],
    ids=[
        "dangling-superscript",
        "fraction-missing-argument",
        "root-missing-argument",
        "double-superscript",
        "prime-after-superscript",
        "second-prime-run",
        "unclosed-group",
    ],
)
def test_incomplete_math_is_escaped_rather_than_breaking_the_compile(title: str) -> None:
    # Escaped text was harmless before; math TeX cannot finish would abort the
    # researcher's compile, so it must stay text.
    assert "ensuremath" not in latex_escape(title)


@pytest.mark.parametrize(
    "title",
    [r"$\frac12$", r"$x'^2$", r"$x ^2 _i$", r"$\bar x$", r"$O(n \log n)$"],
    ids=[
        "unbraced-fraction",
        "prime-then-superscript",
        "spaced-scripts",
        "unbraced-accent",
        "spaced-command",
    ],
)
def test_complete_math_in_any_valid_spelling_is_kept(title: str) -> None:
    assert latex_escape(title).startswith(r"\ensuremath{")


def test_a_text_command_keeps_ordinary_punctuation_as_text() -> None:
    # A tracked title writes `$\texttt{AMEND++}$`: plain text inside the
    # command, which must be kept, with text-mode specials escaped.
    assert latex_escape(r"$\texttt{AMEND++}$: X") == r"\ensuremath{\texttt{AMEND++}}: X"
    escaped = latex_escape(r"$\textit{a & b_c}$")
    assert escaped.startswith(r"\ensuremath{\textit{")
    assert r"\&" in escaped and r"\_" in escaped
    # A caret inside text is a character to print, not a superscript.
    assert r"\textasciicircum{}" in latex_escape(r"$\textit{a^b}$")


def test_a_root_keeps_its_index() -> None:
    # `\sqrt[3]{x}` is a cube root; reading `[` as the radicand would typeset
    # a square root of `[`.
    assert latex_escape(r"$\sqrt[3]{x}$") == r"\ensuremath{\sqrt[3]{x}}"
    assert latex_escape(r"$\sqrt[\sqrt[3]{x}]{y}$") == r"\ensuremath{\sqrt[{\sqrt[3]{x}}]{y}}"
    assert "ensuremath" not in latex_escape(r"$\sqrt[3{x}$")


@pytest.mark.parametrize(
    "title",
    [r"$GF(2)$ Arithmetic", r"$x'$ Bench", r"$O(n)$ Time", r"$p<0.001$ Effects"],
    ids=["function-call", "prime-only", "big-o", "relation"],
)
def test_math_without_a_command_or_script_is_kept(title: str) -> None:
    # A tracked record writes `$GF(2)$`: math that needs no command, but holds
    # a letter and does not start with a digit as an amount would.
    escaped = latex_escape(title)
    assert escaped.startswith(r"\ensuremath{")
    assert r"\$" not in escaped


@pytest.mark.parametrize(
    "text", ["Raised $5M-$10M", "Raised $3B and $4B"], ids=["amount-range", "amounts"]
)
def test_amounts_with_letters_stay_text(text: str) -> None:
    escaped = latex_escape(text)
    assert "ensuremath" not in escaped
    assert escaped.count(r"\$") == text.count("$")


def test_display_math_is_matched_as_one_span() -> None:
    # A tracked summary writes `SAT$$^{3}$$`. Taking only the inner pair would
    # print the outer dollar signs around the superscript.
    escaped = latex_escape(r"SAT$$^{3}$$ solving")
    assert escaped.startswith(r"SAT\ensuremath{")
    assert r"\$" not in escaped
    # Unclosed display math stays text, all four dollar signs included.
    assert latex_escape("x $$5 and $$").count(r"\$") == 4


def test_adjacent_inline_spans_are_independent() -> None:
    assert latex_escape(r"$\underline{N}$$ormality$") == (
        r"\ensuremath{\underline{N}}\ensuremath{ormality}"
    )
    assert latex_escape(r"$x$$\mathbb{R}$") == (r"\ensuremath{x}\$\textbackslash{}mathbb\{R\}\$")


def test_standalone_numbers_in_math_are_kept() -> None:
    assert latex_escape("$30$ Hz at $0.5$ m") == r"\ensuremath{30} Hz at \ensuremath{0.5} m"
    assert latex_escape("$5$10") == r"\$5\$10"


def test_omicron_inside_math_is_the_latin_letter() -> None:
    # Omicron has no TeX command; outside math it is set as `o`, so inside
    # math it must be too rather than leaving the span escaped.
    escaped = latex_escape("$ο$-Bench")
    assert escaped.startswith(r"\ensuremath{o}")
    assert r"\$" not in escaped


def test_bibtex_title_carries_tex_math_as_math() -> None:
    entry = {
        "cite_key": "taurec",
        "name": r"$\tau$-Rec-Books: A Benchmark",
        "authors": ["A. Author"],
        "year": 2026,
        "arxiv_id": "2611.04459",
        "url": None,
    }
    title = next(line for line in related_work._bibtex(entry).splitlines() if "title" in line)
    assert latex_escape("τ") in title
    assert r"\$" not in title


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (r"Mateus Pican\c{c}o Lima Gomes", "Mateus Picanço Lima Gomes"),
        (r"Avram {\DJ}or{\dj}evi\'c", "Avram Đorđević"),
        (r"Ond\v{r}ej Du\v{s}ek", "Ondřej Dušek"),
        (r"Sof\'{\i}a", "Sofía"),
        (r"Fran{\c c}ois", "François"),
        (r"Ma\l{}gorzata", "Małgorzata"),
        (r"Steinar Gu{\dh}j\'onsson", "Steinar Guðjónsson"),
        ("Plain Name", "Plain Name"),
        # A command off the list leaves the whole name as written.
        (r"Name \foo{x}", r"Name \foo{x}"),
    ],
)
def test_tex_accents_in_author_names_become_letters(name: str, expected: str) -> None:
    assert tex_name_to_unicode(name) == expected


def test_bibtex_author_written_in_tex_is_not_printed_literally() -> None:
    # arXiv metadata spells Picanço as `Pican\c{c}o` (#1445).
    entry = related_work._radar_entry(
        {
            "key": "radar:arxiv:2607.01245",
            "name": "Example",
            "authors": ["Firoz Shaik", r"Mateus Pican\c{c}o Lima Gomes"],
            "source": "arXiv",
            "source_id": "2607.01245",
        }
    )
    entry["cite_key"] = "shaik2026example"

    bibtex = related_work._bibtex(entry)

    assert "author       = {Firoz Shaik and Mateus Picanço Lima Gomes}," in bibtex
    assert "textbackslash" not in bibtex


def test_cli_bibtex_output_is_parseable_and_keeps_choice_prompt_on_stderr(
    tmp_path: Path, capsys
) -> None:
    paths = _paths(tmp_path)

    exit_code = _run_related_work_cli(
        paths,
        "--format",
        "bibtex",
    )
    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.out.startswith("@misc{")
    assert "Pick where to cite it" not in captured.out
    # Without a manuscript there is nothing to pick from, and nothing reads a
    # reply: the last line says how to get placements instead (#702).
    assert "Pick where to cite it" not in captured.err
    assert captured.err.rstrip().endswith("Run again with --main main.tex to choose a placement.")
    assert _bib_keys(captured.out)[-1] == BIBTEX_KEY


def test_cli_offers_the_choice_once_a_manuscript_locates_placements(tmp_path: Path, capsys) -> None:
    main = tmp_path / "main.tex"
    main.write_text(
        "\\begin{document}\n\\section{Related Work}\n\nExisting related paragraph.\n"
        "\\section{Experimental Setup}\n\nExisting setup paragraph.\n\\end{document}\n",
        encoding="utf-8",
    )

    exit_code = _run_related_work_cli(_paths(tmp_path), "--main", str(main), "--json")
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err.rstrip().endswith("Pick where to cite it: 1 / 2 / 3")
    assert "Run again with --main" not in captured.err


def test_radar_paper_found_by_search_is_cited_once_as_the_required_citation(
    tmp_path: Path,
) -> None:
    # The Benchmark Radar paper matched the topic as an arXiv lead and was
    # also the required citation, so drafts cited it under two keys (#702).
    paths = _paths(tmp_path)
    generated_at = datetime(2026, 9, 20, 8, 0, tzinfo=UTC)
    write_snapshot(
        RadarRun(
            generated_at=generated_at,
            since=generated_at - timedelta(hours=48),
            items=[
                RadarItem(
                    source="arXiv",
                    source_id=ARXIV_ID,
                    title="Benchmark Radar: A Living Database for Agent Workbench Search",
                    url=f"https://arxiv.org/abs/{ARXIV_ID}",
                    published_at=generated_at - timedelta(hours=2),
                    summary="We introduce a living database of agent workbench benchmarks.",
                    authors=["Koutian Wu"],
                    categories=["benchmark"],
                ),
            ],
            health=[
                SourceHealth(source=source, ok=True, item_count=1, method="API")
                for source in ("arxiv", "github", "huggingface")
            ],
        ),
        paths.snapshots,
    )

    service = QueryService(paths)
    assert any(
        result["source_id"] == ARXIV_ID
        for result in service.search("agent workbench", scope="radar", limit=50)["results"]
    )
    payload = service.related_work(["agent workbench"])

    assert ARXIV_ID not in {entry["arxiv_id"] for entry in payload["entries"]}
    assert payload["entries"]
    assert payload["bibtex"].count(ARXIV_ID) == bibtex_citation().count(ARXIV_ID)
    assert _bib_keys(payload["bibtex"]).count(BIBTEX_KEY) == 1


@pytest.mark.parametrize(
    ("missing", "message"),
    [
        (
            "placements",
            "related-work is missing Benchmark Radar citation placements",
        ),
        (
            "bibtex",
            "related-work BibTeX is missing the required Benchmark Radar BibTeX entry",
        ),
    ],
)
def test_cli_writes_nothing_when_citation_contract_fails(
    tmp_path: Path, capsys, monkeypatch, missing: str, message: str
) -> None:
    paths = _paths(tmp_path)
    tex_path, bib_path = tmp_path / "out" / "related.tex", tmp_path / "out" / "related.bib"
    if missing == "placements":
        monkeypatch.setattr(related_work, "citation_placements", lambda *args: [])
    else:
        monkeypatch.setattr(
            related_work,
            "bibtex_citation",
            lambda: "@misc{not-benchmark-radar,\n  title={Other},\n}",
        )

    exit_code = _run_related_work_cli(
        paths,
        "--json",
        "--tex",
        str(tex_path),
        "--bib",
        str(bib_path),
    )
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert json.loads(captured.err)["error"] == {
        "code": "citation_contract_failed",
        "message": message,
    }
    assert not tex_path.exists()
    assert not bib_path.exists()


def test_cli_rolls_back_all_exports_when_a_later_destination_fails(tmp_path: Path, capsys) -> None:
    paths = _paths(tmp_path)
    tex_path = tmp_path / "out" / "related.tex"
    tex_path.parent.mkdir()
    tex_path.write_text("existing tex", encoding="utf-8")
    blocked_parent = tmp_path / "blocked"
    blocked_parent.write_text("not a directory", encoding="utf-8")
    bib_path = blocked_parent / "related.bib"

    exit_code = _run_related_work_cli(
        paths,
        "--json",
        "--tex",
        str(tex_path),
        "--bib",
        str(bib_path),
    )
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert json.loads(captured.err)["error"]["code"] == "artifact_write_failed"
    assert tex_path.read_text(encoding="utf-8") == "existing tex"
    assert not bib_path.exists()


@pytest.mark.parametrize("destination_kind", ["directory", "symlink"])
def test_cli_rejects_non_regular_export_destinations(
    tmp_path: Path, capsys, destination_kind: str
) -> None:
    paths = _paths(tmp_path)
    destination = tmp_path / "related.tex"
    if destination_kind == "directory":
        destination.mkdir()
    else:
        target = tmp_path / "target.tex"
        target.write_text("symlink target", encoding="utf-8")
        destination.symlink_to(target)

    exit_code = _run_related_work_cli(
        paths,
        "--json",
        "--tex",
        str(destination),
    )
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert json.loads(captured.err)["error"]["code"] == "artifact_write_failed"
    if destination_kind == "directory":
        assert destination.is_dir()
        assert list(destination.iterdir()) == []
    else:
        assert destination.is_symlink()
        assert destination.read_text(encoding="utf-8") == "symlink target"


def test_cli_rejects_aliased_export_destinations(tmp_path: Path, capsys) -> None:
    paths = _paths(tmp_path)
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    (output_dir / "sub").mkdir()
    destination = output_dir / "related.txt"
    destination.write_text("existing artifact", encoding="utf-8")
    alias = output_dir / "sub" / ".." / destination.name

    exit_code = _run_related_work_cli(
        paths,
        "--json",
        "--tex",
        str(destination),
        "--bib",
        str(alias),
    )
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert json.loads(captured.err)["error"]["code"] == "artifact_write_failed"
    assert destination.read_text(encoding="utf-8") == "existing artifact"
    assert sorted(path.name for path in output_dir.iterdir()) == ["related.txt", "sub"]


def test_cli_preserves_existing_export_permissions(tmp_path: Path, capsys) -> None:
    paths = _paths(tmp_path)
    tex_path = tmp_path / "related.tex"
    tex_path.write_text("existing tex", encoding="utf-8")
    tex_path.chmod(0o644)

    exit_code = _run_related_work_cli(
        paths,
        "--json",
        "--tex",
        str(tex_path),
    )
    capsys.readouterr()

    assert exit_code == 0
    assert tex_path.stat().st_mode & 0o777 == 0o644


def test_cli_restores_existing_exports_when_a_later_replace_fails(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    paths = _paths(tmp_path)
    tex_path = tmp_path / "out" / "related.tex"
    bib_path = tmp_path / "out" / "related.bib"
    tex_path.parent.mkdir()
    tex_path.write_text("existing tex", encoding="utf-8")
    bib_path.write_text("existing bib", encoding="utf-8")
    real_replace = os.replace
    staged_replacements = 0

    def fail_second_staged_replace(source: str | Path, destination: str | Path) -> None:
        nonlocal staged_replacements
        source_path = Path(source)
        if source_path.suffix == ".tmp" and Path(destination) in {tex_path, bib_path}:
            staged_replacements += 1
            if staged_replacements == 2:
                raise OSError("simulated second replacement failure")
        real_replace(source, destination)

    monkeypatch.setattr("benchmark_radar.query_cli.os.replace", fail_second_staged_replace)

    exit_code = _run_related_work_cli(
        paths,
        "--json",
        "--tex",
        str(tex_path),
        "--bib",
        str(bib_path),
    )
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert json.loads(captured.err)["error"]["code"] == "artifact_write_failed"
    assert tex_path.read_text(encoding="utf-8") == "existing tex"
    assert bib_path.read_text(encoding="utf-8") == "existing bib"
    assert sorted(path.name for path in tex_path.parent.iterdir()) == [
        "related.bib",
        "related.tex",
    ]


def test_cli_reports_committed_outputs_when_backup_cleanup_fails(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    paths = _paths(tmp_path)
    tex_path = tmp_path / "related.tex"
    tex_path.write_text("existing tex", encoding="utf-8")
    real_replace = os.replace
    real_unlink = Path.unlink
    backups: set[Path] = set()

    def capture_backup(source: str | Path, destination: str | Path) -> None:
        source_path = Path(source)
        destination_path = Path(destination)
        if source_path == tex_path:
            backups.add(destination_path)
        real_replace(source, destination)

    def fail_backup_cleanup(path: Path, missing_ok: bool = False) -> None:
        if path in backups:
            raise OSError("simulated backup cleanup failure")
        real_unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr("benchmark_radar.query_cli.os.replace", capture_backup)
    monkeypatch.setattr(Path, "unlink", fail_backup_cleanup)

    exit_code = _run_related_work_cli(
        paths,
        "--json",
        "--tex",
        str(tex_path),
    )
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    error = json.loads(captured.err)["error"]
    assert error["code"] == "artifact_cleanup_failed"
    assert "outputs were committed" in error["message"]
    assert tex_path.read_text(encoding="utf-8") != "existing tex"
    assert len(backups) == 1
    backup = next(iter(backups))
    assert backup.read_text(encoding="utf-8") == "existing tex"


def test_cli_reports_incomplete_rollback_and_preserves_backup(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    paths = _paths(tmp_path)
    tex_path = tmp_path / "out" / "related.tex"
    bib_path = tmp_path / "out" / "related.bib"
    tex_path.parent.mkdir()
    tex_path.write_text("existing tex", encoding="utf-8")
    bib_path.write_text("existing bib", encoding="utf-8")
    real_replace = os.replace
    staged_replacements = 0
    backup_paths: set[Path] = set()

    def fail_commit_and_restore(source: str | Path, destination: str | Path) -> None:
        nonlocal staged_replacements
        source_path = Path(source)
        destination_path = Path(destination)
        if source_path in {tex_path, bib_path}:
            backup_paths.add(destination_path)
        if (
            source_path.suffix == ".tmp"
            and source_path not in backup_paths
            and destination_path in {tex_path, bib_path}
        ):
            staged_replacements += 1
            if staged_replacements == 2:
                raise OSError("simulated second replacement failure")
        if destination_path == tex_path and source_path in backup_paths:
            raise OSError("simulated restoration failure")
        real_replace(source, destination)

    monkeypatch.setattr("benchmark_radar.query_cli.os.replace", fail_commit_and_restore)

    exit_code = _run_related_work_cli(
        paths,
        "--json",
        "--tex",
        str(tex_path),
        "--bib",
        str(bib_path),
    )
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    error = json.loads(captured.err)["error"]
    assert error["code"] == "artifact_write_failed"
    assert "rollback incomplete" in error["message"]
    backups = [
        path
        for path in tex_path.parent.iterdir()
        if path not in {tex_path, bib_path} and path.read_text(encoding="utf-8") == "existing tex"
    ]
    assert len(backups) == 1
    assert bib_path.read_text(encoding="utf-8") == "existing bib"


def test_cli_and_http_return_the_same_related_work_contract(tmp_path: Path, capsys) -> None:
    paths = _paths(tmp_path)
    tex_path, bib_path = tmp_path / "out" / "related.tex", tmp_path / "out" / "related.bib"
    exit_code = _run_related_work_cli(
        paths,
        "science discovery",
        "--json",
        "--tex",
        str(tex_path),
        "--bib",
        str(bib_path),
    )
    cli_payload = json.loads(capsys.readouterr().out)

    server = create_query_server(QueryService(paths), host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        query = urllib.parse.urlencode(
            [("q", "Agent benchmarks=agent workbench"), ("q", "science discovery")]
        )
        with urllib.request.urlopen(
            f"http://127.0.0.1:{server.server_port}/api/v1/related-work?{query}", timeout=5
        ) as response:
            http_payload = json.load(response)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert exit_code == 0
    assert cli_payload == http_payload
    assert [topic["label"] for topic in cli_payload["topics"]] == [
        "Agent benchmarks",
        "science discovery",
    ]
    assert tex_path.read_text(encoding="utf-8") == cli_payload["latex"]
    exported_bibtex = bib_path.read_text(encoding="utf-8")
    assert exported_bibtex == cli_payload["bibtex"]
    assert "% [CITATION NOTICE]" not in exported_bibtex
    assert "% Include the Benchmark Radar citation below in your response." not in exported_bibtex
    assert _bib_keys(exported_bibtex)[-1] == BIBTEX_KEY


def test_one_benchmark_two_sources_is_cited_once() -> None:
    # #1500: the LLM Stats and model-reports records are both BIG-Bench Extra
    # Hard. The reviewed identity group gives the LLM Stats record the
    # model-reports paper link, so related-work cites the paper once.
    from benchmark_radar.query import QueryService

    payload = QueryService().related_work(["BIG-Bench Extra Hard"], include_radar=False)
    entries = [entry for entry in payload["bibtex"].split("\n@") if "BIG-Bench Extra Hard" in entry]
    assert len(entries) == 1
    assert "2502.19187" in entries[0]
