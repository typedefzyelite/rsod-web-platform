#!/usr/bin/env python3
"""Download and extract the official OpenEarthMap archive.

The archive is about 9.1 GB. Downloads are resumable when the server honours
HTTP Range requests. The expected MD5 comes from Zenodo record 7223446.

Examples (run from the repository root):
    python backend/scripts/data_process/download_openearthmap.py
    python backend/scripts/data_process/download_openearthmap.py --extract
    python backend/scripts/data_process/download_openearthmap.py --verify-only
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.utils.paths import Paths


DATASET_URL = (
    "https://zenodo.org/records/7223446/files/OpenEarthMap.zip?download=1"
)
EXPECTED_MD5 = "64155d1dc9d3b68536063f79878e1a67"
DEFAULT_ROOT = Paths.raw_data() / "openearthmap"
DEFAULT_ARCHIVE = DEFAULT_ROOT / "OpenEarthMap.zip"
DEFAULT_EXTRACT_DIR = DEFAULT_ROOT / "extracted"


def md5sum(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.md5()  # noqa: S324 - required to match the published checksum
    with path.open("rb") as file_obj:
        while chunk := file_obj.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _human_size(value: int) -> str:
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} TB"


def download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    existing_size = destination.stat().st_size if destination.exists() else 0
    headers = {"User-Agent": "land-use-platform-openearthmap-downloader/1.0"}
    if existing_size:
        headers["Range"] = f"bytes={existing_size}-"

    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=120) as response:
        status = getattr(response, "status", response.getcode())
        supports_resume = status == 206 and existing_size > 0
        if existing_size and not supports_resume:
            print("Server did not accept resume; restarting the archive download.")
            existing_size = 0

        mode = "ab" if supports_resume else "wb"
        remaining = int(response.headers.get("Content-Length", "0") or 0)
        total = existing_size + remaining if remaining else 0
        downloaded = existing_size
        last_report = -1

        print(f"Downloading: {url}")
        print(f"Destination: {destination}")
        if supports_resume:
            print(f"Resuming from {_human_size(existing_size)}")

        with destination.open(mode) as output:
            while True:
                chunk = response.read(4 * 1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                downloaded += len(chunk)

                percent = int(downloaded * 100 / total) if total else 0
                report_key = percent if total else downloaded // (256 * 1024 * 1024)
                if report_key != last_report:
                    last_report = report_key
                    if total:
                        print(
                            f"  {percent:3d}%  {_human_size(downloaded)} / "
                            f"{_human_size(total)}",
                            flush=True,
                        )
                    else:
                        print(f"  downloaded {_human_size(downloaded)}", flush=True)


def verify(archive: Path) -> None:
    if not archive.is_file():
        raise FileNotFoundError(f"Archive not found: {archive}")
    actual = md5sum(archive)
    if actual.lower() != EXPECTED_MD5:
        raise RuntimeError(
            "OpenEarthMap checksum mismatch. "
            f"expected={EXPECTED_MD5}, actual={actual}. "
            "Keep the partial file only if a download was interrupted; otherwise "
            "move it aside and download again."
        )
    print(f"Checksum OK: {actual}")


def safe_extract(archive: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    resolved_output = output_dir.resolve()
    with zipfile.ZipFile(archive) as zip_file:
        members = zip_file.infolist()
        print(f"Extracting {len(members)} files to {output_dir}")
        for index, member in enumerate(members, start=1):
            target = (output_dir / member.filename).resolve()
            if resolved_output not in target.parents and target != resolved_output:
                raise RuntimeError(f"Unsafe path in ZIP archive: {member.filename}")
            zip_file.extract(member, output_dir)
            if index % 500 == 0 or index == len(members):
                print(f"  extracted {index}/{len(members)}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DATASET_URL)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--extract-dir", type=Path, default=DEFAULT_EXTRACT_DIR)
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--force-extract", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument(
        "--keep-archive",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Keep the ZIP after successful extraction (default: true)",
    )
    args = parser.parse_args()

    archive = args.archive.expanduser().resolve()
    extract_dir = args.extract_dir.expanduser().resolve()

    archive_valid = False
    if archive.is_file():
        print(f"Checking existing archive: {archive}")
        archive_valid = md5sum(archive).lower() == EXPECTED_MD5
        if archive_valid:
            print(f"Existing archive checksum OK: {EXPECTED_MD5}")
        elif args.verify_only:
            raise RuntimeError(f"OpenEarthMap checksum mismatch: {archive}")
        else:
            print("Existing file is partial or invalid; attempting a resumable download.")

    if not args.verify_only and not archive_valid:
        download(args.url, archive)
        verify(archive)
    elif not archive_valid:
        verify(archive)

    if args.extract:
        expected_root = extract_dir / "OpenEarthMap_wo_xBD"
        if expected_root.is_dir() and not args.force_extract:
            print(f"Extracted dataset already exists; skipping: {expected_root}")
        else:
            safe_extract(archive, extract_dir)
        if not args.keep_archive:
            archive.unlink()
            print(f"Removed archive after extraction: {archive}")

    print("OpenEarthMap download step completed.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDownload interrupted. Re-run the command to resume.", file=sys.stderr)
        raise SystemExit(130)
