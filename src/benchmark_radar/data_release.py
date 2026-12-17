"""Build the verified data bundle consumed by installed Benchmark Radar CLIs."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from .citation import citation_txt, export_citation
from .query import QueryPaths, QueryService
from .snapshots import load_snapshots

DATA_RELEASE_SCHEMA_VERSION = 1
DEFAULT_RELEASE_DIR = Path("site/data/cli")
DEFAULT_RELEASE_BASE_URL = "https://github.com/ktwu01/benchmark-radar/releases/download/cli-data"
DEFAULT_RELEASE_FILENAME = "benchmark-radar-data-{digest}.zip"
_ZIP_TIMESTAMP = (2020, 1, 1, 0, 0, 0)


def _data_version(generated_at: str) -> str:
    value = generated_at.replace("+00:00", "Z").replace(":", "-")
    if not re.fullmatch(r"[0-9TZ.+-]+", value):
        raise ValueError(f"generated_at cannot form a data version: {generated_at!r}")
    return value


def _write_zip_member(archive: zipfile.ZipFile, name: str, payload: bytes) -> None:
    info = zipfile.ZipInfo(name, date_time=_ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    archive.writestr(info, payload, compresslevel=9)


def build_data_release(
    *,
    paths: QueryPaths,
    output_dir: Path = DEFAULT_RELEASE_DIR,
    base_url: str = DEFAULT_RELEASE_BASE_URL,
) -> dict[str, Any]:
    """Write one deterministic, complete CLI data bundle and its manifest."""

    status = QueryService(paths).status()
    if status["status"] != "ok":
        raise ValueError("refusing to publish a degraded Benchmark Radar dataset")
    # `status` stays "ok" for a catalog that lacks a required source, so an
    # already-installed stale dataset keeps answering. A new release must not
    # be one: it would publish the partial catalog this check exists to catch.
    if missing := status["catalog"]["missing_sources"]:
        raise ValueError(
            "refusing to publish a catalog missing required sources: " + ", ".join(missing)
        )
    snapshots = load_snapshots(paths.snapshots)
    generated_at = snapshots[-1]["generated_at"]
    # The timestamp gives humans a useful release ordering, while the digest
    # makes the version immutable even when catalog/shard data changes without
    # a new snapshot.  Without the content suffix, clients could mistake a
    # changed archive for an already-installed release and stay stale forever.
    timestamp_version = _data_version(generated_at)
    output_dir.mkdir(parents=True, exist_ok=True)

    members: list[tuple[str, Path]] = [("benchmark-index.json", paths.index)]
    members.extend(
        (f"benchmarks/{path.name}", path) for path in sorted(paths.shards.glob("*.json"))
    )
    members.extend(
        (f"snapshots/{path.name}", path) for path in sorted(paths.snapshots.glob("*.json"))
    )
    # The Zenodo version map groups an installed dataset's search results as
    # the site's are (#1367).
    if paths.zenodo_versions.exists():
        members.append(("zenodo_versions.yml", paths.zenodo_versions))
    # So an installed dataset shows the descriptions authors asked for (#1497).
    if paths.record_links.exists():
        members.append(("record_links.yml", paths.record_links))
    # Data that leaves the site says how to cite it (#1548).
    snapshot = generated_at[:10]
    citation = citation_txt(snapshot).encode("utf-8")
    temporary = output_dir / ".benchmark-radar-data.zip.tmp"
    try:
        with zipfile.ZipFile(temporary, "w") as archive:
            _write_zip_member(archive, "CITATION.txt", citation)
            for archive_name, source in members:
                _write_zip_member(archive, archive_name, source.read_bytes())
        payload = temporary.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        data_version = f"{timestamp_version}-{digest[:12]}"
        filename = DEFAULT_RELEASE_FILENAME.format(digest=digest[:12])
        bundle_path = output_dir / filename
        temporary.replace(bundle_path)
    finally:
        temporary.unlink(missing_ok=True)

    manifest = {
        "schema_version": DATA_RELEASE_SCHEMA_VERSION,
        "data_version": data_version,
        "generated_at": generated_at,
        "benchmark_count": status["catalog"]["count"],
        "snapshot_count": status["radar"]["snapshot_count"],
        "citation": export_citation(snapshot),
        "artifact": {
            "filename": filename,
            "url": f"{base_url.rstrip('/')}/{filename}",
            "sha256": digest,
            "size": len(payload),
            "uncompressed_size": len(citation) + sum(path.stat().st_size for _, path in members),
            "file_count": len(members) + 1,
            "format": "zip",
        },
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest
