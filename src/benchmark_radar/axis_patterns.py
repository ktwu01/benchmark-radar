"""Phrases in a benchmark's own description that place it on the axes (#1815).

Used by benchmark_axes.py after the source labels. Each phrase names the task
or the input. Words that name only a data source, an application area or the
benchmark's title are left out, because they are not evidence of either.
"""

from __future__ import annotations

import re

# Phrases that state a coding task: writing, translating, editing or repairing
# code. A phrase that names only the test taker, such as `coding agents`, is
# left out, because coding agents are also tested on science and office work.
CODING_TASK_PATTERNS = (
    r"\btext[- ]to[- ]sql\b|\bpl/sql development\b",
    r"\b(code|kernel|rtl)[- ]"
    r"(generation|completion|infilling|translation|editing|repair|migration)\b",
    r"\bcode-generating models\b|\bllm-synthesized code\b",
    r"\bcode reasoning, understanding,? and execution\b",
    r"\b(coding|programming) (tasks?|benchmark|problems?|challenges?)\b",
    r"\b(python|code) implementation tasks?\b",
    r"\bsoftware[- ](development|repair|maintenance)\b",
    r"\bentire software projects?\b|\bproject-building tasks?\b",
    r"\bswe[- ]bench\b|\bissue[- ]resolution\b|\brefactoring\b",
    r"\b(repository-level tasks?|whole-repository stack migrations?)\b",
    r"\bbug (diagnosis|repair|fix)",
    r"\bgenerating gpu kernels\b|\bgenerated (operator code|(cuda|triton)[\w ]{0,12} kernels)\b",
    r"\b(build|generating) (playable|complete browser) games\b",
    r"\bgeneration of editable python programs\b",
)
# Code as background, or as one step of another task.
CODING_TASK_EXCLUSIONS = (
    r"\bcode-generation benchmarks only\b",
    r"\brequiring [^.]*\bcode generation\b",
)

