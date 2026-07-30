from __future__ import annotations

"""
本地存储实现。

用于开发环境或未启用对象存储时的统一存储后端。
接口设计尽量与 MinIO 保持一致，便于通过工厂无缝切换。
"""

import mimetypes
import shutil
import tempfile
from pathlib import Path

from app.config import settings
from app.utils.file_utils import build_static_url


class LocalStorage:
    def __init__(self):
        self.static_root = Path(settings.static_dir).resolve()
        self.static_root.mkdir(parents=True, exist_ok=True)

    def _resolve_path(self, object_key: str) -> Path:
        normalized = object_key.strip("/\\").replace("\\", "/")
        if not normalized or ".." in Path(normalized).parts:
            raise ValueError("对象键不能为空或包含上级目录")
        path = (self.static_root / Path(normalized)).resolve()
        if path != self.static_root and self.static_root not in path.parents:
            raise ValueError("对象键超出本地存储根目录")
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def upload_bytes(
        self,
        content: bytes,
        object_key: str,
        content_type: str | None = None,
    ) -> str:
        path = self._resolve_path(object_key)
        path.write_bytes(content)
        return object_key

    def upload_file(
        self,
        local_path: str | Path,
        object_key: str,
        content_type: str | None = None,
    ) -> str:
        source = Path(local_path)
        target = self._resolve_path(object_key)
        with source.open("rb") as source_stream, target.open("wb") as target_stream:
            shutil.copyfileobj(source_stream, target_stream, length=1024 * 1024)
        return object_key

    def download_to_temp(self, object_key: str, suffix: str | None = None) -> Path:
        source = self._resolve_path(object_key)
        if not source.is_file():
            raise FileNotFoundError(f"本地存储对象不存在: {object_key}")

        temp = tempfile.NamedTemporaryFile(
            delete=False,
            suffix=suffix or source.suffix,
        )
        temp.close()
        temp_path = Path(temp.name)
        try:
            with source.open("rb") as source_stream, temp_path.open("wb") as target_stream:
                shutil.copyfileobj(source_stream, target_stream, length=1024 * 1024)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return temp_path

    def open_bytes(self, object_key: str) -> bytes:
        path = self._resolve_path(object_key)
        if not path.is_file():
            raise FileNotFoundError(f"本地存储对象不存在: {object_key}")
        return path.read_bytes()

    def delete(self, object_key: str) -> None:
        path = self._resolve_path(object_key)
        if path.exists() and path.is_file():
            path.unlink()

    def exists(self, object_key: str) -> bool:
        return self._resolve_path(object_key).is_file()

    def get_url(self, object_key: str) -> str:
        normalized = object_key.strip("/\\").replace("\\", "/")
        return build_static_url(*normalized.split("/"))

    def guess_content_type(self, object_key: str) -> str:
        content_type, _ = mimetypes.guess_type(object_key)
        return content_type or "application/octet-stream"
