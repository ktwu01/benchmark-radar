"""Five closed axes for every catalog record (#1815).

`subject`, `skill`, `modality`, `interaction` and `goal` each answer one
question about a benchmark, so a coding benchmark run by an agent is found by
its subject and by its interaction. Every record takes one value on each axis,
and `unknown` when its source says too little.

`axes_basis` names the evidence behind the values:

- `labels`: the source's own labels, read through data/catalog/axis_lexicon.yml;
- `labels_and_description`: the labels plus a phrase in the source's description;
- `same_name`: reviewed records of the same benchmark in another source;
- `reviewed`: at least one value was set in data/catalog/axis_reviews.yml;
- `unknown`: none of these.

Nothing here reads a benchmark's name, except through a reviewed entry. Source
`categories` stay as published; the axes are a classification beside them.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

from . import axis_patterns as patterns
from .catalog import CatalogError

DEFAULT_LEXICON_PATH = Path("data/catalog/axis_lexicon.yml")
DEFAULT_REVIEWS_PATH = Path("data/catalog/axis_reviews.yml")

UNKNOWN = "unknown"

# The values of each axis. The order breaks ties between equally supported
# values, so the narrower one comes first.
AXES: dict[str, tuple[str, ...]] = {
    "subject": (
        "coding",
        "math",
        "science",
        "professional",
        "robotics_embodied",
        "cybersecurity",
        "humanities_academic",
        "general",
        UNKNOWN,
    ),
    "skill": (
        "tool_use",
        "retrieval",
        "perception",
        "generation",
        "reasoning",
        "knowledge",
        "language",
        "composite",
        UNKNOWN,
    ),
    "modality": (
        "multimodal",
        "video",
        "audio",
        "spatial_embodied",
        "image",
        "text",
        UNKNOWN,
    ),
    "interaction": ("agentic", "multi_turn", "single_turn", UNKNOWN),
    "goal": ("safety", "reliability", "capability", UNKNOWN),
}

# The axes that axis_reviews.yml can set alone, in a section of the same name.
GROUPED_REVIEWS = ("subject", "skill", "modality", "interaction")

# A label names one class. Subject classes say what the benchmark is about;
# layer classes say what is exercised. When both have support, the subject
# leads, so a visual physics benchmark is about science. The order breaks ties.
SUBJECT_CLASSES = (
    "coding_se",
    "math_logic",
    "science_research",
    "applied_verticals",
    "safety_security",
)
LAYER_CLASSES = (
    "agentic_tool_use",
    "multimodal_perception",
    "knowledge_factuality",
    "language_communication",
)
CLASSES = (*SUBJECT_CLASSES, *LAYER_CLASSES, "general_composite")
# Share of the leading layer's weight a subject needs to lead.
SUBJECT_SHARE = 0.5

# OpenCompass `dimensions`, the model-report `domain` and the Artificial
# Analysis categories are first-level labels. Free tag lists count less.
FIRST_LEVEL_WEIGHT = 10.0
LABEL_WEIGHT = 6.0
CARD_TAG_WEIGHT = 3.0
DESCRIPTION_WEIGHT = 2.0
BROAD_MULTIPLIER = 0.15

# Topics that say nothing beyond their class.
GENERAL_TOPICS = frozenset(
    {
        "agent_general",
        "code_general",
        "math_general",
        "science_general",
        "knowledge_general",
        "language_general",
        "multimodal_general",
        "safety_general",
        "vertical_general",
        "general_capability",
    }
)
REASONING_TOPICS = frozenset({"logical_puzzle_reasoning", "abstract_reasoning"})
RETRIEVAL_TOPIC = "web_browsing_deep_research"
RELIABILITY_TOPICS = frozenset({"factuality_hallucination", "robustness_consistency"})

# These labels name a topic. Sources put them on robot policies, on questions
# about recorded video, and on image forgery ("manipulation"), so the label sets
# the subject and leaves skill, interaction and input to other evidence.
SCENE_LABELS = frozenset(
    {
        "autonomous driving",
        "worldmodel",
        "robotics",
        "embodied ai",
        "具身智能",
        "robotics & embodied ai",
        "cs.ro",
        "embodied",
        "navigation",
        "manipulate",
        "embodied interaction",
        "具身交互",
        "embodied decision making",
        "robot manipulation",
        "embodied manipulation",
        "multimodal robot manipulation",
        "contact-rich control",
        "force-aware manipulation",
        "planning",
        "self-evolution",
        "mobile & personal computing",
        "imitation learning",
        "simulation",
        "task planning",
        "in-the-wild tasks",
        "cross-app planning",
        "mobile",
        "environment learning",
        "learning from feedback",
        "ai assistant",
    }
)
# These labels name a subject or a skill, and keep it. Predicting one function
# call is tool use without a loop. None of these labels shows whether an agent
# acts, so a record waits for a review of its interaction.
TOPIC_LABELS = SCENE_LABELS | frozenset(
    {
        "ai scientist",
        "productivity",
        "research planning",
        "tool_calling",
        "tool-use",
        "tool_use",
        "tool use",
        "functioncalling",
        "multimodal & tool-use reasoning",
        "tool-use safety",
    }
)
# EvalScope puts this label on image generation only. LLM Stats spells it
# `text-to-image` and also uses it for reading text in images.
TEXT_PROMPT_LABELS = frozenset({"texttoimage"})
EMBODIED_LABELS = frozenset(
    {
        "robotics",
        "robotics & embodied ai",
        "robot manipulation",
        "autonomous driving",
        "cs.ro",
        "embodied",
        "embodied ai",
        "embodied interaction",
        "embodied decision making",
        "embodied manipulation",
        "multimodal robot manipulation",
        "contact-rich control",
        "force-aware manipulation",
        "imitation learning",
        "navigation",
        "manipulate",
        "具身智能",
        "具身交互",
        "cad",
    }
)
CYBER_LABELS = frozenset(
    {"cybersecurity", "security", "cs.cr", "agentic physical security", "memory safety"}
)
ACADEMIC_LABELS = frozenset({"examination", "学科", "教育"})
VISUAL_GENERATION_TOPIC = "visual_generation_editing"
# These labels name only what the model reads, so they never outvote a label
# that names visual generation (`Visual Generation` beside `Multimodal` on VBench).
# When they are the only skill evidence, a description that names a generation
# task sets the skill to generation; otherwise they vote for perception.
INPUT_ONLY_LABELS = frozenset(
    {
        "multimodal",
        "多模态",
        "omni-modal",
        "cs.mm",
        "vision",
        "image",
        "video",
        "vision & 3d",
        "cs.cv",
    }
)

SKILL_OF_CLASS = {
    "multimodal_perception": "perception",
    "language_communication": "language",
    "knowledge_factuality": "knowledge",
    "agentic_tool_use": "tool_use",
    "general_composite": "composite",
}
SKILL_OF_TOPIC = {
    "visual_generation_editing": "generation",
    "creative_writing": "generation",
    "logical_puzzle_reasoning": "reasoning",
    "abstract_reasoning": "reasoning",
    "competition_math": "reasoning",
    "math_word_problems": "reasoning",
    "formal_theorem_proving": "reasoning",
    "math_general": "reasoning",
    "scientific_reasoning": "reasoning",
    "competitive_programming": "reasoning",
    "robustness_consistency": "language",
    "general_capability": "composite",
}
MODALITY_OF_FACET = {
    "text": "text",
    "image": "image",
    "document": "image",
    "gui": "image",
    "video": "video",
    "audio": "audio",
    "3d": "spatial_embodied",
    "embodied": "spatial_embodied",
    "multimodal": "multimodal",
}
MODALITY_OF_TOPIC = {
    "image_understanding_vqa": "image",
    "ocr_document": "image",
    "chart_diagram": "image",
    "visual_generation_editing": "image",
    "computer_gui_use": "image",
    "video_understanding": "video",
    "audio_speech": "audio",
    "spatial_3d": "spatial_embodied",
    "embodied_agent": "spatial_embodied",
    "cross_modal_reasoning": "multimodal",
    "multimodal_general": "multimodal",
}


def _read(path: Path) -> dict[str, Any]:
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CatalogError(f"{path}: cannot read: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise CatalogError(f"{path}: expected schema_version 1")
    return payload


def load_axis_lexicon(path: Path = DEFAULT_LEXICON_PATH) -> dict[str, Any]:
    """The label lexicon, with every entry checked."""
    payload = _read(path)
    tokens = {}
    for label, entry in payload["tokens"].items():
        if not isinstance(entry, list) or len(entry) != 4 or entry[0] not in (*CLASSES, None):
            raise CatalogError(f"{path}: {label!r} needs [class, topic, facets, broad]")
        name, topic, facets, broad = entry
        tokens[label] = {"class": name, "topic": topic, "facets": facets, "broad": broad}
    both = set(tokens) & set(payload["ignored"])
    if both:
        raise CatalogError(f"{path}: both mapped and ignored: {sorted(both)}")
    return {"tokens": tokens, "ignored": payload["ignored"]}


def load_axis_reviews(
    records: list[dict[str, Any]], path: Path = DEFAULT_REVIEWS_PATH
) -> dict[str, Any]:
    """The reviewed entries, checked against the current records."""
    payload = _read(path)
    keys = {row["key"] for row in records}
    reviews = {
        name: payload.get(name) or {} for name in ("axes", "same_name", "agentic", "not_agentic")
    }
    for axis in GROUPED_REVIEWS:
        reviews[axis] = {}
        for value, listed in (payload.get(axis) or {}).items():
            if value not in AXES[axis]:
                raise CatalogError(f"{path}: {axis} must be one of {AXES[axis]}, not {value!r}")
            repeated = sorted(set(listed) & set(reviews[axis]))
            if repeated:
                raise CatalogError(f"{path}: two {axis} values for {repeated[:5]}")
            reviews[axis].update(dict.fromkeys(listed, value))
    for section, entries in reviews.items():
        missing = sorted(set(entries) - keys)
        if missing:
            raise CatalogError(f"{path}: {section}: unknown benchmark keys {missing[:5]}")
    for key, entry in reviews["axes"].items():
        values = {axis: value for axis, value in entry.items() if axis != "basis"}
        if not values or not entry.get("basis"):
            raise CatalogError(f"{path}: {key}: needs at least one axis and a basis")
        for axis, value in values.items():
            if value not in AXES.get(axis, ()):
                raise CatalogError(f"{path}: {key}: {axis}: {value!r} is not an axis value")
    for key, matches in reviews["same_name"].items():
        if not matches or not set(matches) <= keys - set(reviews["same_name"]):
            raise CatalogError(f"{path}: {key}: same_name must list current records")
    for first, second in (
        ("axes", "same_name"),
        ("axes", "subject"),
        ("same_name", "subject"),
        ("same_name", "skill"),
        ("same_name", "modality"),
        ("same_name", "interaction"),
        ("agentic", "interaction"),
        ("not_agentic", "interaction"),
        ("agentic", "not_agentic"),
    ):
        both = sorted(set(reviews[first]) & set(reviews[second]))
        if both:
            raise CatalogError(f"{path}: in both {first} and {second}: {both[:5]}")
    for axis in GROUPED_REVIEWS:
        both = sorted(key for key in reviews[axis] if axis in reviews["axes"].get(key, {}))
        if both:
            raise CatalogError(f"{path}: {axis} set in both axes and {axis}: {both[:5]}")
    unexplained = [key for key, reason in reviews["not_agentic"].items() if not reason]
    if unexplained:
        raise CatalogError(f"{path}: not_agentic entries need a reason: {unexplained[:5]}")
    profile_path = path.with_name("evaluation_profiles.yml")
    if profile_path.exists():
        reviews["profiles"] = load_evaluation_profiles(profile_path, keys)
    return reviews


def load_evaluation_profiles(path: Path, keys: set[str]) -> dict[str, list[dict[str, Any]]]:
    """Validate settings separately: a paper may report several incompatible protocols."""
    document = _read(path)
    facets = document["facets"]
    profiles = document["profiles"]
    for key, settings in profiles.items():
        if key not in keys or not isinstance(settings, list) or not settings:
            raise CatalogError(f"{path}: unknown record or empty settings: {key}")
        for setting in settings:
            if not isinstance(setting, dict) or not setting.get("evidence") or len(setting) < 2:
                raise CatalogError(f"{path}: {key} needs evidence and a facet")
            for field, values in setting.items():
                if field == "evidence":
                    continue
                if (
                    not isinstance(values, list)
                    or not values
                    or any(v not in facets.get(field, ()) for v in values)
                ):
                    raise CatalogError(f"{path}: {key}: invalid {field}: {values!r}")
            if "agentic_driving" in setting.get("system", []) and not set(
                setting.get("loop", [])
            ).intersection({"closed_loop", "real_world"}):
                raise CatalogError(f"{path}: {key}: agentic driving requires feedback")
    return profiles


def _labels(record: dict[str, Any]) -> list[tuple[str, float]]:
    """The record's source labels, each with its weight."""
    source = record["source"]
    if source == "opencompass_hub":
        # The flat `categories` list mixes these columns with model types and
        # conference venues.
        fields = (record.get("source_metadata") or {}).get("opencompass_hub") or {}
        return [
            (label, weight)
            for field, weight in (
                ("dimensions", FIRST_LEVEL_WEIGHT),
                ("basic_tags", LABEL_WEIGHT),
                ("card_tags", CARD_TAG_WEIGHT),
            )
            for label in fields.get(field) or []
        ]
    first_level = source in {"model_reports", "artificial_analysis"}
    weight = FIRST_LEVEL_WEIGHT if first_level else LABEL_WEIGHT
    labels = [(label, weight) for label in record.get("categories") or []]
    if source == "harbor_hub":
        # Harbor Hub publishes no labels. Every entry is a set of tasks that an
        # agent carries out in a container.
        labels.append(("harbor task", weight))
    return labels


