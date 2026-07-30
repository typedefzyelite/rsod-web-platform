import os

from fastapi import APIRouter

from app.config import settings
from app.db.session import check_database_connection
from app.services.platform.dataset_service import build_openearthmap_dataset_item

router = APIRouter()


@router.get("/health")
def platform_health():
    db_ok = check_database_connection()
    dataset = build_openearthmap_dataset_item()
    weight_ok = os.path.isfile(settings.segformer_model_path) or os.path.isdir(
        settings.segformer_model_path
    )
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "disconnected",
        "redis": "pending",
        "minio": "pending",
        "dataset_ready": dataset.get("ready", False),
        "model_weight_ready": weight_ok,
        "segformer_model_path": settings.segformer_model_path,
    }
