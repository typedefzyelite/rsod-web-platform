from __future__ import annotations

import hashlib
import posixpath
import zipfile
from pathlib import Path


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> tuple[str, int]:
    """Return a file digest and size without loading the file into memory."""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def sha256_zip_entry(
    archive: zipfile.ZipFile, info: zipfile.ZipInfo, chunk_size: int = 1024 * 1024,
) -> tuple[str, int]:
    """Hash one ZIP member incrementally and let ZipExtFile verify its CRC."""
    digest = hashlib.sha256()
    size = 0
    with archive.open(info, "r") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def unsafe_zip_name(name: str) -> bool:
    """Reject paths that could escape or be interpreted differently by clients."""
    normalized = name.replace("\\", "/")
    path = Path(normalized)
    return (
        not normalized
        or "\\" in name
        or normalized in {".", ".."}
        or path.is_absolute()
        or ".." in path.parts
        or bool(path.parts and ":" in path.parts[0])
        or posixpath.normpath(normalized) != normalized
        or any(part in {"", "."} for part in path.parts)
    )
