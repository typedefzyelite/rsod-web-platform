from __future__ import annotations

import mimetypes
import tempfile
import uuid
from pathlib import Path
from typing import Iterable

from fastapi import UploadFile

from app.config import settings
from app.storage.path_builder import PathBuilder
from app.utils.paths import Paths


STATIC_ROOT_NAME = "static"
UPLOAD_SUBDIR = "uploads"
RESULT_SUBDIR = "results"
HEATMAP_SUBDIR = "heatmaps"


def ensure_directories() -> None:
    """确保当前项目运行所需的静态相关目录存在。"""
    directories = [
        Path(settings.static_dir),
        Path(settings.upload_dir),
        Path(settings.result_dir),
        Paths.heatmaps(),
    ]
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)


def ensure_directory(path: str | Path) -> Path:
    """确保指定目录存在，并返回 Path 对象。"""
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def generate_unique_filename(original_filename: str | None = None, prefix: str = "") -> str:
    """根据原始文件名生成唯一文件名，保留扩展名。"""
    suffix = Path(original_filename).suffix if original_filename else ""
    unique_name = uuid.uuid4().hex
    if prefix:
        return f"{prefix}_{unique_name}{suffix}"
    return f"{unique_name}{suffix}"


def guess_content_type(filename: str | None) -> str:
    content_type, _ = mimetypes.guess_type(filename or "")
    return content_type or "application/octet-stream"


async def save_upload_file(file: UploadFile, upload_dir: str | Path) -> str:
    """
    保存上传文件到本地目录并返回生成后的文件名。

    当前保留给纯本地路径流程兼容使用。
    """
    target_dir = ensure_directory(upload_dir)
    filename = generate_unique_filename(file.filename)
    file_path = target_dir / filename

    with file_path.open("wb") as target:
        while chunk := await file.read(1024 * 1024):
            target.write(chunk)

    return filename


async def read_upload_limited(
    file: UploadFile, max_bytes: int, *, chunk_size: int = 1024 * 1024,
) -> bytes:
    """Read a bounded small upload even when Content-Length is unavailable."""
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(chunk_size):
        size += len(chunk)
        if size > max_bytes:
            raise ValueError(f"上传文件超过 {max_bytes} 字节限制")
        chunks.append(chunk)
    return b"".join(chunks)


async def save_upload_to_storage(
    file: UploadFile, *, max_bytes: int | None = None, chunk_size: int = 1024 * 1024,
) -> tuple[str, str]:
    """
    将上传文件保存到当前启用的统一存储后端。

    返回:
        (object_key, accessible_url)
    """
    from app.storage.factory import get_storage_client

    storage = get_storage_client()
    object_key = PathBuilder.build_upload_object_key(file.filename)
    temporary = tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename or "").suffix)
    temporary_path = Path(temporary.name)
    size = 0
    upload_attempted = False
    try:
        with temporary:
            while chunk := await file.read(chunk_size):
                size += len(chunk)
                if max_bytes is not None and size > max_bytes:
                    raise ValueError(f"上传文件超过 {max_bytes} 字节限制")
                temporary.write(chunk)
        upload_attempted = True
        storage.upload_file(
            temporary_path,
            object_key,
            content_type=file.content_type or guess_content_type(file.filename),
        )
        url = storage.get_url(object_key)
    except Exception:
        if upload_attempted:
            try:
                storage.delete(object_key)
            except Exception:
                pass
        raise
    finally:
        temporary_path.unlink(missing_ok=True)
    return object_key, url


def save_bytes_file(content: bytes, filename: str, target_dir: str | Path) -> Path:
    """
    保存二进制内容到目标目录并返回完整路径。

    预留给后续功能：
    - 视频抽帧结果
    - 热力图导出
    - 模型中间结果缓存
    """
    directory = ensure_directory(target_dir)
    file_path = directory / filename
    with open(file_path, "wb") as f:
        f.write(content)
    return file_path


def upload_bytes_to_storage(
    content: bytes,
    object_key: str,
    content_type: str | None = None,
) -> tuple[str, str]:
    """将二进制内容保存到当前启用的统一存储后端。"""
    from app.storage.factory import get_storage_client

    storage = get_storage_client()
    storage.upload_bytes(content, object_key, content_type=content_type)
    return object_key, storage.get_url(object_key)


def build_static_url(*parts: str) -> str:
    """
    将静态资源相对路径拼接成前端可访问 URL。

    示例：
    build_static_url("uploads", "abc.jpg") -> /static/uploads/abc.jpg
    """
    cleaned_parts = [str(part).strip("/\\") for part in parts if str(part).strip("/\\")]
    if not cleaned_parts:
        return f"/{STATIC_ROOT_NAME}"
    return f"/{STATIC_ROOT_NAME}/" + "/".join(cleaned_parts)


def get_file_url(filename: str, base_path: str) -> str:
    """
    将项目中的静态文件目录表示转换为前端可访问 URL。

    兼容以下传参方式：
    - get_file_url("a.jpg", "static/uploads")
    - get_file_url("a.jpg", "uploads")
    - get_file_url("a.jpg", "/static/uploads")
    """
    normalized_base = base_path.replace("\\", "/").strip("/")

    if normalized_base == STATIC_ROOT_NAME:
        return build_static_url(filename)

    if normalized_base.startswith(f"{STATIC_ROOT_NAME}/"):
        normalized_base = normalized_base[len(f"{STATIC_ROOT_NAME}/") :]

    if normalized_base:
        return build_static_url(normalized_base, filename)

    return build_static_url(filename)


def get_upload_file_url(filename: str) -> str:
    """生成上传原图的访问 URL。"""
    return build_static_url(UPLOAD_SUBDIR, filename)


def get_result_file_url(filename: str) -> str:
    """生成检测结果图的访问 URL。"""
    return build_static_url(RESULT_SUBDIR, filename)


def get_heatmap_file_url(filename: str) -> str:
    """生成热力图结果的访问 URL。"""
    return build_static_url(HEATMAP_SUBDIR, filename)


def resolve_project_path(*parts: str) -> Path:
    """
    基于 backend 项目根目录解析路径。

    预留给后续功能：
    - 数据集文件定位
    - 结果文件归档
    - 历史记录文件管理
    """
    return Paths.root().joinpath(*parts)


def resolve_static_file_path(*parts: str) -> Path:
    """解析 static 目录下的文件系统路径。"""
    return ensure_directory(settings.static_dir).joinpath(*parts)


def resolve_upload_file_path(filename: str) -> Path:
    """解析上传原图在文件系统中的路径。"""
    return ensure_directory(settings.upload_dir) / filename


def resolve_result_file_path(filename: str) -> Path:
    """解析检测结果图在文件系统中的路径。"""
    return ensure_directory(settings.result_dir) / filename


def is_allowed_extension(filename: str, allowed_extensions: Iterable[str]) -> bool:
    """检查文件扩展名是否在允许范围内。"""
    suffix = Path(filename).suffix.lower()
    normalized_allowed = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in allowed_extensions}
    return suffix in normalized_allowed


def remove_file_if_exists(path: str | Path) -> bool:
    """
    删除文件（若存在）并返回是否实际删除。

    预留给后续功能：
    - 删除历史记录关联文件
    - 清理临时缓存
    - 覆盖式重新生成结果文件
    """
    file_path = Path(path)
    if file_path.exists() and file_path.is_file():
        file_path.unlink()
        return True
    return False
