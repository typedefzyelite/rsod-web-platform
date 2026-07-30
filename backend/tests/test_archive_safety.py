import hashlib
import io
import zipfile
from pathlib import Path

from app.utils.archive_utils import sha256_file, sha256_zip_entry, unsafe_zip_name


def test_archive_path_validation_handles_cross_platform_paths():
    assert unsafe_zip_name("../secret.txt")
    assert unsafe_zip_name("objects\\secret.txt")
    assert unsafe_zip_name("C:/secret.txt")
    assert unsafe_zip_name("/absolute/secret.txt")
    assert unsafe_zip_name("objects//secret.txt")
    assert unsafe_zip_name("objects/./secret.txt")
    assert not unsafe_zip_name("objects/case_1/evidence.bin")


def test_file_and_zip_hashing_are_incremental_and_exact(tmp_path: Path):
    payload = (b"landscope-archive-check" * 100_000) + b"tail"
    source = tmp_path / "evidence.bin"
    source.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()
    assert sha256_file(source, chunk_size=997) == (expected, len(payload))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(source, "objects/evidence.bin")
    buffer.seek(0)
    with zipfile.ZipFile(buffer) as archive:
        info = archive.getinfo("objects/evidence.bin")
        assert sha256_zip_entry(archive, info, chunk_size=991) == (expected, len(payload))