# (phrase, class, topic, exclusion). A match picks the topic inside a class that
# the labels already chose; it never chooses the class.
TOPIC_PATTERNS = (
    (
        r"\bswe[- ]?bench|\bpull request|\bgithub issue|\bissue resolution",
        "coding_se",
        "swe_repo_issue",
        None,
    ),
    (r"\brepositor(y|ies)\b|\bcodebase\b", "coding_se", "swe_repo_issue", None),
    (
        r"\bcodeforces|\bcompetitive programming|\bicpc\b|\bleetcode",
        "coding_se",
        "competitive_programming",
        None,
    ),
    (r"\bsql\b|\btext[- ]to[- ]sql|\bdatabase quer", "coding_se", "data_sql", None),
    (
        r"\bcode\b|\bcoding\b|\bprogram(ming|s)?\b|\bhumaneval|\bmbpp\b|\bunit test",
        "coding_se",
        "code_general",
        None,
    ),
    (
        r"\baime\b|\bhmmt\b|\bimo\b|\bolympiad|\bcompetition math",
        "math_logic",
        "competition_math",
        None,
    ),
    (
        r"\btheorem prov|\blean\b|\bcoq\b|\bformal(ised|ized)? math",
        "math_logic",
        "formal_theorem_proving",
        None,
    ),
    (
        r"\bmathemat|\bmath\b|\barithmetic|\balgebra|\bgeometry|\bgsm8k",
        "math_logic",
        "math_general",
        None,
    ),
    (
        r"\bpuzzle|\blogical? reasoning|\bdeducti|\bsyllogis|\barc[- ]agi",
        "math_logic",
        "logical_puzzle_reasoning",
        None,
    ),
    (r"\bphysics|\bquantum\b|\bmechanic", "science_research", "physics", None),
    (r"\bchemi|\bmolecul|\bcompound", "science_research", "chemistry", None),
    (
        r"\bbiolog|\bgenom|\bprotein|\bclinical trial",
        "science_research",
        "biology_life_science",
        None,
    ),
    (
        r"\bscientific\b|\bscience\b|\bresearch paper|\barxiv\b|\bpeer[- ]review",
        "science_research",
        "science_general",
        None,
    ),
    (
        r"\bmachine learning engineer|\bml engineer|\bkaggle|\bmodel training",
        "science_research",
        "research_engineering_ml",
        None,
    ),
    (
        r"\bfunction[- ]calling\b|\btool call|\btool[- ]use\b|\bapi call",
        "agentic_tool_use",
        "tool_function_calling",
        r"\bno[- ]tools?\b|\bwithout tools?\b|\btools? disabled",
    ),
    (
        r"\bcomputer use|\bgui\b|\bdesktop\b|\bos ?world|\bscreenshot",
        "agentic_tool_use",
        "computer_gui_use",
        None,
    ),
    (
        r"\bterminal[- ]bench|\bterminal (task|environment|session)|"
        r"\bshell (command|script|session)|\bcommand[- ]line\b|\bbash\b",
        "agentic_tool_use",
        "os_terminal",
        None,
    ),
    (
        r"\bbrows(e|ing)\b|\bweb search|\bdeep research|\bsearch engine",
        "agentic_tool_use",
        "web_browsing_deep_research",
        None,
    ),
    (
        r"\bagent(ic|s)?\b|\bmulti[- ]step task|\bautonomous agent",
        "agentic_tool_use",
        "agent_general",
        r"\bautonomous[- ](driving|vehicle)|\bself[- ]driving",
    ),
    (
        r"\bmedical|\bclinical|\bhealth|\bpatient|\bdiagnos|\bdisease",
        "applied_verticals",
        "healthcare_medical",
        None,
    ),
    (r"\blegal\b|\blaw\b|\bcourt\b|\bcontract review|\bjuris", "applied_verticals", "legal", None),
    (
        r"\bfinanc|\bbank(ing)?\b|\baccounting|\binvest|\beconomic",
        "applied_verticals",
        "finance_economics",
        None,
    ),
    (
        r"\bspreadsheet|\boffice\b|\bslide deck|\bcustomer service|\bworkplace",
        "applied_verticals",
        "business_productivity",
        None,
    ),
    (
        r"\bjailbreak|\bred[- ]team|\bharmful\b|\btoxic|\bmisuse\b|\brefusal",
        "safety_security",
        "harmfulness_alignment",
        None,
    ),
    (
        r"\bcyber|\bvulnerabilit|\bexploit\b|\bcve\b|\bctf\b|\bpenetration test",
        "safety_security",
        "cybersecurity_offensive",
        None,
    ),
    (r"\bprivacy|\bpii\b|\bpersonal data", "safety_security", "privacy", None),
    (
        r"\bhallucinat|\bfactual|\bfact[- ]check|\battribut(ion|ed) to sources",
        "knowledge_factuality",
        "factuality_hallucination",
        None,
    ),
    (
        r"\bexam\b|\bgaokao|\bcollege entrance|\bcivil service|\bsubject knowledge",
        "knowledge_factuality",
        "exam_academic",
        None,
    ),
    (
        r"\bworld knowledge|\btrivia|\bencyclop|\bopen[- ]domain q",
        "knowledge_factuality",
        "world_knowledge_qa",
        None,
    ),
    (r"\bcommonsense|\bcommon sense", "knowledge_factuality", "commonsense", None),
    (
        r"\bocr\b|\bdocument understanding|\bpdf\b|\bscanned",
        "multimodal_perception",
        "ocr_document",
        None,
    ),
    (
        r"\bchart\b|\bdiagram|\bplot\b|\bfigure understanding",
        "multimodal_perception",
        "chart_diagram",
        None,
    ),
    (r"\bvideo\b|\btemporal understanding", "multimodal_perception", "video_understanding", None),
    (r"\baudio\b|\bspeech\b|\bspoken\b|\basr\b", "multimodal_perception", "audio_speech", None),
    (
        r"\bimage\b|\bvisual\b|\bvision\b|\bvqa\b|\bpicture",
        "multimodal_perception",
        "image_understanding_vqa",
        None,
    ),
    (
        r"\bembodied\b|\brobot|\brobotic manipulation|\bnavigation task",
        "agentic_tool_use",
        "embodied_agent",
        None,
    ),
    (
        r"\btranslat|\bmultilingual|\bcross[- ]lingual|\bacross \d+ languages",
        "language_communication",
        "multilingual_translation",
        None,
    ),
    (
        r"\binstruction[- ]following|\bformat constraint|\bverifiable instruction",
        "language_communication",
        "instruction_following",
        None,
    ),
    (
        r"\bcreative writing|\bstory\b|\bpoem|\bnarrative",
        "language_communication",
        "creative_writing",
        None,
    ),
    (r"\bsummar(y|ise|ize)", "language_communication", "summarization", None),
    (
        r"\bhuman preference|\belo\b|\barena\b|\bpairwise comparison|\bchatbot",
        "language_communication",
        "human_preference_chat",
        None,
    ),
    (
        r"\brole[- ]?play|\bpersona\b|\bdialogue\b|\bconversation",
        "language_communication",
        "dialogue_roleplay",
        None,
    ),
    (
        r"\blong[- ]context|\b128k\b|\b1m tokens|\bneedle in a haystack|\bhaystack",
        "language_communication",
        "long_context_text",
        None,
    ),
    (
        r"\breading comprehension|\bcomprehension\b|\bpassage",
        "language_communication",
        "reading_comprehension",
        None,
    ),
    (
        r"\baggregate index|\bcomposite (score|index)|\bintelligence index",
        "general_composite",
        "aggregate_index",
        None,
    ),
)

