"""The full corpus as a compressed GitHub Release asset (#1610)."""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "build_radar_archive", ROOT / "scripts" / "build_radar_archive.py"
)
archive_script = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(archive_script)

JOBS = yaml.safe_load((ROOT / ".github" / "workflows" / "pages.yml").read_text())["jobs"]


def _corpus(tmp_path, text='{"generated_at": "2026-12-20", "items": []}'):
    source = tmp_path / "radar.json"
    source.write_text(text, encoding="utf-8")
    return source


def test_the_archive_decompresses_to_the_corpus_and_matches_its_checksum(tmp_path):
    source = _corpus(tmp_path)

    archive = archive_script.build_archive(source, tmp_path / "out")

    assert archive.name == "radar.json.gz"
    assert gzip.decompress(archive.read_bytes()) == source.read_bytes()
    expected, name = (tmp_path / "out" / "radar.json.gz.sha256").read_text().split()
    assert name == "radar.json.gz"
    assert expected == hashlib.sha256(archive.read_bytes()).hexdigest()
    subprocess.run(
        ["sha256sum", "--check", "radar.json.gz.sha256"], cwd=tmp_path / "out", check=True
    )


def test_an_unchanged_corpus_gives_an_identical_archive(tmp_path):
    # The publish step skips the upload when the digest is unchanged; a name or
    # timestamp in the gzip header would defeat that every day.
    source = _corpus(tmp_path)

    first = archive_script.build_archive(source, tmp_path / "a").read_bytes()
    second = archive_script.build_archive(source, tmp_path / "b").read_bytes()

    assert first == second


def test_the_published_links_name_the_asset_the_workflow_uploads():
    index = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    datasets = [
        json.loads(block)
        for block in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', index, flags=re.S
        )
    ]
    [dataset] = [block for block in datasets if block.get("@type") == "Dataset"]
    links = {entry["contentUrl"] for entry in dataset["distribution"]}
    assert archive_script.DOWNLOAD_URL in links
    assert archive_script.DOWNLOAD_URL in (ROOT / "site" / "llms.txt").read_text()

    publish = "\n".join(step.get("run", "") for step in JOBS["publish-radar-archive"]["steps"])
    assert f"tag={archive_script.RELEASE_TAG}" in publish
    name = archive_script.ASSET_NAME
    assert f"for name in {name} {name}.sha256; do" in publish


def test_nothing_in_the_deploy_waits_on_the_archive():
    # A failed compression or upload must never hold back the site.
    for job in ("deploy", "deploy-retry", "deploy-complete"):
        assert "publish-radar-archive" not in str(JOBS[job].get("needs", ""))
    assert JOBS["publish-radar-archive"]["needs"] == "deploy-complete"
    build_steps = {step.get("name"): step for step in JOBS["build"]["steps"]}
    for name in (
        "Compress the full corpus for its Release",
        "Upload the compressed corpus for publishing",
    ):
        assert build_steps[name]["continue-on-error"] is True


def test_pages_drops_the_full_corpus_only_once_its_archive_is_uploaded():
    # #1610: the Release serves radar.json, so the Pages copy goes, but only
    # after the compressed copy is uploaded for publishing and before the Pages
    # artifact is taken; a failed compression or upload keeps it on Pages.
    steps = JOBS["build"]["steps"]
    names = [step.get("name") for step in steps]
    upload = steps[names.index("Upload the compressed corpus for publishing")]
    drop = steps[names.index("Remove the full corpus from Pages artifact")]
    assert drop["run"].split() == ["rm", "site/data/radar.json"]
    assert drop["if"] == f"${{{{ steps.{upload['id']}.outcome == 'success' }}}}"
    assert (
        names.index("Upload the compressed corpus for publishing")
        < names.index("Remove the full corpus from Pages artifact")
        < names.index("Upload Pages artifact")
    )