def _description(record: dict[str, Any]) -> str:
    text = str((record.get("description") or {}).get("en") or "")
    if record["source"] == "model_reports":
        # These sentences say where the entry came from. One names the "Agent
        # Studies" site, which would read as evidence of an agent.
        text = patterns.PROVENANCE_RE.sub("", text)
    return text.lower()


def _modalities(facets: set[str]) -> set[str]:
    return {
        MODALITY_OF_FACET[facet.partition(":")[2]]
        for facet in facets
        if facet.startswith("modality:")
    }


def _strongest(scores: dict[str, float], axis: str) -> str:
    order = AXES[axis]
    return max(scores, key=lambda value: (scores[value], -order.index(value)))


class _Evidence:
    """What one record's labels and description say about it."""

    def __init__(
        self,
        record: dict[str, Any],
        lexicon: dict[str, Any],
        agentic: bool = False,
        not_agentic: bool = False,
    ) -> None:
        self.text = _description(record)
        self.names_media_output = bool(patterns.MEDIA_OUTPUT_RE.search(self.text))
        self.agentic_review = agentic
        self.not_agentic_review = not_agentic
        self.unmapped: list[str] = []
        self.votes: list[tuple[str, str, float, bool, str]] = []
        self.facets: set[str] = set()
        self.scene_facets: set[str] = set()
        self.coding_from_text = False
        topics: dict[str, dict[str, float]] = defaultdict(dict)
        for label, weight in _labels(record):
            low = label.strip().lower()
            # A source can use a word in its own sense: `source/label` wins.
            entry = lexicon["tokens"].get(f"{record['source']}/{low}") or lexicon["tokens"].get(low)
            if entry is None:
                if low not in lexicon["ignored"]:
                    self.unmapped.append(label)
                continue
            (self.scene_facets if low in SCENE_LABELS else self.facets).update(entry["facets"])
            name, topic = entry["class"], entry["topic"]
            if name is None:
                continue
            if entry["broad"]:
                weight *= BROAD_MULTIPLIER
            topics[name][topic] = max(topics[name].get(topic, 0.0), weight)
            self.votes.append((name, topic, weight, entry["broad"], low))
        declared = record.get("modality")
        # OpenCompass modality is derived from the labels read above.
        if declared and record["source"] != "opencompass_hub":
            if declared not in MODALITY_OF_FACET:
                self.unmapped.append(f"modality={declared}")
            elif declared != "text":
                self.facets.add(f"modality:{declared}")
            elif not any(facet.startswith("modality:") for facet in self.facets):
                self.facets.add("modality:text")
        self.labelled = bool(topics)
        self.names_a_topic = any(vote[4] in TOPIC_LABELS for vote in self.votes)
        self.main = self.topic = ""
        if topics:
            self._choose(topics)

    def _choose(self, topics: dict[str, dict[str, float]]) -> None:
        """Pick the leading class and its topic."""
        # Labels for different topics of one class show breadth, so the second
        # counts half, the third a third.
        scores = {
            name: sum(
                weight / rank
                for rank, weight in enumerate(sorted(found.values(), reverse=True), start=1)
            )
            for name, found in topics.items()
        }
        best = max(scores.values())
        main = min((name for name in scores if best - scores[name] < 1e-9), key=CLASSES.index)
        if main in LAYER_CLASSES:
            subjects = [
                name
                for name in scores
                if name in SUBJECT_CLASSES and scores[name] >= best * SUBJECT_SHARE
            ]
            if subjects:
                main = max(subjects, key=lambda name: (scores[name], -CLASSES.index(name)))
        only_reasoning = main == "math_logic" and set(topics[main]) <= REASONING_TOPICS
        if (main not in SUBJECT_CLASSES or only_reasoning) and self._states_coding_task():
            main = "coding_se"
            self.coding_from_text = True
        votes = dict(topics.get(main, {}))
        for phrase, name, topic, exclusion in patterns.TOPIC_PATTERNS:
            if name != main or not re.search(phrase, self.text):
                continue
            if exclusion and re.search(exclusion, self.text):
                continue
            votes[topic] = max(votes.get(topic, 0.0), DESCRIPTION_WEIGHT)
        if not votes:
            votes["code_general"] = DESCRIPTION_WEIGHT
        specific = {topic: w for topic, w in votes.items() if topic not in GENERAL_TOPICS}
        pool = specific or votes
        self.main = main
        self.topic = max(sorted(pool), key=lambda topic: pool[topic])

    def _states_coding_task(self) -> bool:
        if any(re.search(phrase, self.text) for phrase in patterns.CODING_TASK_EXCLUSIONS):
            return False
        return any(re.search(phrase, self.text) for phrase in patterns.CODING_TASK_PATTERNS)

    # Each method below returns a value and whether the description supplied it.

    def modality(self, agentic: bool) -> tuple[str, bool]:
        if any(vote[4] in TEXT_PROMPT_LABELS for vote in self.votes):
            return "text", False
        # An agent in a robotics scene reads that scene; a question set may not.
        values = _modalities(self.facets | (self.scene_facets if agentic else set()))
        matched = {name for name, phrase in patterns.MODALITY_PATTERNS if phrase.search(self.text)}
        if self.names_media_output:
            matched = set()
        # Sources file video under a general vision or multimodal label.
        scene = {"spatial_embodied"} if self.scene_facets else set()
        if (
            values
            and values <= {"image", "multimodal", "video"}
            and matched - {"multimodal"} - scene == {"video"}
        ):
            return ("multimodal" if patterns.BESIDE_VIDEO_RE.search(self.text) else "video"), True
        values = values or _modalities(self.scene_facets)
        specific = values - {"text", "multimodal"}
        if len(specific) > 1:
            return "multimodal", False
        if specific:
            return specific.pop(), False
        if values:
            return ("multimodal" if "multimodal" in values else "text"), False
        if not self.labelled:
            return UNKNOWN, False
        if self.topic in MODALITY_OF_TOPIC:
            return MODALITY_OF_TOPIC[self.topic], False
        if self.names_media_output:
            return UNKNOWN, False
        specific = matched - {"multimodal"}
        if len(specific) == 1:
            return specific.pop(), True
        return ("multimodal", True) if matched else ("text", False)

    def interaction(self) -> tuple[str, bool]:
        if "interaction:agentic" in self.facets and not self.not_agentic_review:
            return "agentic", False
        if self.agentic_review:
            return "agentic", True
        if not self.labelled:
            return UNKNOWN, False
        if patterns.AGENTIC_RE.search(self.text) and not patterns.NO_TOOLS_RE.search(self.text):
            return "agentic", True
        if self.topic == "dialogue_roleplay" or "interaction:multi_turn" in self.facets:
            return "multi_turn", False
        if patterns.MULTITURN_RE.search(self.text):
            return "multi_turn", True
        if self.names_a_topic and not self.not_agentic_review:
            return UNKNOWN, False
        return "single_turn", False

    def _only_names_a_scene(self) -> bool:
        labels = {vote[4] for vote in self.votes if vote[0] == "agentic_tool_use"}
        return labels <= SCENE_LABELS

    def subject(self) -> tuple[str, bool]:
        leading = _subject(self.main, self.topic)
        if leading:
            return leading, False
        if "modality:embodied" in self.facets | self.scene_facets:
            return "robotics_embodied", False
        if "op:examination" in self.facets:
            return "humanities_academic", False
        scores: dict[str, float] = {}
        for name, topic, weight, broad, label in self.votes:
            value = _subject(name, topic, label)
            if value and not broad:
                scores[value] = max(scores.get(value, 0.0), weight)
        if scores:
            return _strongest(scores, "subject"), False
        for value, phrase in patterns.SUBJECT_PATTERNS:
            if phrase.search(self.text):
                return value, True
        return "general", False

    def skill(self, agentic: bool) -> tuple[str, bool]:
        specific: dict[str, float] = {}
        broad_scores: dict[str, float] = {}
        input_weight = 0.0
        for name, topic, weight, broad, label in self.votes:
            value = _skill_of_label(name, topic, label)
            if agentic and label in SCENE_LABELS and name == "agentic_tool_use":
                value = "tool_use"
            if topic == "code_generation":
                # Writing code is generation; an agent that writes code in an
                # environment exercises tool use, as everywhere else here.
                value = "tool_use" if agentic else "generation"
            if value is None or (self.coding_from_text and label == "language & knowledge"):
                continue
            if label in INPUT_ONLY_LABELS and not broad:
                input_weight = max(input_weight, weight)
                continue
            pool = broad_scores if broad else specific
            pool[value] = max(pool.get(value, 0.0), weight)
        broad_scores.pop("composite", None)
        visual_generation = any(vote[1] == VISUAL_GENERATION_TOPIC for vote in self.votes)
        if input_weight and not visual_generation:
            if not specific and self._states_generation_task():
                return "generation", True
            specific["perception"] = max(specific.get("perception", 0.0), input_weight)
        if specific:
            return _strongest(specific, "skill"), False
        if self.coding_from_text:
            return ("tool_use" if agentic else "generation"), True
        if self.main not in SUBJECT_CLASSES and broad_scores:
            return _strongest(broad_scores, "skill"), False
        return self._skill_of_main(agentic), False

    def _states_generation_task(self) -> bool:
        return bool(
            patterns.GENERATION_TASK_RE.search(self.text)
            and not patterns.GENERATION_JUDGE_RE.search(self.text)
        )

    def _skill_of_main(self, agentic: bool) -> str:
        """The skill implied when the labels name only a subject."""
        main, topic = self.main, self.topic
        if topic in SKILL_OF_TOPIC:
            return SKILL_OF_TOPIC[topic]
        if main == "agentic_tool_use" and self._only_names_a_scene():
            return "tool_use" if agentic else UNKNOWN
        if main in SKILL_OF_CLASS:
            return SKILL_OF_CLASS[main]
        if main == "math_logic":
            return "reasoning"
        if agentic:
            return "tool_use"
        if main == "coding_se":
            return "generation"
        if main == "science_research":
            return "reasoning" if topic == "research_engineering_ml" else "knowledge"
        if main == "applied_verticals":
            return "generation" if topic == "business_productivity" else "knowledge"
        return "reasoning" if topic == "cybersecurity_offensive" else "language"

    def goal(self) -> tuple[str, bool]:
        specific = [vote for vote in self.votes if not vote[3]]
        if (
            self.main == "safety_security"
            or "op:safety_probe" in self.facets
            or any(vote[0] == "safety_security" for vote in specific)
        ):
            return "safety", False
        if (
            self.topic in RELIABILITY_TOPICS
            or "op:robustness" in self.facets
            or any(vote[1] in RELIABILITY_TOPICS for vote in specific)
        ):
            return "reliability", False
        if patterns.SAFETY_RE.search(self.text):
            return "safety", True
        if patterns.RELIABILITY_RE.search(self.text):
            return "reliability", True
        return "capability", False