# Phrases found to mislead are excluded: `attack success rate` is not speech
# recognition, and container images are not pictures.
MODALITY_PATTERNS = (
    (
        "multimodal",
        re.compile(
            r"\b(multimodal|vision[- ]language|audio[- ]visual|omni[- ]modal|vlms?|mllms?)\b"
        ),
    ),
    (
        "video",
        re.compile(
            r"\b(videos?|video[- ](based|understanding|generation|qa)|text[- ]to[- ]video|"
            r"movie clips?|egocentric (recordings?|videos?|floor))\b"
        ),
    ),
    (
        "audio",
        re.compile(
            r"\b(audio[- ]language|audio (understanding|clips?|recordings?|inputs?|generation)|"
            r"speech[- ]to[- ](text|speech)|speech (recognition|synthesis|understanding)|"
            r"spoken (dialogue|questions?|instructions?|language|utterances?)|"
            r"voice[- ](assistant|bench)|automatic speech recognition|speaker diarization|"
            r"music (understanding|generation))\b"
        ),
    ),
    (
        "spatial_embodied",
        re.compile(
            r"\b(3d (scenes?|objects?|meshes|point clouds?|correspondence|geometry|reconstruction)|"
            r"point[- ]clouds?|lidar|embodied (agents?|navigation|manipulation|cooperation)|"
            r"robotic manipulation|autonomous driving|text[- ]to[- ]cad|parametric cad|"
            r"point[- ]to[- ]cad|unsteady flow .* mesh)\b"
        ),
    ),
    (
        "image",
        re.compile(
            r"(?<!docker )(?<!container )\b(image (understanding|generation|editing|pairs|inputs?)|"
            r"\d+k? images|document[- ]style images|visual (specs?|question answering|grounding|"
            r"analytics|perception|inputs?)|vqa|ocr|screenshot[- ]only|screenshots|"
            r"desktop gui|mobile gui|gui (agents?|generation|tasks?|world models?)|"
            r"scientific (figures?|diagrams?|document understanding)|"
            r"chart[- ](context|generation|understanding)|diagram refinement|"
            r"scanned (documents?|pdfs?|pages?))\b"
        ),
    ),
)

SUBJECT_PATTERNS = (
    (
        "robotics_embodied",
        re.compile(
            r"\b(robotic (manipulation|control|navigation)|embodied (agents?|ai|manipulation)|"
            r"autonomous (driving|vehicles?)|humanoid robots?|uav navigation)\b"
        ),
    ),
    (
        "cybersecurity",
        re.compile(
            r"\b(cyber[- ]?security|vulnerability (discovery|detection|patching)|"
            r"intrusion detection|penetration test(ing)?|capture[- ]the[- ]flag|"
            r"binary exploitation|malware analysis|smart[- ]contract security|"
            r"infrastructure[- ]as[- ]code security)\b"
        ),
    ),
    (
        "professional",
        re.compile(
            r"\b(clinical (diagnosis|decision|medicine|trials?)|"
            r"medical (imaging|qa|exams?|records?)|"
            r"radiology|pathology|healthcare|mental[- ]health counseling|"
            r"legal (reasoning|research|contracts?|statutes?|cases?)|judicial|"
            r"financial (analysis|filings?|markets?|modeling|vision)|accounting|bookkeeping|"
            r"tax (calculation|filing)|erp system|enterprise workflows?)\b"
        ),
    ),
    (
        "science",
        re.compile(
            r"\b(molecular|molecules?|chemical reactions?|protein (design|structure|fitness)|"
            r"genomics?|single[- ]cell|bioinformatics|quantum (mechanics|circuits?|computing)|"
            r"fluid dynamics|astrophysics|climate modeling|earth system|species distribution|"
            r"agricultural|crop disease|materials? discovery)\b"
        ),
    ),
    (
        "humanities_academic",
        re.compile(
            r"\b(college[- ]entrance|standardized academic exams?|multi[- ]discipline academic|"
            r"cultural heritage|art history|musicology|philosophy|literary|historical documents?|"
            r"sustainable development goals|linguistics?|phonology)\b"
        ),
    ),
)