FAKE_GH = """#!/usr/bin/env python3
import hashlib, json, os, sys
from pathlib import Path
args = sys.argv[1:]
state = Path(os.environ["STATE"])
assets = json.loads(state.read_text())
with Path(os.environ["CALLS"]).open("a") as f:
    f.write(json.dumps(args) + "\\n")
def save():
    state.write_text(json.dumps(assets))
uploaded = any('"upload"' in line for line in open(os.environ["CALLS"]))
if args[:2] == ["release", "view"] and "--json" in args:
    if uploaded and os.environ.get("FAIL_LISTING_AFTER_UPLOAD"):
        raise SystemExit("listing failed")
    print(json.dumps({"assets": assets}))
elif args[:2] == ["release", "view"]:
    raise SystemExit(0 if os.environ["EXISTS"] == "1" else 1)
elif args[:2] == ["release", "create"]:
    pass
elif args[:2] == ["release", "upload"]:
    path = Path(args[3])
    if "--clobber" in args:
        assets[:] = [a for a in assets if a["name"] != path.name]
        save()
    if path.name == os.environ.get("FAIL_UPLOAD"):
        raise SystemExit("upload failed")
    number = int(os.environ["NEXT_ID"]) + len(open(os.environ["CALLS"]).readlines())
    assets.append({
        "name": path.name,
        "state": os.environ.get("STAGED_STATE") or "uploaded",
        "digest": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
        "apiUrl": f"https://api.github.com/repos/example/radar/releases/assets/{number}",
    })
    save()
elif args[:2] == ["release", "delete-asset"]:
    assets[:] = [a for a in assets if a["name"] != args[3]]
    save()
elif args[0] == "api" and "PATCH" in args:
    number = args[args.index("PATCH") + 1].rsplit("/", 1)[1]
    name = next(arg[5:] for arg in args if arg.startswith("name="))
    # GitHub refuses a name another asset already holds, in any state.
    if any(a["name"] == name and not a["apiUrl"].endswith("/" + number) for a in assets):
        raise SystemExit("already_exists")
    for asset in assets:
        if asset["apiUrl"].endswith("/" + number):
            asset["name"] = name
    save()
else:
    raise SystemExit("unexpected gh command")
"""


def _publish(tmp_path, *, release_exists, current, fail_upload=None, **faults):
    """Run the publish step against a fake gh that keeps the release's assets.

    current maps an asset name to "same" (its digest matches the local file),
    "stale" (a different digest) or is absent (the asset is missing). Returns
    the gh calls, the release's assets afterwards, and the step's exit code.
    """
    out = tmp_path / "radar-archive"
    archive_script.build_archive(_corpus(tmp_path), out)
    mock = tmp_path / "bin" / "gh"
    mock.parent.mkdir()
    mock.write_text(FAKE_GH)
    mock.chmod(0o755)
    assets = []
    for number, (name, state) in enumerate(current.items(), 1):
        local = "sha256:" + hashlib.sha256((out / name).read_bytes()).hexdigest()
        digest = local if state == "same" else "sha256:" + "0" * 64
        assets.append(
            {
                "name": name,
                # "incomplete": a live asset a failed upload left half-written.
                "state": "starter" if state == "incomplete" else "uploaded",
                "digest": digest,
                "apiUrl": f"https://api.github.com/repos/example/radar/releases/assets/{number}",
            }
        )
    state = tmp_path / "assets.json"
    state.write_text(json.dumps(assets))
    calls = tmp_path / "calls"
    calls.touch()
    script = JOBS["publish-radar-archive"]["steps"][-1]["run"]
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{mock.parent}:{os.environ['PATH']}",
            "GITHUB_REPOSITORY": "example/radar",
            "GITHUB_SHA": "abc123",
            "CALLS": str(calls),
            "STATE": str(state),
            "NEXT_ID": "100",
            "EXISTS": "1" if release_exists else "0",
            "FAIL_UPLOAD": fail_upload or "",
            **faults,
        },
    )
    published = {asset["name"]: asset["digest"] for asset in json.loads(state.read_text())}
    local = {
        name: "sha256:" + hashlib.sha256((out / name).read_bytes()).hexdigest()
        for name in (GZ, SUM)
    }
    calls_made = [json.loads(line) for line in calls.read_text().splitlines()]
    return calls_made, published, local, result.returncode


GZ, SUM = "radar.json.gz", "radar.json.gz.sha256"


