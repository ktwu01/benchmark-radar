"""Institutions read from OpenAlex or an arXiv paper's own HTML or PDF (#1120, #1123)."""

from __future__ import annotations

from benchmark_radar.http import RequestError
from benchmark_radar.paper_institutions import (
    BASIS_ARXIV_HTML,
    BASIS_ARXIV_PDF,
    BASIS_OPENALEX,
    arxiv_html_affiliations,
    arxiv_id,
    arxiv_pdf_affiliations,
    clean_affiliation,
    lookup,
    pdf_first_page_text,
)


def test_arxiv_id_from_every_shape_the_radar_sees():
    assert arxiv_id("https://arxiv.org/abs/2610.37166v1") == "2610.37166"
    assert arxiv_id("https://doi.org/10.48550/arxiv.2610.34535") == "2610.34535"
    assert arxiv_id("artifact:arxiv:2610.22131") == "2610.22131"
    assert arxiv_id("artifact:doi:10.48550/arxiv.2610.28522") == "2610.28522"
    assert arxiv_id("https://huggingface.co/datasets/a/b") is None


def test_cleaning_drops_conversion_debris():
    assert clean_affiliation("[") is None
    assert clean_affiliation("Duke University;") == "Duke University"
    assert clean_affiliation("Keep , Beijing , China") == "Keep, Beijing, China"
    assert clean_affiliation("someone@uni.edu") is None


# arXiv:2611.04228 (DualWorldBench): affiliations as numbered table rows, with
# the authors' own markers in the cells above them.
NUMBERED = """
<div class="ltx_authors">
<span class="ltx_creator ltx_role_author"><span class="ltx_personname">
<span class="ltx_tabular"><span class="ltx_thead"><span class="ltx_tr">
<span class="ltx_td">Yang Chen<sup class="ltx_sup">1,2</sup>
Bin Wen<sup class="ltx_sup">1</sup></span>
</span></span><span class="ltx_tbody">
<span class="ltx_tr"><span class="ltx_td"><sup class="ltx_sup">1</sup>
National Key Laboratory for Novel Software Technology,
Nanjing University</span></span>
<span class="ltx_tr"><span class="ltx_td"><sup class="ltx_sup">2</sup>
Shanghai Innovation Institute</span></span>
</span></span></span>
<span class="ltx_note ltx_role_thanks"><sup class="ltx_note_mark">1</sup> Equal contribution.</span>
</span>
</div>
"""


def test_numbered_affiliations_skip_author_names():
    assert arxiv_html_affiliations(NUMBERED) == [
        "National Key Laboratory for Novel Software Technology, Nanjing University",
        "Shanghai Innovation Institute",
    ]


def test_contact_affiliations_still_lead():
    page = (
        '<span class="ltx_contact ltx_role_affiliation">'
        '<span class="ltx_contact_name">Affiliation: </span>Carnegie Mellon University</span>'
    )
    assert arxiv_html_affiliations(page) == ["Carnegie Mellon University"]


def test_lookup_prefers_openalex_then_the_paper():
    def missing(url):
        raise RequestError(f"HTTP 404 from {url}")

    found = lookup(
        "2610.33966",
        fetch_json=lambda url: {
            "id": "https://openalex.org/W1",
            "authorships": [{"institutions": [{"display_name": "Duke University"}]}],
        },
        fetch_text=missing,
    )
    assert found == {
        "basis": "openalex_linked_institutions",
        "source_url": "https://openalex.org/W1",
        "institutions": ["Duke University"],
    }
    found = lookup("2611.04228", fetch_json=missing, fetch_text=lambda url: NUMBERED)
    assert found["basis"] == "arxiv_html_affiliations"
    assert found["source_url"] == "https://arxiv.org/html/2611.04228"
    assert lookup("2611.00000", fetch_json=missing, fetch_text=missing) is None


