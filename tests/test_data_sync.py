from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import urllib.error
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from benchmark_radar.data_release import (
    DEFAULT_RELEASE_BASE_URL,
    DEFAULT_RELEASE_FILENAME,
    build_data_release,
)
from benchmark_radar.data_store import (
    DEFAULT_MANIFEST_URL,
    DataStore,
    DataSyncError,
    _allowed_download_url,
    default_data_home,
)
from benchmark_radar.models import RadarItem, RadarRun, SourceHealth
from benchmark_radar.query import REQUIRED_CATALOG_SOURCES as PUBLISHED_REQUIRED_SOURCES
from benchmark_radar.query import QueryPaths, QueryService
from benchmark_radar.query_cli import run_query_cli
from benchmark_radar.snapshots import write_snapshot
from benchmark_radar.zenodo_versions import load_version_map, write_zenodo_versions


class _Response(io.BytesIO):
    def __init__(
        self,
        payload: bytes,
        *,
        headers: dict[str, str] | None = None,
        url: str = "https://example.test/data",
    ):
        super().__init__(payload)
        self.headers = headers or {}
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def geturl(self):
        return self.url


class _Remote:
    def __init__(self, manifest_url: str, manifest: dict, bundle: bytes):
        self.manifest_url = manifest_url
        self.manifest = manifest
        self.bundle = bundle
        self.bundle_requests = 0

    def urlopen(self, request, **kwargs):
        url = request.full_url
        if url == self.manifest_url:
            return _Response(
                json.dumps(self.manifest).encode(),
                headers={"ETag": '"release-1"'},
                url=url,
            )
        if url == self.manifest["artifact"]["url"]:
            self.bundle_requests += 1
            return _Response(self.bundle, url=url)
        raise AssertionError(f"unexpected URL: {url}")


@pytest.fixture(autouse=True)
def _fixture_catalog_is_complete(monkeypatch):
    # The fixture catalog is one "fixture" source standing in for the six
    # published ones; releases and syncs refuse a catalog that lacks a
    # required source, so here that one source is the complete set. Tests of
    # missing sources set their own requirement.
    monkeypatch.setattr("benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture"}))


def _source_tree(tmp_path: Path, *, name: str = "Agent Workbench", day: int = 29) -> QueryPaths:
    index = tmp_path / "source" / "benchmark-index.json"
    shards = tmp_path / "source" / "benchmarks"
    snapshots = tmp_path / "source" / "snapshots"
    index.parent.mkdir(parents=True)
    shards.mkdir()
    record = {
        "slug": "agent-workbench",
        "key": "catalog:agent-workbench",
        "name": name,
        "source": "fixture",
        "publisher": "Example Lab",
        "released": "2026-01-01",
        "openness": "open",
        "modality": "text",
        "description": "Long-horizon coding agent evaluation.",
        "categories": ["agent"],
        "languages": ["en"],
        "score_count": 1,
        "has_paper": True,
        "has_repo": True,
        "has_dataset": True,
        "has_size": True,
    }
    index.write_text(
        json.dumps({"schema_version": 1, "count": 1, "benchmarks": [record]}),
        encoding="utf-8",
    )
    (shards / "agent-workbench.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "record": {**record, "artifacts": []},
                "siblings": [],
                "scores_by_source": {},
            }
        ),
        encoding="utf-8",
    )
    generated_at = datetime(2026, 8, day, 5, 0, tzinfo=UTC)
    write_snapshot(
        RadarRun(
            generated_at=generated_at,
            since=generated_at - timedelta(hours=48),
            items=[
                RadarItem(
                    source="GitHub",
                    source_id="example/agent-bench",
                    title="New Agent Benchmark",
                    url="https://github.com/example/agent-bench",
                    published_at=generated_at,
                    summary="New evaluation for coding agents.",
                )
            ],
            health=[
                SourceHealth(source=source, ok=True, item_count=1, method="API")
                for source in ("arxiv", "github", "huggingface")
            ],
        ),
        snapshots,
    )
    versions = tmp_path / "source" / "zenodo_versions.yml"
    write_zenodo_versions(versions, {"24538325": "23912714"}, ["23912715"])
    request = {
        "source": "GitHub",
        "source_id": "example/agent-bench",
        "requested_by": "The author, by email",
        "issue": 1497,
        "summary": "Evaluation for coding agents, as its author now describes it.",
    }
    (snapshots.parent / "record_links.yml").write_text(
        json.dumps({"records": [request]}), encoding="utf-8"
    )
    return QueryPaths(index=index, shards=shards, snapshots=snapshots, zenodo_versions=versions)


