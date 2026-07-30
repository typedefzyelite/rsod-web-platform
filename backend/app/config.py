import os
import secrets
import time
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.utils.paths import Paths


def _resolve_backend_path(path_value: str) -> str:
    """将配置中的路径统一解析为基于 backend 根目录的绝对路径。"""
    return str(Paths.resolve_under_root(path_value))


ROOT_ENV_FILE = Paths.project_root() / ".env"
INSECURE_JWT_DEFAULTS = {
    "change-me-in-production-land-use-platform",
    "change-this-before-public-deployment",
}


def _load_or_create_secret(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    except FileNotFoundError:
        pass
    value = secrets.token_urlsafe(64)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        for _ in range(50):
            value = path.read_text(encoding="utf-8").strip()
            if value:
                return value
            time.sleep(0.01)
        raise RuntimeError(f"密钥文件为空或并发初始化未完成: {path}")
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    return value


class Settings(BaseSettings):
    """应用统一配置，融合基础应用配置与后端扩展配置"""

    # 应用基本信息
    app_name: str = Field(
        default="Land Use Classification System",
        validation_alias=AliasChoices("APP_NAME", "app_name"),
    )
    app_version: str = Field(
        default="1.0.0",
        validation_alias=AliasChoices("APP_VERSION", "app_version"),
    )
    debug: bool = Field(
        default=True,
        validation_alias=AliasChoices("DEBUG", "debug"),
    )
    app_env: str = Field(
        default="development",
        validation_alias=AliasChoices("APP_ENV", "app_env"),
    )

    # 服务监听配置
    host: str = Field(
        default="0.0.0.0",
        validation_alias=AliasChoices("HOST", "BACKEND_HOST", "host"),
    )
    port: int = Field(
        default=8000,
        validation_alias=AliasChoices("PORT", "BACKEND_PORT", "port"),
    )

    # 静态与结果目录
    static_dir: str = Field(
        default="backend/static",
        validation_alias=AliasChoices("STATIC_DIR", "static_dir"),
    )
    upload_dir: str = Field(
        default="backend/static/uploads",
        validation_alias=AliasChoices("UPLOAD_DIR", "upload_dir"),
    )
    result_dir: str = Field(
        default="backend/static/results",
        validation_alias=AliasChoices("RESULT_DIR", "result_dir"),
    )

    # SegFormer 模型配置
    segformer_model_path: str = Field(
        default="backend/models/segformer/finetuned/segformer_ucmerced_20260522_142858/best_model.pth",
        validation_alias=AliasChoices("SEGFORMER_MODEL_PATH", "segformer_model_path"),
    )
    segformer_metadata_dir: str = Field(
        default="backend/data/processed/ucmerced_seg/metadata",
        validation_alias=AliasChoices("SEGFORMER_METADATA_DIR", "segformer_metadata_dir"),
    )
    segformer_experiment_record_path: str = Field(
        default="backend/models/segformer/finetuned/segformer_ucmerced_20260522_142858/experiment_record.json",
        validation_alias=AliasChoices(
            "SEGFORMER_EXPERIMENT_RECORD_PATH",
            "segformer_experiment_record_path",
        ),
    )
    segformer_device: str = Field(
        default="auto",
        validation_alias=AliasChoices("SEGFORMER_DEVICE", "segformer_device"),
    )
    segformer_image_size: int = Field(
        default=256,
        validation_alias=AliasChoices("SEGFORMER_IMAGE_SIZE", "segformer_image_size"),
    )
    segformer_overlay_alpha: float = Field(
        default=0.45,
        validation_alias=AliasChoices(
            "SEGFORMER_OVERLAY_ALPHA",
            "segformer_overlay_alpha",
        ),
    )
    segformer_use_transformers: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "SEGFORMER_USE_TRANSFORMERS",
            "segformer_use_transformers",
        ),
    )
    segformer_tta: bool = Field(
        default=False,
        validation_alias=AliasChoices("SEGFORMER_TTA", "segformer_tta"),
    )
    region_kmeans_clusters: int = Field(
        default=10,
        validation_alias=AliasChoices("REGION_KMEANS_CLUSTERS", "region_kmeans_clusters"),
    )
    region_min_area: int = Field(
        default=1024,
        validation_alias=AliasChoices("REGION_MIN_AREA", "region_min_area"),
    )
    region_spatial_weight: float = Field(
        default=0.35,
        validation_alias=AliasChoices("REGION_SPATIAL_WEIGHT", "region_spatial_weight"),
    )
    region_refine_with_full_mask: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "REGION_REFINE_WITH_FULL_MASK",
            "region_refine_with_full_mask",
        ),
    )

    # 兼容保留项：历史检测阈值配置
    confidence_threshold: float = Field(
        default=0.5,
        validation_alias=AliasChoices("CONFIDENCE_THRESHOLD", "confidence_threshold"),
    )
    iou_threshold: float = Field(
        default=0.45,
        validation_alias=AliasChoices("IOU_THRESHOLD", "iou_threshold"),
    )

    # PostgreSQL 配置
    db_host: str = Field(
        default="localhost",
        validation_alias=AliasChoices("DB_HOST", "db_host"),
    )
    db_port: int = Field(
        default=5432,
        validation_alias=AliasChoices("DB_PORT", "db_port"),
    )
    db_user: str = Field(
        default="land_user",
        validation_alias=AliasChoices("DB_USER", "db_user"),
    )
    db_password: str = Field(
        default="land_password",
        validation_alias=AliasChoices("DB_PASSWORD", "db_password"),
    )
    db_name: str = Field(
        default="land_db",
        validation_alias=AliasChoices("DB_NAME", "db_name"),
    )
    database_url: str | None = Field(
        default="sqlite:///./landuse_app.db",
        validation_alias=AliasChoices("DATABASE_URL", "database_url"),
    )

    # JWT 认证
    jwt_secret_key: str = Field(
        default="change-me-in-production-land-use-platform",
        validation_alias=AliasChoices("JWT_SECRET_KEY", "jwt_secret_key"),
    )
    jwt_algorithm: str = Field(
        default="HS256",
        validation_alias=AliasChoices("JWT_ALGORITHM", "jwt_algorithm"),
    )
    jwt_secret_file: str | None = Field(
        default=None,
        validation_alias=AliasChoices("JWT_SECRET_FILE", "jwt_secret_file"),
    )
    access_token_expire_minutes: int = Field(
        default=60 * 24,
        validation_alias=AliasChoices(
            "ACCESS_TOKEN_EXPIRE_MINUTES",
            "access_token_expire_minutes",
        ),
    )

    # Redis 配置
    redis_host: str = Field(
        default="localhost",
        validation_alias=AliasChoices("REDIS_HOST", "redis_host"),
    )
    redis_port: int = Field(
        default=6379,
        validation_alias=AliasChoices("REDIS_PORT", "redis_port"),
    )
    redis_password: str = Field(
        default="",
        validation_alias=AliasChoices("REDIS_PASSWORD", "redis_password"),
    )

    # MinIO 配置
    minio_endpoint: str = Field(
        default="localhost:9000",
        validation_alias=AliasChoices("MINIO_ENDPOINT", "minio_endpoint"),
    )
    minio_access_key: str = Field(
        default="minioadmin",
        validation_alias=AliasChoices("MINIO_ACCESS_KEY", "minio_access_key"),
    )
    minio_secret_key: str = Field(
        default="minioadmin",
        validation_alias=AliasChoices("MINIO_SECRET_KEY", "minio_secret_key"),
    )
    minio_bucket: str = Field(
        default="land-use-bucket",
        validation_alias=AliasChoices("MINIO_BUCKET", "minio_bucket"),
    )
    minio_secure: bool = Field(
        default=False,
        validation_alias=AliasChoices("MINIO_SECURE", "minio_secure"),
    )
    minio_public_base_url: str = Field(
        default="",
        validation_alias=AliasChoices("MINIO_PUBLIC_BASE_URL", "minio_public_base_url"),
    )
    minio_auto_create_bucket: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "MINIO_AUTO_CREATE_BUCKET",
            "minio_auto_create_bucket",
        ),
    )

    # 统一存储 / 平台扩展配置
    storage_backend: str = Field(
        default="local",
        validation_alias=AliasChoices("STORAGE_BACKEND", "storage_backend"),
    )
    shared_storage_root: str = Field(
        default="static",
        validation_alias=AliasChoices("SHARED_STORAGE_ROOT", "shared_storage_root"),
    )
    active_model_alias: str = Field(
        default="current-production",
        validation_alias=AliasChoices("ACTIVE_MODEL_ALIAS", "active_model_alias"),
    )

    # CORS 配置
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        validation_alias=AliasChoices("CORS_ORIGINS", "cors_origins"),
    )

    model_config = SettingsConfigDict(
        env_file=str(ROOT_ENV_FILE) if Path(ROOT_ENV_FILE).exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    def model_post_init(self, __context) -> None:
        self.static_dir = _resolve_backend_path(self.static_dir)
        self.upload_dir = _resolve_backend_path(self.upload_dir)
        self.result_dir = _resolve_backend_path(self.result_dir)
        self.segformer_model_path = _resolve_backend_path(self.segformer_model_path)
        self.segformer_metadata_dir = _resolve_backend_path(self.segformer_metadata_dir)
        self.segformer_experiment_record_path = _resolve_backend_path(
            self.segformer_experiment_record_path
        )
        if self.app_env.strip().lower() == "production" and self.jwt_secret_key in INSECURE_JWT_DEFAULTS:
            if not self.jwt_secret_file:
                raise ValueError("生产环境必须配置 JWT_SECRET_KEY 或 JWT_SECRET_FILE")
            self.jwt_secret_key = _load_or_create_secret(Path(self.jwt_secret_file))

    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return (
            f"postgresql+psycopg2://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


def get_settings() -> Settings:
    return Settings()


settings = get_settings()