def _subject(name: str, topic: str, label: str = "") -> str | None:
    if label in EMBODIED_LABELS or topic == "embodied_agent":
        return "robotics_embodied"
    if label in CYBER_LABELS or topic in {"cybersecurity_offensive", "code_security"}:
        return "cybersecurity"
    if label in ACADEMIC_LABELS or topic in {"exam_academic", "education"}:
        return "humanities_academic"
    if name == "math_logic":
        return None if topic in REASONING_TOPICS else "math"
    return {
        "coding_se": "coding",
        "science_research": "science",
        "applied_verticals": "professional",
    }.get(name)


def _skill_of_label(name: str, topic: str, label: str) -> str | None:
    if label in SCENE_LABELS:
        return None
    if topic == RETRIEVAL_TOPIC:
        # `deep research` names an agent; `information retrieval` does not.
        return "tool_use" if label == "deep research" else "retrieval"
    return SKILL_OF_TOPIC.get(topic) or SKILL_OF_CLASS.get(name)


def _classify(evidence: _Evidence) -> dict[str, Any]:
    interaction, by_interaction = evidence.interaction()
    modality, by_modality = evidence.modality(interaction == "agentic")
    if not evidence.labelled:
        axes = dict.fromkeys(AXES, UNKNOWN) | {"modality": modality, "interaction": interaction}
        return {"axes": axes, "axes_basis": UNKNOWN}
    subject, by_subject = evidence.subject()
    skill, by_skill = evidence.skill(interaction == "agentic")
    goal, by_goal = evidence.goal()
    described = by_modality or by_interaction or by_subject or by_skill or by_goal
    return {
        "axes": {
            "subject": subject,
            "skill": skill,
            "modality": modality,
            "interaction": interaction,
            "goal": goal,
        },
        "axes_basis": "labels_and_description" if described else "labels",
    }