def _release(tmp_path: Path, *, name: str = "Agent Workbench", day: int = 29):
    paths = _source_tree(tmp_path, name=name, day=day)
    output = tmp_path / "published"
    manifest = build_data_release(paths=paths, output_dir=output)
    bundle_path = output / manifest["artifact"]["filename"]
    manifest_url = "https://example.test/data/cli/manifest.json"
    remote_manifest = {
        **manifest,
        "artifact": {
            **manifest["artifact"],
            "url": f"https://example.test/data/cli/{bundle_path.name}",
        },
    }
    return remote_manifest, bundle_path.read_bytes(), manifest_url


def test_default_data_home_is_cross_platform_and_overridable(monkeypatch, tmp_path: Path) -> None:
    # Regression: repository-relative defaults made an installed CLI depend on cwd.
    monkeypatch.setenv("BENCHMARK_RADAR_HOME", str(tmp_path / "custom"))
    assert default_data_home() == tmp_path / "custom"

    monkeypatch.delenv("BENCHMARK_RADAR_HOME")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "person"))
    assert default_data_home() == tmp_path / "person" / ".benchmark-radar"


def test_release_bundle_is_complete_deterministic_and_self_describing(tmp_path: Path) -> None:
    # Regression: publishing only the search index made show/recent fail after init.
    paths = _source_tree(tmp_path)
    first = build_data_release(paths=paths, output_dir=tmp_path / "published")
    first_bytes = (tmp_path / "published" / first["artifact"]["filename"]).read_bytes()
    second = build_data_release(paths=paths, output_dir=tmp_path / "published")
    second_bytes = (tmp_path / "published" / second["artifact"]["filename"]).read_bytes()

    assert first == second
    assert first_bytes == second_bytes
    assert first["benchmark_count"] == 1
    assert first["snapshot_count"] == 1
    assert first["artifact"]["filename"].startswith("benchmark-radar-data-")
    assert first["artifact"]["filename"].endswith(".zip")
    assert DEFAULT_RELEASE_FILENAME == "benchmark-radar-data-{digest}.zip"
    assert first["artifact"]["sha256"] == hashlib.sha256(first_bytes).hexdigest()
    with zipfile.ZipFile(io.BytesIO(first_bytes)) as archive:
        assert sorted(archive.namelist()) == [
            "CITATION.txt",
            "benchmark-index.json",
            "benchmarks/agent-workbench.json",
            "record_links.yml",
            "snapshots/2026-08-29.json",
            "zenodo_versions.yml",
        ]
        # The bundle says how to cite the data it carries (#1548).
        assert "arXiv:2609.11115" in archive.read("CITATION.txt").decode("utf-8")
    assert first["citation"]["arxiv_id"] == "2609.11115"


def test_deploy_and_ci_build_the_downloadable_release_after_its_inputs() -> None:
    # Regression: an init command is useless when Pages never publishes its artifact.
    pages = Path(".github/workflows/pages.yml").read_text(encoding="utf-8")
    ci = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    for workflow in (pages, ci):
        assert (
            workflow.index("benchmark-radar normalize-catalog")
            < workflow.index("benchmark-radar classify")
            < workflow.index("benchmark-radar build-data-release")
        )
    assert "gh release upload cli-data" in pages
    # The rolling data drop must never take the "Latest" slot from a versioned release.
    assert "--latest=false" in pages
    assert "publish-cli-data:\n    needs: build" in pages
    assert "deploy:\n    needs: [build, publish-cli-data]" in pages
    assert "deploy-retry:" in pages
    assert "needs: deploy-complete" in pages
    assert "needs: [deploy, deploy-retry]" in pages
    assert "prune-cli-data:" in pages
    assert "prune-cli-data:\n    needs: [deploy-complete, publish-cli-data]" in pages
    assert "already exists" in pages
    assert "sha256sum" in pages
    assert "gh release delete-asset cli-data" in pages
    assert (
        pages.index("Upload CLI data release for publishing")
        < pages.index("Remove CLI archive from Pages artifact")
        < pages.index("Upload Pages artifact")
    )
    assert (
        pages.index("Upload Hugging Face dataset release")
        < pages.index("Remove Hugging Face export from Pages artifact")
        < pages.index("Upload Pages artifact")
    )


