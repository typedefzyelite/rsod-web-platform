"""平台推理历史：聚合 detection_records。"""
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.db.models import DetectionRecord


def list_inference_history(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict], int]:
    total = db.scalar(select(func.count()).select_from(DetectionRecord)) or 0
    rows = db.scalars(
        select(DetectionRecord)
        .order_by(desc(DetectionRecord.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [
        {
            "task_id": str(row.id),
            "status": row.status,
            "model_name": row.model_name,
            "input_uri": row.image_url,
            "output_uri": row.result_image_url,
            "mask_uri": row.mask_image_url,
            "top_class_name": row.top_class_name,
            "top_class_name_cn": row.top_class_name_cn,
            "detection_time": row.detection_time,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
    return items, total
