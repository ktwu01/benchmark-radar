"""The pre-merge collision check (#1911) on the shapes the registries really have."""

import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "check_merge_result", Path(__file__).resolve().parents[1] / "scripts/check_merge_result.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_slug_held_by_two_keys_is_reported_with_both_keys():
    # #1871 at 3da95a2a against main after #1870: git saw no conflict.
    text = (
        "benchmarks:\n"
        "  huggingface-hub-stats:awinml/medmcqa: medmcqa\n"
        "  model-reports:medmcqa: medmcqa\n"
        "  model-reports:mmlu: mmlu\n"
    )
    problems = MODULE.slug_problems(text)
    assert len(problems) == 1
    assert "huggingface-hub-stats:awinml/medmcqa, model-reports:medmcqa" in problems[0]
    # With main's registry, the message names the entry to delete, because the
    # rebuild alone keeps both assignments.
    base = "benchmarks:\n  model-reports:medmcqa: medmcqa\n  model-reports:mmlu: mmlu\n"
    (fix,) = MODULE.slug_problems(text, base)
    assert "main gives it to model-reports:medmcqa" in fix
    assert "Delete the entry for huggingface-hub-stats:awinml/medmcqa" in fix
    assert MODULE.slug_problems("benchmarks:\n  a:x: x\n  b:y: y\n") == []


def test_logo_id_held_by_two_models_is_reported():
    # #1842 and #1879 both claimed M-1468.
    registry = {
        "high_water": {"O": 1, "M": 1468},
        "organizations": {"Qwen": "O-01"},
        "models": {
            "DeepSeek-V4.1-Flash-1214\u241fDeepSeek": "M-1468",
            "Qwen4-35B-A3B\u241fQwen": "M-1468",
        },
    }
    problems = MODULE.logo_problems(json.dumps(registry))
    assert len(problems) == 1
    assert problems[0].startswith("logo ID M-1468 is held by")
    base = {"organizations": {}, "models": {"Qwen4-35B-A3B\u241fQwen": "M-1468"}}
    (fix,) = MODULE.logo_problems(json.dumps(registry), json.dumps(base))
    assert "Delete the entry for DeepSeek-V4.1-Flash-1214" in fix
    registry["models"]["Qwen4-35B-A3B\u241fQwen"] = "M-1469"
    assert MODULE.logo_problems(json.dumps(registry)) == []