@pytest.mark.parametrize(
    ("deploy", "retry", "cancelled", "expected"),
    [
        ("success", "skipped", False, True),
        ("failure", "success", False, True),
        ("failure", "failure", False, False),
        ("cancelled", "skipped", True, False),
        ("success", "skipped", True, False),
    ],
)
def test_post_deploy_jobs_run_only_after_success(deploy, retry, cancelled, expected):
    # A skipped retry or failed first attempt propagates through needs unless
    # every downstream consumer overrides the default success() condition.
    jobs = yaml.safe_load(Path(".github/workflows/pages.yml").read_text())["jobs"]
    results = {"deploy": deploy, "deploy-retry": retry, "publish-cli-data": "success"}

    def permits(job):
        expression = jobs[job].get("if", "success()")
        expression = expression.removeprefix("${{").removesuffix("}}").strip()
        expression = expression.replace("!cancelled()", str(not cancelled))
        expression = expression.replace("always()", "True")
        expression = expression.replace("success()", str(deploy == retry == "success"))
        expression = re.sub(
            r"needs\.([\w-]+)\.result",
            lambda match: repr(results[match[1]]),
            expression,
        )
        expression = " ".join(expression.split()).replace("&&", "and").replace("||", "or")
        return eval(expression, {"__builtins__": {}}, {})

    complete = permits("deploy-complete")
    assert complete == expected
    results["deploy-complete"] = "success" if complete else "skipped"
    for job in ("publish-hf-dataset", "prune-cli-data"):
        assert permits(job) == expected
    results["publish-cli-data"] = "failure"
    assert not permits("prune-cli-data")


def test_public_defaults_keep_bulk_downloads_off_pages() -> None:
    assert DEFAULT_MANIFEST_URL == "https://benchmark-radar.org/data/cli/manifest.json"
    assert DEFAULT_RELEASE_BASE_URL.startswith(
        "https://github.com/ktwu01/benchmark-radar/releases/download/"
    )


def test_init_downloads_validates_and_queries_managed_data(monkeypatch, tmp_path: Path) -> None:
    # Regression: users had to clone the repository and run a maintainer normalizer.
    manifest, bundle, manifest_url = _release(tmp_path)
    remote = _Remote(manifest_url, manifest, bundle)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=remote.urlopen,
    )

    result = store.initialize()
    service = QueryService(store.query_paths())

    assert result["status"] == "initialized"
    assert result["data_version"] == manifest["data_version"]
    assert remote.bundle_requests == 1
    assert service.search("agent workbench")["results"][0]["name"] == "Agent Workbench"
    assert service.recent()["results"][0]["source_id"] == "example/agent-bench"
    assert service.status()["catalog"]["validated_shard_count"] == 1
    assert [path.name for path in (store.root / "versions").iterdir()] == [manifest["data_version"]]


def test_downloads_verify_against_certifis_ca_bundle(monkeypatch, tmp_path: Path) -> None:
    """#1446: python.org's macOS Python has no system CA store until its
    "Install Certificates" step runs, so the default download must carry
    certifi's bundle, as http.py does, rather than rely on the system one."""
    import ssl

    import certifi

    manifest, bundle, manifest_url = _release(tmp_path)
    remote = _Remote(manifest_url, manifest, bundle)
    contexts = []

    def urlopen(request, **kwargs):
        contexts.append(kwargs.get("context"))
        return remote.urlopen(request, **kwargs)

    monkeypatch.setattr("benchmark_radar.data_store.urllib.request.urlopen", urlopen)
    store = DataStore(root=tmp_path / "home", manifest_url=manifest_url)

    assert store.initialize()["status"] == "initialized"
    expected = ssl.create_default_context(cafile=certifi.where()).get_ca_certs()
    assert contexts and all(isinstance(context, ssl.SSLContext) for context in contexts)
    for context in contexts:
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        assert context.get_ca_certs() == expected


def test_sync_current_release_does_not_redownload_bundle(tmp_path: Path) -> None:
    # Regression: checking freshness downloaded the full dataset on every research run.
    manifest, bundle, manifest_url = _release(tmp_path)
    remote = _Remote(manifest_url, manifest, bundle)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=remote.urlopen,
    )
    store.initialize()

    result = store.sync()

    assert result["status"] == "current"
    assert result["downloaded"] is False
    assert remote.bundle_requests == 1


