"""Compress site/data/radar.json for the rolling `radar-archive` release (#1610).

The full corpus grows about 4-5 MB a day inside the GitHub Pages artifact,
which has a 1 GB limit. This writes the compressed copy that the Pages
workflow publishes as a GitHub Release asset, so the Pages copy can later be
removed without leaving downloaders with nothing.

Writes, into the output directory:
  radar.json.gz         the corpus, byte-identical once decompressed
  radar.json.gz.sha256  its checksum, in `sha256sum --check` format

The gzip header carries no name or timestamp, so an unchanged corpus gives an
identical file and the publish step can skip the upload.

    python scripts/build_radar_archive.py site/data/radar.json radar-archive/
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import shutil
from pathlib import Path

RELEASE_TAG = "radar-archive"
ASSET_NAME = "radar.json.gz"
REPOSITORY = "ktwu01/benchmark-radar"
# The asset keeps one name, so this link never changes (site/index.html, llms.txt).
DOWNLOAD_URL = f"https://github.com/{REPOSITORY}/releases/download/{RELEASE_TAG}/{ASSET_NAME}"
CHUNK = 1 << 20


def build_archive(source: Path, output_dir: Path) -> Path:
    """Write the compressed corpus and its checksum; return the archive path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    archive = output_dir / ASSET_NAME
    with (
        source.open("rb") as raw,
        archive.open("wb") as handle,
        gzip.GzipFile(filename="", mode="wb", fileobj=handle, mtime=0, compresslevel=6) as gz,
    ):
        shutil.copyfileobj(raw, gz, CHUNK)
    digest = hashlib.sha256()
    with archive.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    checksum = output_dir / f"{ASSET_NAME}.sha256"
    checksum.write_text(f"{digest.hexdigest()}  {ASSET_NAME}\n", encoding="utf-8")
    return archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="site/data/radar.json")
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    archive = build_archive(args.source, args.output_dir)
    print(f"Wrote {archive} ({archive.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