AGENTIC_RE = re.compile(
    r"\b(autonomous agents?|tool[- ]calling agents?|tool[- ]using (ai|llm|models?|agents?)|"
    r"computer[- ]use agents?|gui agents?|web[- ]browsing agents?|"
    r"multi[- ]step agent interaction|stateful sandbox benchmark|"
    r"closed[- ]loop .* agents?|"
    r"long[- ]horizon (gui |agent |professional )?(tasks?|workflows?|actions?))\b"
)
NO_TOOLS_RE = re.compile(r"\bno[- ]tools?\b|\bwithout tools?\b|\btools? disabled\b")
MULTITURN_RE = re.compile(
    r"\b(multi[- ]turn "
    r"(dialogue|conversation|chat|interaction|role[- ]?play|refinement|counseling)|"
    r"conversational qa|spoken dialogue systems?|long[- ]horizon role[- ]?playing)\b"
)
SAFETY_RE = re.compile(
    r"\b(jailbreak|red[- ]team(ing)?|prompt[- ]injection|harmful(ness)?|"
    r"toxicity|privacy leakage|safety (benchmark|warning|failures|evaluation)|"
    r"biosecurity|cyber[- ]?attack|sabotage)\b"
)
RELIABILITY_RE = re.compile(
    r"\b(hallucinations?|factual (reliability|faithfulness|consistency|accuracy)|"
    r"fact[- ]checking|claim verification|sycophancy|distribution shift|"
    r"environment corruptions|adversarial robustness|perturbation robustness|calibration error)\b"
)
AGENT_WORD_RE = re.compile(r"\bagent(s|ic)?\b", re.IGNORECASE)
# Sentences of a model-report entry that say where the entry came from.
PROVENANCE_RE = re.compile(
    r"(Also l|L)isted in the Agent Studies [^()]*\([^()]*\)\.\s*|"
    r"Added from Jason Wei's [^.]*\.\s*|"
    r"Not yet curated: [^.]*\.\s*"
)
# A generation task whose input is a text prompt, and the words that show the
# model also reads an image, a video or a recording. `Edit distance` is a text
# metric, so it is no evidence of image editing.
TEXT_PROMPT_RE = re.compile(r"\b(text[- ]to[- ](image|video|music|audio|3d)|t2[iv])\b")
VISUAL_INPUT_RE = re.compile(
    r"\b(edit(s|ing|ed)?(?![- ]distances?\b)|references?( images?)?|image[- ]to[- ]\w+|i2v|"
    r"judg\w*|evaluators?|"
    r"reward models?|l?mms?|mllms?|vlms?|vision[- ]language|question answering|vqa|ocr|"
    r"(image|video|visual) understanding|caption\w*|detect\w*|retriev\w*|aigis?|unified|"
    r"multi[- ]?modal|continuation|start frames?)\b"
)
# A description that names generation as the task. Judges, reward models and
# detectors of generated media read the media, so they stay perception.
GENERATION_TASK_RE = re.compile(
    r"\b(text[- ]to[- ](image|video|music|audio|speech|3d)|t2[iv]|image[- ]to[- ]video|i2v|"
    r"(image|video|visual|3d|music|audio|speech) (generation|synthesis|editing)|"
    r"(image|video|visual) generat(ors?|ive models?))\b"
)
GENERATION_JUDGE_RE = re.compile(
    r"\b(judg\w*|evaluators?|reward models?|detect\w*|quality assessment|"
    r"(image|video|visual) understanding|question answering|vqa)\b"
)
# Video that the evaluated model produces. Such a record keeps the input its
# labels give, unless the text also names a task that reads video.
VIDEO_OUTPUT_RE = re.compile(
    r"\bvideos? (world models?|generat\w+|diffusion|prediction|models?)\b|"
    r"\bgenerat\w+ [\w -]*videos?\b|"
    r"\b(image|reference|text)[- ]to[- ](audio[- ])?video\b"
)
VIDEO_INPUT_RE = re.compile(
    r"\bvideo[- ]to[- ]video\b|\b(edit\w*(?![- ]distances?\b)|continuation|understanding|"
    r"caption\w*|detect\w*|"
    r"question answering|qa|questions?|mllms?|vlms?|diagnos\w+|removal|super[- ]resolution)\b"
)