def test_sync_uses_etag_to_avoid_reloading_unchanged_manifest(tmp_path: Path) -> None:
    # Regression: repeated agent sessions should reduce an unchanged sync to HTTP 304.
    manifest, bundle, manifest_url = _release(tmp_path)
    remote = _Remote(manifest_url, manifest, bundle)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=remote.urlopen,
    )
    store.initialize()

    def not_modified(request, **kwargs):
        assert request.headers["If-none-match"] == '"release-1"'
        raise urllib.error.HTTPError(request.full_url, 304, "Not Modified", {}, None)

    store.urlopen = not_modified
    result = store.sync()

    assert result["status"] == "current"
    assert result["downloaded"] is False


def test_sync_does_not_call_current_when_active_data_is_corrupt(tmp_path: Path) -> None:
    # Regression: manifest equality must not bless damaged local files as current.
    manifest, bundle, manifest_url = _release(tmp_path)
    remote = _Remote(manifest_url, manifest, bundle)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=remote.urlopen,
    )
    store.initialize()
    store.query_paths().index.write_text("{}", encoding="utf-8")

    with pytest.raises(DataSyncError, match="active local dataset is invalid"):
        store.sync()
    assert remote.bundle_requests == 1


def test_plain_http_is_limited_to_loopback_development(tmp_path: Path) -> None:
    # Regression: update endpoints transport the checksum and must not allow HTTP downgrade.
    store = DataStore(root=tmp_path / "home", manifest_url="http://example.test/manifest.json")
    with pytest.raises(DataSyncError, match="must use HTTPS"):
        store.initialize()


def test_loopback_http_is_allowed_for_local_release_tests() -> None:
    # Regression: the URL policy accidentally made the documented local HTTP
    # smoke-test path unreachable, so every local server looked insecure.
    assert _allowed_download_url("http://localhost:8899/manifest.json")
    assert _allowed_download_url("http://127.0.0.1:8899/manifest.json")
    assert _allowed_download_url("http://[::1]:8899/manifest.json")
    assert not _allowed_download_url("http://192.0.2.1/manifest.json")


def test_https_download_rejects_redirect_downgrade(tmp_path: Path) -> None:
    # Regression: urllib follows redirects, so checking only the requested URL misses downgrade.
    manifest, bundle, manifest_url = _release(tmp_path)

    def downgraded(request, **kwargs):
        return _Response(b"{}", url="http://evil.example/download")

    store = DataStore(root=tmp_path / "home", manifest_url=manifest_url, urlopen=downgraded)
    with pytest.raises(DataSyncError, match="redirected to an insecure URL"):
        store.initialize()


def test_sync_switches_atomically_and_keeps_only_latest_version(tmp_path: Path) -> None:
    # Regression: daily versions accumulated forever in the user's home directory.
    first_manifest, first_bundle, manifest_url = _release(tmp_path / "first", day=29)
    first_remote = _Remote(manifest_url, first_manifest, first_bundle)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=first_remote.urlopen,
    )
    store.initialize()

    second_manifest, second_bundle, _ = _release(
        tmp_path / "second", name="Agent Workbench 2", day=30
    )
    second_remote = _Remote(manifest_url, second_manifest, second_bundle)
    store.urlopen = second_remote.urlopen
    result = store.sync()

    assert result["status"] == "updated"
    assert result["previous_version"] == first_manifest["data_version"]
    assert QueryService(store.query_paths()).search("workbench 2")["results"][0]["name"] == (
        "Agent Workbench 2"
    )
    assert [path.name for path in (store.root / "versions").iterdir()] == [
        second_manifest["data_version"]
    ]


def test_sync_detects_catalog_change_with_same_snapshot_timestamp(tmp_path: Path) -> None:
    # Regression: timestamp-only versions treated changed catalog data as
    # current when the latest radar snapshot had not changed.
    first_manifest, first_bundle, manifest_url = _release(
        tmp_path / "first", name="Agent Workbench", day=29
    )
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=_Remote(manifest_url, first_manifest, first_bundle).urlopen,
    )
    store.initialize()

    second_manifest, second_bundle, _ = _release(
        tmp_path / "second", name="Agent Workbench Revised", day=29
    )
    assert second_manifest["generated_at"] == first_manifest["generated_at"]
    assert second_manifest["data_version"] != first_manifest["data_version"]
    remote = _Remote(manifest_url, second_manifest, second_bundle)
    store.urlopen = remote.urlopen

    result = store.sync()

    assert result["status"] == "updated"
    assert result["downloaded"] is True
    assert remote.bundle_requests == 1
    assert QueryService(store.query_paths()).search("revised")["results"][0]["name"] == (
        "Agent Workbench Revised"
    )