@pytest.mark.parametrize(
    ("release_exists", "current", "uploaded"),
    [
        (False, {}, [GZ, SUM]),
        (True, {GZ: "stale", SUM: "stale"}, [GZ, SUM]),
        (True, {GZ: "same", SUM: "same"}, []),
        # The archive went up but its checksum did not: only the checksum is
        # sent again.
        (True, {GZ: "same"}, [SUM]),
        (True, {GZ: "same", SUM: "stale"}, [SUM]),
        (True, {SUM: "same"}, [GZ]),
        # A failed upload left the live archive half-written; it is replaced.
        (True, {GZ: "incomplete", SUM: "same"}, [GZ]),
    ],
    ids=[
        "first-publish",
        "changed-corpus",
        "unchanged-corpus",
        "checksum-missing",
        "checksum-stale",
        "archive-missing",
        "archive-incomplete",
    ],
)
def test_the_publish_step_replaces_exactly_the_assets_that_differ(
    tmp_path, release_exists, current, uploaded
):
    calls, published, local, code = _publish(
        tmp_path, release_exists=release_exists, current=current
    )

    assert code == 0
    creates = [call for call in calls if call[1] == "create"]
    uploads = [call for call in calls if call[1] == "upload"]
    assert len(creates) == (0 if release_exists else 1)
    assert all("--latest=false" in call for call in creates)
    assert [Path(call[3]).name for call in uploads] == [f"{name}.next" for name in uploaded]
    assert all(call[2] == "radar-archive" for call in uploads)
    # The release ends with exactly the two files, each the local one.
    assert published == local


@pytest.mark.parametrize("failing", [GZ, SUM])
def test_a_failed_upload_leaves_both_live_assets_in_place(tmp_path, failing):
    # Pages no longer carries radar.json (#1610), and readers check the archive
    # against its checksum, so a failed upload of either file must leave the
    # published pair exactly as it was: neither is replaced.
    current = {GZ: "stale", SUM: "stale"}
    calls, published, local, code = _publish(
        tmp_path, release_exists=True, current=current, fail_upload=f"{failing}.next"
    )

    assert code != 0
    for name in (GZ, SUM):
        assert published[name] == "sha256:" + "0" * 64  # the previous file
        assert published[name] != local[name]
    assert not [call for call in calls if call[1:2] == ["delete-asset"]]
    assert not [call for call in calls if call[0] == "api"]


@pytest.mark.parametrize(
    "fault",
    [{"FAIL_LISTING_AFTER_UPLOAD": "1"}, {"STAGED_STATE": "starter"}],
    ids=["listing-fails", "staged-asset-not-ready"],
)
def test_the_live_asset_stays_until_the_staged_one_is_listed(tmp_path, fault):
    # A failed or incomplete listing after the upload must stop the step
    # before the live asset is deleted, never rename into an empty id.
    current = {GZ: "stale", SUM: "stale"}
    calls, published, local, code = _publish(
        tmp_path, release_exists=True, current=current, **fault
    )

    assert code != 0
    assert published[GZ] != local[GZ]  # the previous archive, still live
    assert not [call for call in calls if call[1:2] == ["delete-asset"]]
    assert not [call for call in calls if call[0] == "api"]


def _push_triggers(path: str) -> bool:
    """Whether a push to main that changes only `path` runs the Pages workflow."""
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "pages.yml").read_text())
    triggers = workflow.get("on", workflow.get(True))
    for pattern in triggers["push"]["paths"]:
        # GitHub filter globs: `**` crosses directories, `*` stops at a slash.
        parts = re.split(r"(\*\*|\*)", pattern)
        regex = "".join(
            ".*" if part == "**" else "[^/]*" if part == "*" else re.escape(part) for part in parts
        )
        if re.fullmatch(regex, path):
            return True
    return False


def test_a_generator_only_change_redeploys_the_archive():
    # Toby's case on #1694: a later commit that only repairs the compression
    # script must still rebuild and republish the archive.
    assert _push_triggers("scripts/build_radar_archive.py")
    assert not _push_triggers("scripts/some_unrelated_tool.py")
