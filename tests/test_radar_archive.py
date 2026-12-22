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


def _publish(tmp_path, *, release_exists, current):
    """Run the publish step against a fake gh.

    current maps an asset name to "same" (its digest matches the local file),
    "stale" (a different digest) or is absent (the asset is missing).
    """
    out = tmp_path / "radar-archive"
    archive_script.build_archive(_corpus(tmp_path), out)
    mock = tmp_path / "bin" / "gh"
    mock.parent.mkdir()
    mock.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "with Path(os.environ['CALLS']).open('a') as f:\n"
        "    f.write(json.dumps(args) + '\\n')\n"
        "if args[:2] == ['release', 'view'] and '--json' in args:\n"
        "    print(os.environ['ASSETS'])\n"
        "elif args[:2] == ['release', 'view']:\n"
        "    raise SystemExit(0 if os.environ['EXISTS'] == '1' else 1)\n"
        "elif args[:2] not in (['release', 'create'], ['release', 'upload']):\n"
        "    raise SystemExit('unexpected gh command')\n"
    )
    mock.chmod(0o755)
    assets = []
    for name, state in current.items():
        local = "sha256:" + hashlib.sha256((out / name).read_bytes()).hexdigest()
        digest = local if state == "same" else "sha256:" + "0" * 64
        assets.append({"name": name, "state": "uploaded", "digest": digest})
    calls = tmp_path / "calls"
    script = JOBS["publish-radar-archive"]["steps"][-1]["run"]
    subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        cwd=tmp_path,
        check=True,
        env={
            **os.environ,
            "PATH": f"{mock.parent}:{os.environ['PATH']}",
            "GITHUB_REPOSITORY": "example/radar",
            "GITHUB_SHA": "abc123",
            "CALLS": str(calls),
            "EXISTS": "1" if release_exists else "0",
            "ASSETS": json.dumps({"assets": assets}),
        },
    )
    return [json.loads(line) for line in calls.read_text().splitlines()]


GZ, SUM = "radar.json.gz", "radar.json.gz.sha256"


@pytest.mark.parametrize(
    ("release_exists", "current", "uploaded"),
    [
        (False, {}, [GZ, SUM]),
        (True, {GZ: "stale", SUM: "stale"}, [GZ, SUM]),
        (True, {GZ: "same", SUM: "same"}, []),
        # The archive went up but its checksum upload failed: --clobber had
        # already removed the old checksum, so only the checksum is re-sent.
        (True, {GZ: "same"}, [SUM]),
        (True, {GZ: "same", SUM: "stale"}, [SUM]),
        (True, {SUM: "same"}, [GZ]),
    ],
    ids=[
        "first-publish",
        "changed-corpus",
        "unchanged-corpus",
        "checksum-missing",
        "checksum-stale",
        "archive-missing",
    ],
)
def test_the_publish_step_replaces_exactly_the_assets_that_differ(
    tmp_path, release_exists, current, uploaded
):
    calls = _publish(tmp_path, release_exists=release_exists, current=current)

    creates = [call for call in calls if call[1] == "create"]
    uploads = [call for call in calls if call[1] == "upload"]
    assert len(creates) == (0 if release_exists else 1)
    assert all("--latest=false" in call for call in creates)
    assert [call[3] for call in uploads] == [f"radar-archive/{name}" for name in uploaded]
    for call in uploads:
        assert call[2] == "radar-archive"
        assert "--clobber" in call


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