def test_sync_rejects_manifest_count_mismatch(tmp_path: Path) -> None:
    # Regression: checksum-valid archives with self-inconsistent manifest
    # counts must not be activated as verified data.
    manifest, bundle, manifest_url = _release(tmp_path)
    manifest["benchmark_count"] = 2
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=_Remote(manifest_url, manifest, bundle).urlopen,
    )

    with pytest.raises(DataSyncError, match="benchmark count does not match manifest"):
        store.initialize()
    assert not (store.root / "state.json").exists()
    assert list((store.root / "versions").iterdir()) == []


def test_sync_rejects_remote_rollback(tmp_path: Path) -> None:
    # Regression: a stale CDN manifest must not roll a client back to older evidence.
    current_manifest, current_bundle, manifest_url = _release(tmp_path / "current", day=30)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=_Remote(manifest_url, current_manifest, current_bundle).urlopen,
    )
    store.initialize()
    old_manifest, old_bundle, _ = _release(tmp_path / "old", day=29)
    store.urlopen = _Remote(manifest_url, old_manifest, old_bundle).urlopen

    with pytest.raises(DataSyncError, match="older than active version"):
        store.sync()
    assert store.state()["data_version"] == current_manifest["data_version"]


def test_failed_sync_preserves_current_version(tmp_path: Path) -> None:
    # Regression: a truncated update must never replace the last verified dataset.
    first_manifest, first_bundle, manifest_url = _release(tmp_path / "first", day=29)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=_Remote(manifest_url, first_manifest, first_bundle).urlopen,
    )
    store.initialize()
    second_manifest, second_bundle, _ = _release(tmp_path / "second", day=30)
    second_manifest["artifact"]["sha256"] = "0" * 64
    store.urlopen = _Remote(manifest_url, second_manifest, second_bundle).urlopen

    with pytest.raises(DataSyncError, match="checksum"):
        store.sync()

    assert store.state()["data_version"] == first_manifest["data_version"]
    assert QueryService(store.query_paths()).status()["status"] == "ok"
    assert [path.name for path in (store.root / "versions").iterdir()] == [
        first_manifest["data_version"]
    ]


def test_failed_retirement_rolls_back_to_previous_version(monkeypatch, tmp_path: Path) -> None:
    # Regression: failing to retire an old version after writing state made sync
    # report failure while silently leaving the new version active.
    first_manifest, first_bundle, manifest_url = _release(tmp_path / "first", day=29)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=_Remote(manifest_url, first_manifest, first_bundle).urlopen,
    )
    store.initialize()
    second_manifest, second_bundle, _ = _release(tmp_path / "second", day=30)
    store.urlopen = _Remote(manifest_url, second_manifest, second_bundle).urlopen
    previous_path = store.root / "versions" / first_manifest["data_version"]
    real_replace = os.replace

    def fail_old_version_replace(source, target):
        if Path(source) == previous_path:
            raise PermissionError("old version is busy")
        return real_replace(source, target)

    monkeypatch.setattr("benchmark_radar.data_store.os.replace", fail_old_version_replace)

    with pytest.raises(DataSyncError, match="cannot retire previous data version"):
        store.sync()

    assert store.state()["data_version"] == first_manifest["data_version"]
    assert [path.name for path in (store.root / "versions").iterdir()] == [
        first_manifest["data_version"]
    ]