def _from_same_name(matches: list[dict[str, str]], own_modality: str) -> dict[str, str]:
    """Axes taken from the reviewed records of the same benchmark."""
    axes = {}
    for axis in ("subject", "skill", "goal"):
        counts = Counter(match[axis] for match in matches if match[axis] != UNKNOWN)
        axes[axis] = _strongest(counts, axis) if counts else UNKNOWN
    inputs = {match["modality"] for match in matches} - {UNKNOWN}
    specific = inputs - {"text", "multimodal"}
    if len(specific) > 1:
        axes["modality"] = "multimodal"
    elif specific:
        axes["modality"] = specific.pop()
    else:
        axes["modality"] = next((v for v in ("multimodal", "text") if v in inputs), own_modality)
    # A benchmark is agentic when any record of it is.
    found = {match["interaction"] for match in matches}
    axes["interaction"] = next(value for value in AXES["interaction"] if value in found)
    return axes


def assign_benchmark_axes(
    records: list[dict[str, Any]],
    lexicon: dict[str, Any],
    reviews: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Axes for every record by key, and what still waits for a review.

    A weekly source refresh adds records nobody has reviewed. They keep the
    value their labels give, and the report counts them.
    """
    assigned: dict[str, dict[str, Any]] = {}
    unmapped: Counter[str] = Counter()
    agent_candidates = []
    input_candidates = []
    for record in records:
        key = record["key"]
        evidence = _Evidence(
            record,
            lexicon,
            agentic=key in reviews["agentic"],
            not_agentic=key in reviews["not_agentic"],
        )
        assigned[key] = _classify(evidence)
        if evidence.agentic_review and "interaction:agentic" not in evidence.facets:
            assigned[key]["axes_basis"] = "reviewed"
        if (
            evidence.not_agentic_review
            and (evidence.names_a_topic or "interaction:agentic" in evidence.facets)
            and assigned[key]["axes"]["interaction"] == "single_turn"
        ):
            # Without the review this record would be `unknown` or agentic.
            assigned[key]["axes_basis"] = "reviewed"
        unmapped.update(f"{record['source']}: {label}" for label in evidence.unmapped)
        interaction = assigned[key]["axes"]["interaction"]
        names_agents = patterns.AGENT_WORD_RE.search(evidence.text)
        if (
            (
                (interaction == "single_turn" and names_agents)
                or (interaction == UNKNOWN and evidence.names_a_topic)
            )
            and key not in reviews["not_agentic"]
            and key not in reviews["interaction"]
            and key not in reviews["same_name"]
            and "interaction" not in reviews["axes"].get(key, {})
        ):
            agent_candidates.append(key)
        if (
            evidence.names_media_output
            and key not in reviews["modality"]
            and key not in reviews["same_name"]
            and "modality" not in reviews["axes"].get(key, {})
        ):
            input_candidates.append(key)
    for axis in GROUPED_REVIEWS:
        for key, value in reviews[axis].items():
            axes = {**assigned[key]["axes"], axis: value}
            assigned[key] = {"axes": axes, "axes_basis": "reviewed"}
    for key, entry in reviews["axes"].items():
        axes = {axis: entry.get(axis, value) for axis, value in assigned[key]["axes"].items()}
        known = any(value != UNKNOWN for value in axes.values())
        assigned[key] = {"axes": axes, "axes_basis": "reviewed" if known else UNKNOWN}
    for key, matches in reviews["same_name"].items():
        axes = _from_same_name(
            [assigned[match]["axes"] for match in matches], assigned[key]["axes"]["modality"]
        )
        assigned[key] = {"axes": axes, "axes_basis": "same_name"}
    report = {
        "basis": dict(Counter(item["axes_basis"] for item in assigned.values()).most_common()),
        "unmapped_labels": dict(unmapped.most_common()),
        "agent_candidates": agent_candidates,
        "input_candidates": input_candidates,
        "unlabelled": [
            key
            for key, item in assigned.items()
            if item["axes_basis"] == UNKNOWN and key not in reviews["axes"]
        ],
    }
    # Settings belong to a specific source. Never copy them through same_name.
    for key, settings in reviews.get("profiles", {}).items():
        assigned[key]["evaluation_profiles"] = settings
    return assigned, report


def attach_benchmark_axes(
    records: list[dict[str, Any]], assigned: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Every record with its `axes` and `axes_basis`."""
    return [{**record, **assigned[record["key"]]} for record in records]
