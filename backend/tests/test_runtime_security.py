import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.config import _load_or_create_secret


def test_generated_runtime_secret_is_persistent_and_private(tmp_path: Path):
    secret_path = tmp_path / "runtime" / "jwt_secret"
    first = _load_or_create_secret(secret_path)
    second = _load_or_create_secret(secret_path)
    assert first == second
    assert len(first) >= 64
    assert stat.S_IMODE(secret_path.stat().st_mode) == 0o600


def test_concurrent_secret_initialization_has_one_value(tmp_path: Path):
    secret_path = tmp_path / "runtime" / "jwt_secret"
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(lambda _: _load_or_create_secret(secret_path), range(32)))
    assert len(set(values)) == 1