def test_physical_cleanup_is_visible_and_retried(monkeypatch, tmp_path: Path) -> None:
    # Regression: a post-activation Windows file lock either lied about rollback
    # or left an extra version forever after the next sync returned current.
    first_manifest, first_bundle, manifest_url = _release(tmp_path / "first", day=29)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=_Remote(manifest_url, first_manifest, first_bundle).urlopen,
    )
    store.initialize()
    second_manifest, second_bundle, _ = _release(tmp_path / "second", day=30)
    store.urlopen = _Remote(manifest_url, second_manifest, second_bundle).urlopen
    real_rmtree = shutil.rmtree

    def fail_obsolete_cleanup(path, *args, **kwargs):
        if Path(path) == store.obsolete_path:
            raise PermissionError("obsolete version is busy")
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr("benchmark_radar.data_store.shutil.rmtree", fail_obsolete_cleanup)
    result = store.sync()

    assert result["status"] == "updated"
    assert result["cleanup_pending"] is True
    assert store.state()["data_version"] == second_manifest["data_version"]
    assert [path.name for path in (store.root / "versions").iterdir()] == [
        second_manifest["data_version"]
    ]
    assert store.obsolete_path.exists()

    monkeypatch.setattr("benchmark_radar.data_store.shutil.rmtree", real_rmtree)
    current = store.sync()

    assert current["status"] == "current"
    assert not store.obsolete_path.exists()


def test_sync_requires_init_and_cli_uses_managed_store(monkeypatch, tmp_path: Path, capsys) -> None:
    # Regression: sync silently creating state made init and corruption indistinguishable.
    home = tmp_path / "home"
    monkeypatch.setenv("BENCHMARK_RADAR_HOME", str(home))
    assert run_query_cli(["sync", "--json"]) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"]["code"] == "not_initialized"

    manifest, bundle, manifest_url = _release(tmp_path / "release")
    remote = _Remote(manifest_url, manifest, bundle)
    monkeypatch.setattr("benchmark_radar.data_store.urllib.request.urlopen", remote.urlopen)
    assert run_query_cli(["init", "--manifest-url", manifest_url, "--json"]) == 0
    capsys.readouterr()

    assert run_query_cli(["search", "agent workbench", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["data"]["data_version"] == manifest["data_version"]
    assert payload["results"][0]["name"] == "Agent Workbench"


def test_unsafe_archive_member_is_rejected(tmp_path: Path) -> None:
    # Regression: an untrusted release archive must not write outside managed storage.
    manifest, _, manifest_url = _release(tmp_path)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../escaped.json", "{}")
        archive.writestr("benchmark-index.json", "{}")
        archive.writestr("snapshots/example.json", "{}")
    bundle = buffer.getvalue()
    manifest["artifact"]["sha256"] = hashlib.sha256(bundle).hexdigest()
    manifest["artifact"]["size"] = len(bundle)
    manifest["artifact"]["uncompressed_size"] = 6
    manifest["artifact"]["file_count"] = 3
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=_Remote(manifest_url, manifest, bundle).urlopen,
    )

    with pytest.raises(DataSyncError, match="unsafe archive path"):
        store.initialize()
    assert not (tmp_path / "escaped.json").exists()


def _cli_paths(paths: QueryPaths) -> list[str]:
    return [
        "--index",
        str(paths.index),
        "--shards",
        str(paths.shards),
        "--snapshots",
        str(paths.snapshots),
    ]


def test_status_reports_catalog_sources_and_required_gaps(monkeypatch, tmp_path: Path) -> None:
    # Issue #1336: a cached catalog from before Model reports existed answered
    # every search from three of four sources and `status` said only "ok".
    monkeypatch.setattr(
        "benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture", "model_reports"})
    )
    status = QueryService(_source_tree(tmp_path)).status()

    assert status["catalog"]["sources"] == {"fixture": 1}
    assert status["catalog"]["missing_sources"] == ["model_reports"]
    # Reported, not degraded: `sync` refuses a degraded dataset, and sync is
    # how a reader repairs a stale catalog.
    assert status["status"] == "ok"


def test_cli_warns_on_stderr_when_the_catalog_lacks_a_required_source(
    monkeypatch, capsys, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture", "model_reports"})
    )
    paths = _source_tree(tmp_path)

    assert run_query_cli(["search", "agent workbench", "--json", *_cli_paths(paths)]) == 0
    captured = capsys.readouterr()
    # stdout stays the bare JSON payload; the warning rides stderr.
    assert json.loads(captured.out)["results"][0]["name"] == "Agent Workbench"
    assert "no records from model_reports" in captured.err
    assert "benchmark-radar sync" in captured.err
    # The citation reminder is still the last thing an agent sees.
    from benchmark_radar.query_cli import cite_reminder

    assert captured.err.rstrip().endswith(cite_reminder().rstrip())
    assert captured.err.index("no records from") < captured.err.index(cite_reminder().strip())

    assert run_query_cli(["status", *_cli_paths(paths)]) == 0
    captured = capsys.readouterr()
    assert "sources: fixture 1" in captured.out
    assert "no records from model_reports" in captured.err


