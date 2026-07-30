"""
统一存储工厂模块。

根据 STORAGE_BACKEND 返回本地存储或 MinIO 存储实现。
"""

from functools import lru_cache

from app.core.platform_settings import platform_settings
from .local_storage import LocalStorage
from .minio_storage import MinioStorage


@lru_cache(maxsize=1)
def get_storage_client():
    if platform_settings.storage_backend == "minio":
        return MinioStorage()
    return LocalStorage()
