"""Model Card Adoption Rank: which benchmarks frontier model cards actually report.

Issue #83 asked for a queryable registry of every benchmark result in every
model card, keyed by evaluation configuration. That is the right destination and
the wrong first step: it cannot produce a single row until a per-vendor PDF
parser exists, and every row it did produce would carry a score that is
incomparable to the score beside it.

This module implements the tractable core of that idea. It counts *mentions*,
not scores. A mention is the one fact that survives the configuration caveats
the issue itself raises: it does not matter whether a card ran AIME at pass@1 or
consensus@64 with a Python tool, the card still chose to put AIME in front of
its readers. Adoption is therefore a claim about vendor attention, and this
module is careful never to present it as a claim about benchmark quality.

The counted unit is the document, not the result row. A card reporting AIME in
four configurations adds one to AIME's adoption count, exactly like a card
reporting it once, so a verbose appendix cannot outvote a different vendor.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from .catalog_opencompass import _clean_license

# The single date format JavaScript's Date constructor parses reliably. See
# `_require_date` for why the ISO 8601 standard is too wide a target here.
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

REGISTRY_SCHEMA_VERSION = 1

DEFAULT_REGISTRY_PATH = Path("data/model_cards.yml")

# Domains carry no ordering: `math` is not above or below `coding`. They exist
# so a reader can ask "what does this field measure" without the leaderboard
# implying a hierarchy between fields.
#
# `caveat` is required, not optional. The ranking's headline risk is being read
# as a quality ordering, and the per-row caveat is what stops a saturated or
# contaminated benchmark from sitting near the top with no qualification. A
# registry that may omit it can publish exactly the misreading this feature is
# built to prevent, so the guarantee is enforced for any registry rather than
# spot-checked on the shipped one.
_REQUIRED_BENCHMARK_FIELDS = ("id", "name", "domain", "caveat")
_REQUIRED_CARD_FIELDS = ("id", "organization", "model", "url", "benchmarks")
MODEL_KINDS = ("language_agent", "image_video", "speech_audio", "embedding", "specialized")
DEFAULT_MODEL_KIND = "language_agent"
# Documents that cite benchmarks without being a lab's report on its own model:
# a benchmark publisher's leaderboard, or a third party's evaluation paper. Their
# score rows stay citable; they never count as an adoption.
SOURCE_DOCUMENT_TYPES = ("benchmark_leaderboard", "evaluation_paper")
_REQUIRED_SOURCE_DOCUMENT_FIELDS = ("id", "name", "publisher", "url", "document_type", "benchmarks")


def _benchmark_summary(benchmark: dict[str, Any]) -> dict[str, Any]:
    """The benchmark fields that travel with a card in the card->benchmark link.

    Deliberately the same projection used to build the leaderboard entry, so the
    two directions of the link cannot describe one benchmark differently.
    """
    return {
        "benchmark_id": str(benchmark["id"]),
        "name": str(benchmark["name"]),
        "domain": str(benchmark["domain"]),
        "url": str(benchmark.get("url") or "") or None,
        "released": str(benchmark["released"]) if benchmark.get("released") else None,
        "caveat": (str(benchmark["caveat"]).strip() if benchmark.get("caveat") else None),
        "audits": _benchmark_audits(benchmark) or None,
    }


def _benchmark_audits(benchmark: dict[str, Any]) -> list[dict[str, Any]]:
    """The benchmark's independent audit records, in publishable form.

    The registry writes `audit_date` unquoted, which PyYAML reads as a date
    object, and every surface these projections feed is JSON. Dates are
    therefore stringified here, exactly as `released` and `published` are at
    their projections. Nothing else is rewritten: auditor, finding, audit URL
    and receipts travel as recorded, so a reader can check the audit against
    its source rather than trusting a summary of it.
    """
    audits = []
    for audit in benchmark.get("audits") or []:
        published = {}
        for field, value in audit.items():
            if isinstance(value, datetime):
                value = value.date().isoformat()
            elif isinstance(value, date):
                value = value.isoformat()
            published[str(field)] = value
        audits.append(published)
    return audits


_OPENNESS_STATUSES = ("open", "restricted", "unknown")
_OPENNESS_FIELDS = frozenset(
    {"status", "basis", "code_license", "data_license", "data_located", "evidence"}
)


def _benchmark_openness(benchmark: dict[str, Any]) -> dict[str, Any] | None:
    """The benchmark's reviewed openness, in the catalog's openness shape.

    ``None`` when the registry records no review, so the catalog keeps its
    ``unknown`` default rather than inventing one. When a review exists it is
    copied through, never recomputed: the status is the reviewer's answer,
    and the licences and evidence are what it rests on. Evidence URLs take the
    ``{evidence_url, locator}`` form the other catalog sources publish, which
    is the form the record page renders.
    """
    openness = benchmark.get("openness")
    if openness is None:
        return None
    # Licences go through the cleaner the OpenCompass records use, so one
    # catalog field means one thing whatever the source: a placeholder such
    # as `unknown`, `none_found`, `other` or `NOASSERTION` reads as no
    # established licence, never as a licence of that name, and SPDX casing
    # matches across sources.
    code_license, code_license_note = _clean_license(openness.get("code_license"))
    data_license, data_license_note = _clean_license(openness.get("data_license"))
    return {
        "status": str(openness["status"]),
        "basis": str(openness["basis"]) if openness.get("basis") else None,
        "code_license": code_license,
        "code_license_note": code_license_note,
        "data_license": data_license,
        "data_license_note": data_license_note,
        "data_located": str(openness["data_located"]) if openness.get("data_located") else None,
        "access_gate": None,
        "link_status": None,
        "evidence": [
            {"evidence_url": str(url), "locator": None} for url in openness.get("evidence") or []
        ],
    }


def _validate_openness(openness: Any, *, label: str) -> None:
    """Reject an openness block the catalog could not publish as recorded."""
    if not isinstance(openness, dict):
        raise ModelCardRegistryError(f"{label} must be a mapping")
    unexpected = sorted(set(openness) - _OPENNESS_FIELDS)
    if unexpected:
        raise ModelCardRegistryError(f"{label} has unexpected fields {unexpected}")
    if openness.get("status") not in _OPENNESS_STATUSES:
        raise ModelCardRegistryError(
            f"{label} status must be one of {list(_OPENNESS_STATUSES)}, "
            f"not {openness.get('status')!r}"
        )
    for field in ("basis", "code_license", "data_license", "data_located"):
        value = openness.get(field)
        if value is not None and not (isinstance(value, str) and value.strip()):
            raise ModelCardRegistryError(f"{label} {field} must be a non-empty string")
    evidence = openness.get("evidence")
    if evidence is not None:
        if not isinstance(evidence, list):
            raise ModelCardRegistryError(f"{label} evidence must be a list")
        for url in evidence:
            _require_http_url(url, label=f"{label} evidence")


class _descending:
    """Sort one key in reverse while its tie-breakers stay ascending.

    `sorted(reverse=True)` reverses the whole tuple, which would also flip
    organization and model into Z-to-A for cards sharing a date. Negating the
    key is the usual alternative and is unavailable here: these are ISO date
    strings, not numbers. Wrapping just the date inverts that one comparison
    and leaves the rest of the tuple alone.
    """

    __slots__ = ("value",)

    def __init__(self, value: str) -> None:
        self.value = value

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, _descending):
            return NotImplemented
        return self.value == other.value

    def __lt__(self, other: _descending) -> bool:
        return other.value < self.value


class ModelCardRegistryError(ValueError):
    """Raised when the curated registry is internally inconsistent."""


def _require(value: Any, fields: tuple[str, ...], *, label: str) -> None:
    if not isinstance(value, dict):
        raise ModelCardRegistryError(f"{label} must be a mapping")
    # A whitespace-only string is a missing field, not a present one: it
    # satisfies a truthiness check while carrying no information for a reader.
    missing = [
        field
        for field in fields
        if not value.get(field) or (isinstance(value[field], str) and not value[field].strip())
    ]
    if missing:
        raise ModelCardRegistryError(f"{label} is missing fields: {', '.join(missing)}")


def _require_date(value: Any, *, label: str) -> None:
    """Reject a date the browser cannot format.

    These values reach `Intl.DateTimeFormat` unmodified, and it throws a
    RangeError on an unparseable one. The dashboard's initialization catch
    treats that as an unusable data file and hides *every* view, so a single
    typo in one optional field would take Today and Trends down with the
    leaderboard. Failing the build here keeps that blast radius at zero.

    `date.fromisoformat` alone is too permissive to protect that: on Python
    3.11+ it also accepts `20250807` and `2025-W32-4`, both of which are valid
    ISO 8601 and both of which JavaScript's Date parses to Invalid Date. The
    check is therefore against the one format the browser accepts, not against
    the standard.
    """
    # `datetime` subclasses `date`, and PyYAML returns one for any value
    # carrying a time. It would serialize as "2025-08-07 00:00:00+05:30", which
    # the dashboard's UTC formatter renders as August 6: a silently wrong date
    # rather than a rejected one. Only a plain calendar date is accepted.
    if type(value) is date:
        return
    text = str(value)
    if not _ISO_DATE.fullmatch(text):
        raise ModelCardRegistryError(f"{label} must be an ISO date (YYYY-MM-DD)")
    try:
        date.fromisoformat(text)
    except ValueError as error:
        raise ModelCardRegistryError(f"{label} is not a real calendar date") from error


def _require_http_url(value: Any, *, label: str) -> None:
    """Reject a link that is not an HTTP(S) URL naming a host.

    A prefix check alone is not enough: `https:///path` and `http:foo` both
    carry an HTTP scheme but no host, so the published href names no server
    and renders as a dead link on every surface that publishes it. Parsing
    the URL and requiring a non-empty netloc closes that gap.
    """
    try:
        parsed = urlsplit(str(value))
    except ValueError as error:
        raise ModelCardRegistryError(f"{label} is not a parseable URL: {value}") from error
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ModelCardRegistryError(f"{label} must be HTTP(S) with a host: {value}")


def load_registry(path: Path = DEFAULT_REGISTRY_PATH) -> dict[str, Any]:
    """Read and validate the curated model card registry.

    Validation is strict on purpose. The leaderboard's only claim is "this many
    distinct cards reported this benchmark", and a benchmark id that appears in
    a card but not in the benchmark block would silently create a phantom entry
    with an adoption count of one. That is indistinguishable from a real
    benchmark nobody adopted, so it is rejected rather than tolerated.
    """
    if not path.exists():
        raise ModelCardRegistryError(f"{path}: registry file not found")
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ModelCardRegistryError(f"{path}: registry must be a mapping")
    version = document.get("schema_version")
    if version != REGISTRY_SCHEMA_VERSION:
        raise ModelCardRegistryError(f"{path}: unsupported schema_version {version!r}")

    benchmarks = document.get("benchmarks")
    cards = document.get("model_cards")
    source_documents = document.get("source_documents", [])
    if not isinstance(benchmarks, list) or not benchmarks:
        raise ModelCardRegistryError(f"{path}: benchmarks must be a non-empty array")
    if not isinstance(cards, list) or not cards:
        raise ModelCardRegistryError(f"{path}: model_cards must be a non-empty array")
    if not isinstance(source_documents, list):
        raise ModelCardRegistryError(f"{path}: source_documents must be an array")

    by_id: dict[str, dict[str, Any]] = {}
    for index, benchmark in enumerate(benchmarks):
        _require(benchmark, _REQUIRED_BENCHMARK_FIELDS, label=f"{path}: benchmark {index}")
        benchmark_id = str(benchmark["id"])
        if benchmark_id in by_id:
            raise ModelCardRegistryError(f"{path}: duplicate benchmark id {benchmark_id!r}")
        # `aliases: SWE-bench Verified` is the natural thing to write and is a
        # YAML scalar, which iterates per character: the published registry
        # would carry ['S', 'W', 'E', ...] and every alias search would miss,
        # silently rather than loudly.
        if benchmark.get("aliases") is not None and not isinstance(benchmark["aliases"], list):
            raise ModelCardRegistryError(
                f"{path}: benchmark {benchmark_id!r} aliases must be a list"
            )
        # Validated on the same terms as a card's dates: `released` is rendered
        # by the same browser formatter and is filterable, so an unparseable
        # value here would take the whole dashboard down exactly as one in
        # `published` would.
        if benchmark.get("released"):
            _require_date(
                benchmark["released"], label=f"{path}: benchmark {benchmark_id!r} released"
            )
        # Audits get the same checks as the benchmark's own fields. An audit
        # date reaches the same browser formatter as `released`, so a
        # malformed one (a string `_require_date` would reject; a YAML date
        # object is the form in use and is accepted) would break the
        # dashboard the same way, and an audit or receipt link that is not
        # HTTP(S) with a host would render as a dead or unsafe href on
        # every surface that publishes the audit.
        audits = benchmark.get("audits")
        if audits is not None:
            if not isinstance(audits, list):
                raise ModelCardRegistryError(
                    f"{path}: benchmark {benchmark_id!r} audits must be a list"
                )
            for audit_index, audit in enumerate(audits):
                audit_label = f"{path}: benchmark {benchmark_id!r} audit {audit_index}"
                if not isinstance(audit, dict):
                    raise ModelCardRegistryError(f"{audit_label} must be a mapping")
                if audit.get("audit_date"):
                    _require_date(audit["audit_date"], label=f"{audit_label} audit_date")
                audit_url = audit.get("audit_url")
                if audit_url:
                    _require_http_url(audit_url, label=f"{audit_label} audit_url")
                receipts = audit.get("receipts")
                if receipts is not None:
                    if not isinstance(receipts, list):
                        raise ModelCardRegistryError(f"{audit_label} receipts must be a list")
                    for receipt in receipts:
                        _require_http_url(receipt, label=f"{audit_label} receipt")
        # A reviewed openness block reaches the record page through the
        # catalog, so it is checked here on the terms the page renders it on.
        if benchmark.get("openness") is not None:
            _validate_openness(
                benchmark["openness"], label=f"{path}: benchmark {benchmark_id!r} openness"
            )
        by_id[benchmark_id] = benchmark

    seen_cards: set[str] = set()
    seen_urls: dict[str, str] = {}
    release_groups: dict[str, tuple[str, str, str]] = {}
    for index, card in enumerate(cards):
        _require(card, _REQUIRED_CARD_FIELDS, label=f"{path}: model card {index}")
        card_id = str(card["id"])
        if card_id in seen_cards:
            raise ModelCardRegistryError(f"{path}: duplicate model card id {card_id!r}")
        seen_cards.add(card_id)
        model_kind = card.get("model_kind")
        if model_kind is not None:
            if not isinstance(model_kind, str) or model_kind not in MODEL_KINDS:
                raise ModelCardRegistryError(
                    f"{path}: model card {card_id!r} model_kind must be one of "
                    f"{list(MODEL_KINDS)}, not {model_kind!r}"
                )
        resolved_kind = model_kind or DEFAULT_MODEL_KIND
        release_id = card.get("release_id")
        if release_id is not None:
            if not isinstance(release_id, str) or not release_id.strip():
                raise ModelCardRegistryError(
                    f"{path}: model card {card_id!r} release_id must be a non-empty string"
                )
            release_id = release_id.strip()
            organization = str(card["organization"])
            existing_group = release_groups.get(release_id)
            if existing_group is None:
                release_groups[release_id] = (card_id, organization, resolved_kind)
            else:
                first_id, first_org, first_kind = existing_group
                if organization != first_org:
                    raise ModelCardRegistryError(
                        f"{path}: release_id {release_id!r} spans organizations "
                        f"{first_org!r} ({first_id}) and {organization!r} ({card_id})"
                    )
                if resolved_kind != first_kind:
                    raise ModelCardRegistryError(
                        f"{path}: release_id {release_id!r} spans model_kinds "
                        f"{first_kind!r} ({first_id}) and {resolved_kind!r} ({card_id})"
                    )
        # The counting unit is the document, so the same document entered twice
        # under two ids would add two adoptions to every benchmark it lists and
        # reorder the ranking. A distinct id is not evidence of a distinct
        # document; the URL is what identifies one.
        url = str(card["url"])
        # Compared without the fragment: `#results` names a location inside a
        # document, not a different document, so the two forms are one card
        # and must not each add an adoption.
        key = urlsplit(url)._replace(fragment="").geturl()
        if key in seen_urls:
            raise ModelCardRegistryError(
                f"{path}: model card {card_id!r} repeats the document URL already "
                f"registered by {seen_urls[key]!r}: {url}"
            )
        seen_urls[key] = card_id
        if not isinstance(card["benchmarks"], list):
            raise ModelCardRegistryError(
                f"{path}: model card {card_id!r} benchmarks must be a list"
            )
        unknown = sorted({str(ref) for ref in card["benchmarks"]} - by_id.keys())
        if unknown:
            raise ModelCardRegistryError(
                f"{path}: model card {card_id!r} references unknown benchmarks: "
                f"{', '.join(unknown)}"
            )
        if not str(card["url"]).startswith(("https://", "http://")):
            raise ModelCardRegistryError(f"{path}: model card {card_id!r} url must be HTTP(S)")
        for field in ("published", "retrieved_at"):
            if card.get(field):
                _require_date(card[field], label=f"{path}: model card {card_id!r} {field}")

        # A card cannot report a benchmark that did not exist when it was
        # published. Every date here is individually well-formed, so nothing
        # above catches the contradiction, and the resulting edge is invisible in
        # the ranking: it just quietly adds one adoption. Three such edges were
        # in the first draft of the 2026 expansion, each a different mistake --
        # a wrong `released` date, and two benchmarks attributed to cards that
        # reported a different instrument. Checking the pair is what tells those
        # apart from correct data.
        #
        # Compared as ISO strings, and only when both dates are present: a
        # benchmark with no recorded release date cannot be placed on the
        # timeline, so it is not evidence of anything either way.
        #
        # `revised` is the escape hatch for a document that legitimately gained a
        # benchmark after first publication: an arXiv report reaching v3, or a
        # living model card a vendor keeps editing in place. Those are real, and
        # for them `published` is the original date while the contents are newer.
        # It is opt-in per card rather than a blanket relaxation, because the
        # common case is still a data error and silently allowing every later
        # benchmark would give back the three edges this check just caught. A
        # card claiming a revision must name the date it was revised to, which is
        # a checkable claim about the document.
        published = str(card["published"]) if card.get("published") else ""
        if card.get("revised"):
            _require_date(card["revised"], label=f"{path}: model card {card_id!r} revised")
            if published and str(card["revised"]) < published:
                raise ModelCardRegistryError(
                    f"{path}: model card {card_id!r} revised {card['revised']} "
                    f"precedes its published date {published}"
                )
        # The revision date is the cutoff when one is recorded: the document as
        # read at that point is what the mentions were taken from.
        cutoff = str(card["revised"]) if card.get("revised") else published
        if cutoff:
            impossible = sorted(
                f"{ref} (released {by_id[ref]['released']})"
                for ref in {str(ref) for ref in card["benchmarks"]}
                if by_id[ref].get("released") and str(by_id[ref]["released"]) > cutoff
            )
            if impossible:
                raise ModelCardRegistryError(
                    f"{path}: model card {card_id!r} ({cutoff}) reports benchmarks "
                    f"released after it: {', '.join(impossible)}. If the document was "
                    f"revised after publication, record the revision date as `revised`"
                )

    seen_documents: set[str] = set(seen_cards)
    for index, source in enumerate(source_documents):
        label = f"{path}: source document {index}"
        _require(source, _REQUIRED_SOURCE_DOCUMENT_FIELDS, label=label)
        source_id = str(source["id"])
        if source_id in seen_documents:
            raise ModelCardRegistryError(f"{path}: duplicate source document id {source_id!r}")
        seen_documents.add(source_id)
        if not str(source["url"]).startswith(("https://", "http://")):
            raise ModelCardRegistryError(f"{label} url must be HTTP(S)")
        if not isinstance(source["benchmarks"], list):
            raise ModelCardRegistryError(f"{label} benchmarks must be a list")
        unknown = sorted({str(ref) for ref in source["benchmarks"]} - by_id.keys())
        if unknown:
            raise ModelCardRegistryError(
                f"{label} references unknown benchmarks: {', '.join(unknown)}"
            )
        if str(source["document_type"]) not in SOURCE_DOCUMENT_TYPES:
            raise ModelCardRegistryError(
                f"{label} must use a non-adoption document_type: {', '.join(SOURCE_DOCUMENT_TYPES)}"
            )
        key = urlsplit(str(source["url"]))._replace(fragment="").geturl()
        if key in seen_urls:
            raise ModelCardRegistryError(f"{label} repeats a registered document URL")
        seen_urls[key] = source_id
        for field in ("published", "retrieved_at"):
            if source.get(field):
                _require_date(source[field], label=f"{label} {field}")

    return {
        "benchmarks": benchmarks,
        "model_cards": cards,
        "source_documents": source_documents,
    }


def compiled_provenance(card: dict[str, Any], benchmark_id: str) -> dict[str, Any]:
    """Provenance of a card imported from a compiled source, empty for a hand-read card.

    A compiled card's mentions were read by the source's author, sometimes from a secondary
    transcription, so every published copy of the mention carries that qualification.
    """
    if not card.get("compiled_from"):
        return {}
    return {
        "compiled_from": str(card["compiled_from"]),
        "compiled_as_of": str(card.get("compiled_as_of") or "") or None,
        "basis": str(card.get("basis") or "") or None,
        "tracker_only": benchmark_id in {str(b) for b in card.get("tracker_benchmarks", [])},
    }


def adoption_rank(registry: dict[str, Any]) -> dict[str, Any]:
    """Rank benchmarks by how many distinct model cards report them.

    Two counts are published side by side and neither is the "real" one:

    ``card_count``
        How many documents report the benchmark. This is the headline: it is
        what "popular in model cards" literally means.
    ``organization_count``
        How many distinct publishers report it. A benchmark carried by six
        cards from one vendor is a house style; the same six cards from six
        vendors is a shared standard. Ranking on cards alone cannot tell those
        apart, so the organization count breaks ties and is shown next to the
        headline rather than folded into it.

    Ordering is total and deterministic: cards, then organizations, then name.
    No score is combined out of the two, because any weighting would be an
    invented judgement presented as a measurement.
    """
    cards = registry["model_cards"]
    benchmarks = {str(benchmark["id"]): benchmark for benchmark in registry["benchmarks"]}

    card_counts: Counter[str] = Counter()
    organizations: dict[str, set[str]] = {}
    adopters: dict[str, list[dict[str, Any]]] = {}

    for card in cards:
        organization = str(card["organization"])
        # A set: a card listing the same benchmark twice, or listing two
        # aliases that resolve to one id, still counts once.
        for benchmark_id in sorted({str(ref) for ref in card["benchmarks"]}):
            card_counts[benchmark_id] += 1
            organizations.setdefault(benchmark_id, set()).add(organization)
            adopter = {
                "model_card_id": str(card["id"]),
                "organization": organization,
                "model": str(card["model"]),
                "model_kind": str(card.get("model_kind") or DEFAULT_MODEL_KIND),
                "release_id": str(card.get("release_id") or card["id"]).strip(),
                "document_type": str(card.get("document_type") or "model_card"),
                "published": str(card["published"]) if card.get("published") else None,
                "url": str(card["url"]),
            }
            adopter.update(compiled_provenance(card, benchmark_id))
            adopters.setdefault(benchmark_id, []).append(adopter)

    total_cards = len(cards)
    entries = []
    for benchmark_id, benchmark in benchmarks.items():
        count = card_counts.get(benchmark_id, 0)
        entries.append(
            {
                "benchmark_id": benchmark_id,
                "name": str(benchmark["name"]),
                "domain": str(benchmark["domain"]),
                "url": str(benchmark.get("url") or "") or None,
                "aliases": [str(alias) for alias in benchmark.get("aliases") or []],
                # The benchmark's own release date, not any card's. Published so
                # a reader can separate a newly *adopted* benchmark from a newly
                # *published* one, and filter the ranking by instrument age.
                "released": str(benchmark["released"]) if benchmark.get("released") else None,
                # The caveat travels with the row. A ranking that shows MMLU
                # high and does not say "saturated and contaminated" invites
                # exactly the reading issue #83 warns against.
                "caveat": (str(benchmark["caveat"]).strip() if benchmark.get("caveat") else None),
                # Independent audits travel with the row for the same reason:
                # a benchmark an auditor has already questioned should not be
                # publishable here with the question left behind in the YAML.
                "audits": _benchmark_audits(benchmark),
                # The reviewed openness, or None when nobody has reviewed it.
                "openness": _benchmark_openness(benchmark),
                "card_count": count,
                "organization_count": len(organizations.get(benchmark_id, set())),
                "organizations": sorted(organizations.get(benchmark_id, set())),
                "adoption_share": round(count / total_cards, 4) if total_cards else 0.0,
                "adopters": sorted(
                    adopters.get(benchmark_id, []),
                    key=lambda entry: (
                        entry["organization"],
                        entry["published"] or "",
                        entry["model"],
                    ),
                ),
            }
        )

    entries.sort(
        key=lambda entry: (
            -entry["card_count"],
            -entry["organization_count"],
            entry["name"],
        )
    )
    for position, entry in enumerate(entries, start=1):
        entry["rank"] = position

    organization_totals = Counter(str(card["organization"]) for card in cards)
    domain_totals = Counter(entry["domain"] for entry in entries if entry["card_count"])

    return {
        "schema_version": REGISTRY_SCHEMA_VERSION,
        "model_card_count": total_cards,
        "benchmark_count": len(entries),
        "organization_count": len(organization_totals),
        "organizations": dict(sorted(organization_totals.items())),
        "domains": dict(sorted(domain_totals.items())),
        # Sorted newest first (issue #90). The previous publisher-then-date
        # order grouped a vendor's whole history together, which buried this
        # month's frontier cards under whichever organization sorted first
        # alphabetically: the newest document in the registry sat halfway down
        # the list. Date is what a reader scanning this roster is actually
        # looking for, and it is the one key that is comparable across vendors.
        #
        # A card with no published date sorts last rather than first: `None`
        # means the date was never established, and an unknown date is not
        # evidence of recency. Organization then model break ties so the order
        # stays total and deterministic for cards sharing a date.
        "model_cards": sorted(
            (
                {
                    "model_card_id": str(card["id"]),
                    "organization": str(card["organization"]),
                    "model": str(card["model"]),
                    "model_kind": str(card.get("model_kind") or DEFAULT_MODEL_KIND),
                    "release_id": str(card.get("release_id") or card["id"]).strip(),
                    "document_type": str(card.get("document_type") or "model_card"),
                    "published": str(card["published"]) if card.get("published") else None,
                    "url": str(card["url"]),
                    "retrieved_at": (
                        str(card["retrieved_at"]) if card.get("retrieved_at") else None
                    ),
                    # Published so a reader can see that a document reporting a
                    # benchmark newer than itself is a recorded revision rather
                    # than a mistake nobody caught.
                    "revised": str(card["revised"]) if card.get("revised") else None,
                    "benchmark_count": len({str(ref) for ref in card["benchmarks"]}),
                    "benchmarks": sorted({str(ref) for ref in card["benchmarks"]}),
                    # The reverse of `entries[].adopters`, and the reason this
                    # registry is a dual link rather than two lists that happen
                    # to agree. Both directions are derived here from the same
                    # validated `card["benchmarks"]`, so "which cards report
                    # benchmark X" and "which benchmarks does card Y report"
                    # cannot disagree: `test_adoption_rank_links_are_exact
                    # _inverses` asserts the two edge sets are identical.
                    #
                    # The full record travels, not just the id, so a reader
                    # expanding a card sees each benchmark's domain, release
                    # date and caveat without having to join against `entries`
                    # in the browser.
                    "reported_benchmarks": [
                        _benchmark_summary(benchmarks[benchmark_id])
                        # The id is the final key, not decoration: domain and
                        # lowercased name can both tie between two distinct
                        # benchmarks, and the input is a set, so without a
                        # unique tie-breaker their published order would vary
                        # with PYTHONHASHSEED. The inverse-property test would
                        # not catch it -- it compares sets -- so the ordering
                        # has to be total here.
                        for benchmark_id in sorted(
                            {str(ref) for ref in card["benchmarks"]},
                            key=lambda ref: (
                                benchmarks[ref]["domain"],
                                str(benchmarks[ref]["name"]).lower(),
                                ref,
                            ),
                        )
                    ],
                }
                for card in cards
            ),
            key=lambda card: (
                card["published"] is None,
                _descending(card["published"] or ""),
                card["organization"],
                card["model"],
                # Z.ai published a GLM-5 model card and a GLM-5 technical
                # report on the same day, which ties every key above. Without
                # a unique final key their order would follow their position in
                # the YAML file, so editing an unrelated part of the registry
                # could reorder the published roster. The id is the only field
                # guaranteed distinct.
                card["document_type"],
                card["model_card_id"],
            ),
        ),
        "entries": entries,
        # Stated in the data rather than only in the UI, so any consumer of
        # radar.json inherits the caveat instead of re-deriving the ranking's
        # meaning from its column headers.
        # Plain words on purpose (issue #241): "vendor attention", "saturated"
        # and "contaminated" all named the right ideas in vocabulary a reader
        # has to already have. The claim is unchanged -- a benchmark near the
        # top is one everybody reports, which is not the same as a good one.
        "measures": (
            "When an AI lab releases a model, it publishes a report listing the "
            "tests it ran. This counts how many of those reports mention each "
            "test. A test near the top is one almost everyone runs, which is not "
            "the same as a good one: labs keep running a popular test out of "
            "habit, even after the scores stop telling anyone much."
        ),
    }


def build_adoption_rank(path: Path = DEFAULT_REGISTRY_PATH) -> dict[str, Any]:
    return adoption_rank(load_registry(path))