def test_cli_is_silent_when_every_required_source_is_present(
    monkeypatch, capsys, tmp_path: Path
) -> None:
    monkeypatch.setattr("benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture"}))
    paths = _source_tree(tmp_path)

    assert run_query_cli(["search", "agent workbench", "--json", *_cli_paths(paths)]) == 0
    assert "no records from" not in capsys.readouterr().err


def test_a_failed_query_keeps_stderr_as_the_bare_error(monkeypatch, capsys, tmp_path) -> None:
    # Agents parse a failed command's stderr as one JSON error, so the
    # partial-catalog warning must not print ahead of it.
    monkeypatch.setattr(
        "benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture", "model_reports"})
    )
    paths = _source_tree(tmp_path)

    assert run_query_cli(["show", "no-such-benchmark", "--json", *_cli_paths(paths)]) != 0
    error = json.loads(capsys.readouterr().err)["error"]
    # Codex review on #1359: the 404 itself carries the gap, so a record from
    # a missing source never looks genuinely absent.
    assert error["code"] == "not_found"
    assert error["missing_sources"] == ["model_reports"]
    assert "benchmark-radar sync" in error["message"]


def test_not_found_from_a_complete_catalog_keeps_the_plain_envelope(
    monkeypatch, capsys, tmp_path: Path
) -> None:
    monkeypatch.setattr("benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture"}))
    paths = _source_tree(tmp_path)

    assert run_query_cli(["show", "no-such-benchmark", "--json", *_cli_paths(paths)]) != 0
    assert json.loads(capsys.readouterr().err)["error"] == {
        "code": "not_found",
        "message": "benchmark 'no-such-benchmark' was not found in the catalog index",
    }


def test_http_not_found_carries_the_same_missing_sources(monkeypatch, tmp_path: Path) -> None:
    from benchmark_radar.query import QueryError, error_payload

    monkeypatch.setattr(
        "benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture", "model_reports"})
    )
    with pytest.raises(QueryError) as caught:
        QueryService(_source_tree(tmp_path)).show("no-such-benchmark")
    assert caught.value.status == 404
    assert error_payload(caught.value)["error"]["missing_sources"] == ["model_reports"]


def test_every_published_catalog_source_is_required() -> None:
    # Codex review on #1359: a stale index missing only claire_radar or
    # benchmark_saturation must warn too; claire_radar alone is most rows.
    # Aider joined in #1366, so a rebuild that loses it warns as well.
    assert PUBLISHED_REQUIRED_SOURCES == {
        "aider",
        "artificial_analysis",
        "benchmark_saturation",
        "claire_radar",
        "llm_stats",
        "model_reports",
        "opencompass_hub",
    }


@pytest.mark.parametrize(
    "command",
    [["recent"], ["search", "agent workbench", "--scope", "radar"]],
)
def test_radar_only_commands_neither_load_nor_judge_the_catalog(
    monkeypatch, capsys, tmp_path: Path, command: list[str]
) -> None:
    # Codex review on #1359: `recent` and a radar-scoped search answer from
    # snapshots alone, so a missing catalog must not fail them and a stale one
    # must not claim their results come from a partial corpus.
    paths = _source_tree(tmp_path)
    paths.index.unlink()

    assert run_query_cli([*command, "--json", *_cli_paths(paths)]) == 0
    captured = capsys.readouterr()
    json.loads(captured.out)
    assert "no records from" not in captured.err


