import json
import logging
import os
import tempfile
import zipfile
from pathlib import Path
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import DetectionRecord
from app.models.schemas import DetectionResult
from app.storage.factory import get_storage_client
from app.utils.image_preview import (
    ensure_browser_image_url,
    is_tiff_object,
    preview_object_key,
)

logger = logging.getLogger(__name__)


class HistoryService:
    @staticmethod
    def create_from_detection(
        db: Session,
        user_id: UUID | None,
        result: DetectionResult,
        filename: str | None,
    ) -> DetectionRecord:
        class_stats = [
            item.model_dump() if hasattr(item, "model_dump") else dict(item)
            for item in (result.class_stats or [])
        ]
        record = DetectionRecord(
            user_id=user_id,
            type="single",
            status="completed",
            model_name=result.model_name,
            filename=filename,
            total_objects=result.total_objects,
            detection_time=result.detection_time,
            image_url=result.image_url,
            result_image_url=result.result_image_url,
            mask_image_url=result.mask_image_url,
            original_image_key=result.original_image_key,
            result_image_key=result.result_image_key,
            mask_image_key=result.mask_image_key,
            class_stats=class_stats,
            top_class_name=result.top_class_name,
            top_class_name_cn=result.top_class_name_cn,
            top_class_ratio=result.top_class_ratio,
            analysis_profile=result.analysis_profile,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    @staticmethod
    def list_for_user(
        db: Session,
        user_id: UUID,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        record_type: str | None = None,
        keyword: str | None = None,
    ) -> tuple[list[dict], int]:
        query = select(DetectionRecord).where(DetectionRecord.user_id == user_id)
        if status:
            query = query.where(DetectionRecord.status == status)
        if record_type:
            query = query.where(DetectionRecord.type == record_type)
        if keyword:
            query = query.where(DetectionRecord.filename.contains(keyword))

        count_q = select(func.count()).select_from(DetectionRecord).where(
            DetectionRecord.user_id == user_id
        )
        if status:
            count_q = count_q.where(DetectionRecord.status == status)
        if record_type:
            count_q = count_q.where(DetectionRecord.type == record_type)
        if keyword:
            count_q = count_q.where(DetectionRecord.filename.contains(keyword))
        total = db.scalar(count_q) or 0
        rows = db.scalars(
            query.order_by(desc(DetectionRecord.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return [HistoryService._to_item(r) for r in rows], total

    @staticmethod
    def get_by_id(db: Session, user_id: UUID, record_id: UUID) -> DetectionRecord | None:
        record = db.get(DetectionRecord, record_id)
        if record is None or record.user_id != user_id:
            return None
        return record

    @staticmethod
    def _delete_storage_object(object_key: str | None) -> None:
        if not object_key:
            return
        storage = get_storage_client()
        storage.delete(object_key)

    @staticmethod
    def _delete_original_preview(object_key: str | None) -> None:
        if not object_key or not is_tiff_object(object_key):
            return
        get_storage_client().delete(preview_object_key(object_key))

    @staticmethod
    def _cleanup_storage_keys(keys: list[str | None]) -> list[str]:
        failed: list[str] = []
        storage = get_storage_client()
        for object_key in dict.fromkeys(value for value in keys if value):
            try:
                storage.delete(object_key)
            except Exception:
                failed.append(object_key)
                logger.warning("History object cleanup deferred for %s", object_key, exc_info=True)
        return failed

    @staticmethod
    def _browser_image_url(record: DetectionRecord) -> str | None:
        if not record.original_image_key:
            return record.image_url
        storage = get_storage_client()
        return ensure_browser_image_url(storage, record.original_image_key)

    @staticmethod
    def delete_by_id(db: Session, user_id: UUID, record_id: UUID) -> bool:
        record = HistoryService.get_by_id(db, user_id, record_id)
        if record is None:
            return False
        keys = [record.original_image_key, record.result_image_key, record.mask_image_key]
        if record.original_image_key and is_tiff_object(record.original_image_key):
            keys.append(preview_object_key(record.original_image_key))
        db.delete(record)
        db.commit()
        HistoryService._cleanup_storage_keys(keys)
        return True

    @staticmethod
    def batch_delete(db: Session, user_id: UUID, ids: list[UUID]) -> int:
        rows = db.scalars(
            select(DetectionRecord).where(
                DetectionRecord.user_id == user_id,
                DetectionRecord.id.in_(ids),
            )
        ).all()
        count = len(rows)
        keys: list[str | None] = []
        for row in rows:
            keys.extend([row.original_image_key, row.result_image_key, row.mask_image_key])
            if row.original_image_key and is_tiff_object(row.original_image_key):
                keys.append(preview_object_key(row.original_image_key))
            db.delete(row)
        db.commit()
        HistoryService._cleanup_storage_keys(keys)
        return count

    @staticmethod
    def resolve_static_file(url: str | None) -> Path | None:
        if not url:
            return None
        if url.startswith("/static/"):
            rel = url.removeprefix("/static/").replace("/", os.sep)
            path = Path(settings.static_dir) / rel
            return path if path.is_file() else None
        return None

    @staticmethod
    def resolve_download_source(object_key: str | None, url: str | None) -> Path | None:
        if object_key:
            storage = get_storage_client()
            if storage.exists(object_key):
                suffix = Path(object_key).suffix
                return storage.download_to_temp(object_key, suffix=suffix)
        return HistoryService.resolve_static_file(url)

    @staticmethod
    def build_download_zip(record: DetectionRecord) -> Path:
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
        tmp.close()
        zip_path = Path(tmp.name)
        meta = {
            "id": str(record.id),
            "filename": record.filename,
            "model_name": record.model_name,
            "class_stats": record.class_stats,
            "analysis_profile": record.analysis_profile,
            "created_at": record.created_at.isoformat() if record.created_at else None,
            "original_image_key": record.original_image_key,
            "result_image_key": record.result_image_key,
            "mask_image_key": record.mask_image_key,
        }
        temp_files: list[Path] = []
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "record.json",
                json.dumps(meta, ensure_ascii=False, indent=2),
            )
            for label, object_key, url in (
                ("original", record.original_image_key, record.image_url),
                ("result", record.result_image_key, record.result_image_url),
                ("mask", record.mask_image_key, record.mask_image_url),
            ):
                file_path = HistoryService.resolve_download_source(object_key, url)
                if file_path:
                    temp_files.append(file_path)
                    zf.write(file_path, arcname=f"{label}{file_path.suffix}")
        for path in temp_files:
            try:
                if path.exists() and path.is_file():
                    path.unlink()
            except Exception:
                pass
        return zip_path

    @staticmethod
    def _to_item(record: DetectionRecord) -> dict:
        browser_image_url = HistoryService._browser_image_url(record)
        return {
            "id": str(record.id),
            "filename": record.filename or "unknown",
            "type": record.type,
            "status": record.status,
            "image": browser_image_url,
            "image_url": browser_image_url,
            "result_image": record.result_image_url,
            "result_image_url": record.result_image_url,
            "mask_image": record.mask_image_url,
            "mask_image_url": record.mask_image_url,
            "original_image_key": record.original_image_key,
            "result_image_key": record.result_image_key,
            "mask_image_key": record.mask_image_key,
            "detection_time": record.detection_time,
            "model_name": record.model_name,
            "class_stats": record.class_stats or [],
            "top_class_name": record.top_class_name,
            "top_class_name_cn": record.top_class_name_cn,
            "top_class_ratio": record.top_class_ratio,
            "analysis_profile": record.analysis_profile,
            "created_at": record.created_at.isoformat() if record.created_at else None,
        }
