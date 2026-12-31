from __future__ import annotations

import pytest
import yaml

from benchmark_radar.catalog import CatalogError
from benchmark_radar.design_fields import (
    DEFAULT_PATH,
    UNKNOWN,
    design_fields_for,
    load_design_fields,
)

RECORDS = [{"key": "github:example/bench"}, {"key": "arxiv:2601.00001"}]


def _with_reviews(tmp_path, reviews):
    payload = yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8"))
    payload["reviews"] = reviews
    path = tmp_path / "design_fields.yml"
    path.write_text(yaml.safe_dump(payload, allow_unicode=True), encoding="utf-8")
    return path


def test_the_committed_file_defines_six_fields_that_all_take_unknown():
    loaded = load_design_fields(RECORDS)
    assert len(loaded["fields"]) == 6
    for allowed in loaded["fields"].values():
        for values in allowed.values() if isinstance(allowed, dict) else [allowed]:
            assert values[-1] == UNKNOWN and len(values) > 1


def test_an_unreviewed_record_is_unknown_on_every_field():
    loaded = load_design_fields(RECORDS)
    fields = design_fields_for("github:example/bench", loaded)
    for name, allowed in loaded["fields"].items():
        expected = dict.fromkeys(allowed, UNKNOWN) if isinstance(allowed, dict) else UNKNOWN
        assert fields[name] == expected
    assert fields["design_source"] is None and fields["design_basis"] is None


def test_a_review_sets_only_the_fields_and_parts_it_names(tmp_path):
    path = _with_reviews(
        tmp_path,
        {
            "github:example/bench": {
                "score_type": "binary",
                "verifier_setup": {"scope": "output_only"},
                "source": "https://example.org/bench#scoring",
                "basis": "The scoring section says each task passes when its tests pass.",
            }
        },
    )
    loaded = load_design_fields(RECORDS, path)
    fields = design_fields_for("github:example/bench", loaded)
    assert fields["score_type"] == "binary"
    assert fields["verifier_setup"] == {"location": UNKNOWN, "scope": "output_only"}
    assert fields["harness"] == UNKNOWN
    assert fields["design_source"] == "https://example.org/bench#scoring"


@pytest.mark.parametrize(
    "entry",
    [
        # A value the field does not allow.
        {"score_type": "pass_at_k", "source": "https://example.org", "basis": "b"},
        # A part the field does not have.
        {"verifier_setup": {"speed": "fast"}, "source": "https://example.org", "basis": "b"},
        # No cited page.
        {"score_type": "binary", "basis": "b"},
        # No basis.
        {"score_type": "binary", "source": "https://example.org"},
        # Nothing set.
        {"source": "https://example.org", "basis": "b"},
        # A field that does not exist.
        {"difficulty": "hard", "source": "https://example.org", "basis": "b"},
    ],
)
def test_a_review_without_cited_allowed_values_is_refused(tmp_path, entry):
    path = _with_reviews(tmp_path, {"github:example/bench": entry})
    with pytest.raises(CatalogError):
        load_design_fields(RECORDS, path)


def test_a_review_of_a_record_not_in_the_catalog_is_refused(tmp_path):
    path = _with_reviews(
        tmp_path,
        {"github:gone/bench": {"score_type": "binary", "source": "https://x.org", "basis": "b"}},
    )
    with pytest.raises(CatalogError):
        load_design_fields(RECORDS, path)