@pytest.mark.parametrize("index_state", ["missing", "malformed"])
def test_an_invalid_argument_is_reported_before_the_catalog_is_judged(
    capsys, tmp_path: Path, index_state: str
) -> None:
    # Review on #1359 (toby-bridges): the coverage check read the index before
    # search validated --limit, so a missing or malformed index turned
    # invalid_limit (exit 2) into a data error (exit 1), unlike HTTP.
    import threading
    import urllib.request

    from benchmark_radar.query_http import create_query_server

    paths = _source_tree(tmp_path)
    if index_state == "missing":
        paths.index.unlink()
    else:
        paths.index.write_text("{not json", encoding="utf-8")

    exit_code = run_query_cli(["search", "agent", "--limit", "0", "--json", *_cli_paths(paths)])
    cli_error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])

    server = create_query_server(QueryService(paths), host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(urllib.error.HTTPError) as captured:
            urllib.request.urlopen(
                f"http://127.0.0.1:{server.server_port}/api/v1/search?q=agent&limit=0",
                timeout=5,
            )
        http_error = json.loads(captured.value.read())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert exit_code == 2
    assert captured.value.code == 400
    assert cli_error["error"]["code"] == http_error["error"]["code"] == "invalid_limit"


def test_a_release_is_refused_while_a_required_source_is_missing(
    monkeypatch, tmp_path: Path
) -> None:
    # Codex review on #1359: status stays "ok" for a partial catalog so an
    # installed stale dataset keeps answering, but publishing one must fail.
    monkeypatch.setattr(
        "benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture", "model_reports"})
    )
    paths = _source_tree(tmp_path)
    with pytest.raises(ValueError, match="missing required sources: model_reports"):
        build_data_release(paths=paths, output_dir=tmp_path / "published")


def test_sync_rejects_a_partial_catalog_and_keeps_the_active_dataset(
    monkeypatch, tmp_path: Path
) -> None:
    # Codex review on #1359: the staged-install check refuses a downloaded
    # catalog that lacks a required source, before activation, and the
    # already-active dataset stays in place and keeps answering.
    first_manifest, first_bundle, manifest_url = _release(tmp_path / "first", day=29)
    store = DataStore(
        root=tmp_path / "home",
        manifest_url=manifest_url,
        urlopen=_Remote(manifest_url, first_manifest, first_bundle).urlopen,
    )
    store.initialize()
    second_manifest, second_bundle, _ = _release(tmp_path / "second", day=30)
    store.urlopen = _Remote(manifest_url, second_manifest, second_bundle).urlopen
    # The published requirement grew after the second release was built.
    monkeypatch.setattr(
        "benchmark_radar.query.REQUIRED_CATALOG_SOURCES", frozenset({"fixture", "model_reports"})
    )

    with pytest.raises(DataSyncError, match="missing required sources: model_reports") as caught:
        store.sync()

    assert caught.value.code == "invalid_artifact"
    assert store.state()["data_version"] == first_manifest["data_version"]
    assert [path.name for path in (store.root / "versions").iterdir()] == [
        first_manifest["data_version"]
    ]


def test_an_installed_dataset_groups_with_the_map_it_shipped(tmp_path: Path) -> None:
    # #1367: an installed CLI reads the Zenodo version map from its active
    # data version, not from whatever directory it runs in.
    manifest, bundle, manifest_url = _release(tmp_path)
    remote = _Remote(manifest_url, manifest, bundle)
    store = DataStore(root=tmp_path / "home", manifest_url=manifest_url, urlopen=remote.urlopen)
    store.initialize()
    paths = store.query_paths()
    assert paths.zenodo_versions.is_file()
    version_map = load_version_map(paths.zenodo_versions)
    assert version_map.versions == {"24538325": "23912714"}
    assert version_map.unresolved == {"23912715"}


def test_offline_search_shows_the_description_an_author_asked_for(tmp_path: Path) -> None:
    # #1497: snapshots keep the source's text, so search needs the author's
    # request from beside them: in an installed release, and in a dataset named
    # by its paths, whatever directory the command runs in.
    manifest, bundle, manifest_url = _release(tmp_path)
    remote = _Remote(manifest_url, manifest, bundle)
    store = DataStore(root=tmp_path / "home", manifest_url=manifest_url, urlopen=remote.urlopen)
    store.initialize()
    installed = store.query_paths()
    named = QueryPaths(
        index=installed.index, shards=installed.shards, snapshots=installed.snapshots
    )
    [snapshot] = installed.snapshots.glob("*.json")
    assert "New evaluation for coding agents." in snapshot.read_text(encoding="utf-8")
    wanted = "Evaluation for coding agents, as its author now describes it."
    for paths in (installed, named):
        service = QueryService(paths)
        [found] = service.search("agent benchmark", scope="radar")["results"]
        assert (found["description"], found["summary_issue"]) == (wanted, 1497)
        [recent] = service.recent()["results"]
        assert recent["summary"] == wanted