def test_non_affiliation_rows_from_real_papers_are_dropped():
    # Strings the arXiv HTML fallback produced on 2026-11-05 (#1098 review).
    assert (
        clean_affiliation("Cuicui Zhang, Dylan Joseph, Kewei Sha, Yunhe Feng and Heng Fan") is None
    )
    assert clean_affiliation("Project page: https://stuck-on-shuffle.github.io/") is None
    assert clean_affiliation("Code: StarTrail-org/DRPixel Data: HughieHu/DRPixel-Bench") is None
    assert clean_affiliation(r"N {}^{\hskip 0.81949pt} NYU Shanghai") is None
    assert clean_affiliation(r"Dvir Samuel ÿ \filleddiamond Or Patashnik") is None
    assert clean_affiliation("UTokyo † Equal contribution. * Corresponding authors") == "UTokyo"
    assert clean_affiliation("JetBrains Research") == "JetBrains Research"


def test_author_names_beside_institutions_are_dropped():
    # arXiv:2610.35864 puts authors in the affiliation slots.
    def contact(text):
        return (
            '<span class="ltx_contact ltx_role_affiliation">'
            f'<span class="ltx_contact_name">Affiliation: </span>{text}</span>'
        )

    page = contact("Kaiyu Jiang") + contact("Peking University") + contact("Haonan Fan")
    assert arxiv_html_affiliations(page) == ["Peking University"]
    # A lone name cannot be told apart from a small company, so it is kept.
    assert arxiv_html_affiliations(contact("Continker")) == ["Continker"]


def _minimal_pdf(lines: list[str]) -> bytes:
    """Build a valid one-page PDF carrying ``lines`` as Helvetica text."""
    escaped = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    ops = ["BT /F1 12 Tf 72 720 Td"]
    for index, line in enumerate(escaped):
        if index:
            ops.append("0 -14 Td")
        ops.append(f"({line}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{number} 0 obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")
    xref = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        buf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(buf)


# Real first-page PDF extracts from the cases named in #1123.
PDF_SLACKBENCH_2611_05512 = """\
SlackBench: Benchmarking Agents on
Collaborative Projects Grounded in
Real Code Repositories
Mingxuan Li 1,2,3∗, Huanzhi Mao 1∗, Ruitao Zheng 1, Jarod Stanbury James 1, Yunze Li 1,
Natanya Anderson 1, Joseph E. Gonzalez 1, Alex Dimakis 1,3
1University of California, Berkeley, 2University of Chicago, 3Bespoke Labs
∗ Equal contribution. Correspondence to: huanzhimao@berkeley.edu.
Abstract
"""

PDF_DUALWORLDBENCH_2611_04228 = """\
DualWorldBench: Can Agents Plan Deliveries across
Symbolic and Grounded Worlds?
Yang Chen1,2∗ Bin Wen1,2,4∗ Danyang Peng1,2
Hong-Jie You1,3 Zi-Qiao Shang1,2 Lan-Zhe Guo1,2†
1 National Key Laboratory for Novel Software Technology, Nanjing University
2 School of Intelligence Science and Technology, Nanjing University
3 School of Artificial Intelligence, Nanjing University
4 Shanghai Innovation Institute
Abstract
"""

PDF_LIVESEARCH_2610_37166 = """\
LiveSearch: Questions as Executable Verifier Code for a Live
Benchmark of Professional-Source Financial Search Agents
Sinuo Wang1,3, Wentao Zhao4, Jiacheng Lu1,5, Rui Sun1, Beidi Luan1,
Qiming Shi1,6, Jing Li1, Daxin Jiang1, Zuo Bai1,2,†
1StepFun 2FinStep 3Adelaide University
4Tsinghua University 5Shanghai Jiao Tong University 6Zhejiang University
†Corresponding author: baizuo@stepfun.com
Abstract
"""

PDF_TERMINAL_DEPTH_2611_01927 = """\
A Preprint
Is Your Long-Horizon Benchmark Really Deep?
Measuring and Synthesizing Depth in Terminal Tasks
Yu Jiang1,* Yue Huang1,* Hang Hua2,3 Yuyang Wu4 Zixuan Weng5 Olexandr Isayev4
Yue Zhao6 Zinan Lin7 Xiangliang Zhang1
1University of Notre Dame
 2IBM Research
3MIT-IBM Watson AI Lab CMU 4Carnegie Mellon University
5Georgia Institute of Technology
 6University of Southern California
7Microsoft Research
*Equal contribution
Abstract
"""


