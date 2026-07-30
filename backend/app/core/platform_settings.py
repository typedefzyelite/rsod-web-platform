"""
预留平台配置模块。

当前项目主运行链路（前端页面、后端 API、现有 Docker 容器）已逐步接入本模块，
用于统一管理对象存储、训练平台与统一存储抽象的配置入口。
"""

import os

from app.config import settings as app_settings


class PlatformSettings:
    """
    平台级配置类，最小侵入式设计，不污染现有 config.py
    """

    def __init__(self):
        self.app_env = os.getenv("APP_ENV", "development")
        self.database_url = app_settings.resolved_database_url()
        self.redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")

        self.minio_endpoint = os.getenv("MINIO_ENDPOINT", app_settings.minio_endpoint)
        self.minio_access_key = os.getenv(
            "MINIO_ACCESS_KEY",
            app_settings.minio_access_key,
        )
        self.minio_secret_key = os.getenv(
            "MINIO_SECRET_KEY",
            app_settings.minio_secret_key,
        )
        self.minio_bucket = os.getenv("MINIO_BUCKET", app_settings.minio_bucket)
        self.minio_secure = (
            os.getenv("MINIO_SECURE", str(app_settings.minio_secure)).lower() == "true"
        )

        # 这些配置项在 app_settings 中暂未建模，因此这里显式兼容 .env / 环境变量
        self.minio_public_base_url = (
            os.getenv("MINIO_PUBLIC_BASE_URL")
            or getattr(app_settings, "minio_public_base_url", "")
            or ""
        ).strip()
        self.minio_auto_create_bucket = (
            str(
                os.getenv(
                    "MINIO_AUTO_CREATE_BUCKET",
                    getattr(app_settings, "minio_auto_create_bucket", "true"),
                )
            ).lower()
            == "true"
        )

        # 关键修复：
        # STORAGE_BACKEND / SHARED_STORAGE_ROOT / ACTIVE_MODEL_ALIAS 之前只读 os.getenv，
        # 而 .env 是由 app.config.Settings 读取，不会自动注入 os.environ，
        # 导致即使 .env 写了 STORAGE_BACKEND=minio，运行时仍退回 local。
        self.storage_backend = (
            os.getenv("STORAGE_BACKEND")
            or getattr(app_settings, "storage_backend", "local")
            or "local"
        ).strip().lower()
        self.shared_storage_root = (
            os.getenv("SHARED_STORAGE_ROOT")
            or getattr(app_settings, "shared_storage_root", "static")
            or "static"
        )
        self.active_model_alias = (
            os.getenv("ACTIVE_MODEL_ALIAS")
            or getattr(app_settings, "active_model_alias", "current-production")
            or "current-production"
        )


# 实例化一个全局可用的配置对象
platform_settings = PlatformSettings()