def test_pdf_affiliations_on_the_real_issue_1123_cases():
    assert arxiv_pdf_affiliations(PDF_SLACKBENCH_2611_05512) == [
        "University of California, Berkeley",
        "University of Chicago",
        "Bespoke Labs",
    ]
    assert arxiv_pdf_affiliations(PDF_DUALWORLDBENCH_2611_04228) == [
        "National Key Laboratory for Novel Software Technology, Nanjing University",
        "School of Intelligence Science and Technology, Nanjing University",
        "School of Artificial Intelligence, Nanjing University",
        "Shanghai Innovation Institute",
    ]
    assert arxiv_pdf_affiliations(PDF_LIVESEARCH_2610_37166) == [
        "StepFun",
        "FinStep",
        "Adelaide University",
        "Tsinghua University",
        "Shanghai Jiao Tong University",
        "Zhejiang University",
    ]
    assert arxiv_pdf_affiliations(PDF_TERMINAL_DEPTH_2611_01927) == [
        "University of Notre Dame",
        "IBM Research",
        "MIT-IBM Watson AI Lab CMU",
        "Carnegie Mellon University",
        "Georgia Institute of Technology",
        "University of Southern California",
        "Microsoft Research",
    ]


def test_pdf_affiliations_handle_symbols_unmarked_lines_and_email_orgs():
    # arXiv:2610.22602 (no Abstract heading on page 1; teaser follows Project page).
    symbol_page = """\
Preprint
STUCK ON SHUFFLE: ON ATTRIBUTE-OBJECT BINDING
Netanel Y. Tamir ♠ Michael Green ♠ Dvir Samuel ♦ Or Patashnik ♥
♠ OriginAI ♦ NVIDIA ♥ Tel Aviv University
Project page: https://stuck-on-shuffle.github.io/
Query
Candidate 1
"""
    assert arxiv_pdf_affiliations(symbol_page) == ["OriginAI", "NVIDIA", "Tel Aviv University"]

    # arXiv:2610.28402: acronym-prefixed "UC Berkeley" is kept alongside numbered orgs.
    streameval = """\
StreamEval: Evaluating Interactive Streaming Video Generation Models
StreamEval Team1,2,3,4,5,6,7
1Tsinghua University, 2NVIDIA, 3CMU, 4UC Berkeley, 5Princeton, 6NTU, 7Reactor
Leaderboard: https://streameval.ai
Abstract
"""
    assert arxiv_pdf_affiliations(streameval) == [
        "Tsinghua University",
        "NVIDIA",
        "CMU",
        "UC Berkeley",
        "Princeton",
        "NTU",
        "Reactor",
    ]

    # arXiv:2610.22708: braced group email must not leak usernames as affiliations.
    globebench = """\
GLOBEBENCH: EVALUATING TEXT-BASED WORLD MODELS
Nicholas Saban Charvi Bannur Mariya Vasileva Darshan Deshpande
Patronus AI
{nicksaban, charvi.bannur, mariya.vasileva, darshan}@patronus.ai
ABSTRACT
"""
    assert arxiv_pdf_affiliations(globebench) == ["Patronus AI"]

    # arXiv:2611.13843: version/arXiv metadata line before Abstract.
    polyroute = """\
PolyRoute: A Twelve-Language Benchmark
Mohammed Nayeem Khan
mnknayeem@gmail.com
Intel Corporation
v0.2 · 10 November 2026 · arXiv cs.AI (cross-list cs.CL, cs.LG) · artifacts: tasks/maya
Abstract
"""
    assert arxiv_pdf_affiliations(polyroute) == ["Intel Corporation"]

    # arXiv:2611.30017 & 2611.29798: organization printed beside email.
    mercor = """\
November 2026
OWE-Bench: A long-horizon benchmark
Jacob Cole • Martin Dimakis • Jason Wei
research@mercor.com • Mercor
a Code b Dataset c Leaderboard
Abstract
"""
    assert arxiv_pdf_affiliations(mercor) == ["Mercor"]

    agnify = """\
Revisiting RadioGalaxyNET: modern detectors
Argo Saakyan
Agnify.ai, argo.cve@gmail.com
Abstract
"""
    assert arxiv_pdf_affiliations(agnify) == ["Agnify.ai"]


def test_pdf_affiliations_reject_authors_emails_urls_footnotes_and_bare_numbers():
    # arXiv:2609.29028: authors directly before Abstract, no affiliation block.
    assert (
        arxiv_pdf_affiliations(
            "RGBD20K: A Large-Scale Benchmark\n"
            "Shaohua Dong, Zexuan Meng, Haiyan Sun, Bing Fan,\n"
            "Cuicui Zhang, Dylan Joseph, Kewei Sha, Yunhe Feng and Heng Fan\n"
            "Abstract— In this paper, we propose RGBD20K.\n"
        )
        == []
    )
    # arXiv:2609.39420: authors + date only.
    assert (
        arxiv_pdf_affiliations(
            "QuantCode Model: Specializing Language Models\n"
            "Alexey Chernysh∗ Orkhan Ekhtibarov Dmitry Zmitrovich\n"
            "September 2026\n"
            "Abstract\n"
        )
        == []
    )
    # arXiv:2612.29238: authors + footnotes + Appendix pointer.
    assert (
        arxiv_pdf_affiliations(
            "WorldAtlas: A Unified Large-Scale Benchmark\n"
            "OpenEnvision, Juanxi Tian†,∗, Jiadong Hou∗, Wanhua Li‡\n"
            "†Project Leader, ∗Core Contributor, ‡Project Supervisors\n"
            "See Appendix A for author contributions.\n"
            "Abstract\n"
        )
        == []
    )
    # arXiv:2611.38972: affiliations are logo images next to bare numbers.
    assert (
        arxiv_pdf_affiliations(
            "Beyond Task Success: A Tool-Use Agent Efficiency Benchmark\n"
            "Yu Liu1,* Yuedong Tan2,*,‡\n"
            "*Equal contribution. ‡Project leader. †Corresponding authors.\n"
            "1\n2\n3\nAbstract\n"
        )
        == []
    )
    # Author first names beside a group email must not leak as organizations.
    assert (
        arxiv_pdf_affiliations("Some Benchmark Title\nAlice, Bob, {alice, bob}@mit.edu\nAbstract\n")
        == []
    )


def test_lookup_falls_back_to_pdf_when_openalex_and_html_yield_nothing():
    def missing(url):
        raise RequestError(f"HTTP 404 from {url}")

    pdf_bytes = _minimal_pdf(
        [
            "SlackBench: Benchmarking Agents on Real Code Repositories",
            "Mingxuan Li 1, Huanzhi Mao 1",
            "1University of California, Berkeley, 2University of Chicago, 3Bespoke Labs",
            "Correspondence to: huanzhimao@berkeley.edu",
            "Abstract",
        ]
    )
    # HTML prints a bare "[" after losing affiliations in conversion -> PDF wins.
    lost_html = '<span class="ltx_contact ltx_role_affiliation">[</span>'
    found = lookup(
        "2611.05512",
        fetch_json=missing,
        fetch_text=lambda url: lost_html,
        fetch_bytes=lambda url: pdf_bytes,
    )
    assert found == {
        "basis": BASIS_ARXIV_PDF,
        "source_url": "https://arxiv.org/pdf/2611.05512",
        "institutions": [
            "University of California, Berkeley",
            "University of Chicago",
            "Bespoke Labs",
        ],
    }
    # Paper with no HTML at all (404) still falls back to PDF.
    found_no_html = lookup(
        "2611.05512",
        fetch_json=missing,
        fetch_text=missing,
        fetch_bytes=lambda url: pdf_bytes,
    )
    assert found_no_html == found
    # OpenAlex still wins whenever it has indexed the paper.
    found_oa = lookup(
        "2611.05512",
        fetch_json=lambda url: {
            "id": "https://openalex.org/W99",
            "authorships": [{"institutions": [{"display_name": "UC Berkeley"}]}],
        },
        fetch_text=missing,
        fetch_bytes=lambda url: pdf_bytes,
    )
    assert found_oa["basis"] == BASIS_OPENALEX
    # HTML still wins over PDF when HTML has affiliations.
    found_html = lookup(
        "2611.04228",
        fetch_json=missing,
        fetch_text=lambda url: NUMBERED,
        fetch_bytes=lambda url: pdf_bytes,
    )
    assert found_html["basis"] == BASIS_ARXIV_HTML
    # Corrupt or empty PDF bytes fail softly to empty text / None.
    assert pdf_first_page_text(b"not a pdf") == ""
    assert lookup("2611.00000", fetch_json=missing, fetch_text=missing, fetch_bytes=missing) is None
