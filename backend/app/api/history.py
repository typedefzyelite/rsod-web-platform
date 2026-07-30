from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.services.history_service import HistoryService

router = APIRouter(prefix="/history", tags=["history"])


class BatchDeleteRequest(BaseModel):
    ids: list[str]


@router.get("")
def list_history(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    status: str | None = None,
    type: str | None = None,
    keyword: str | None = None,
):
    items, total = HistoryService.list_for_user(
        db,
        current_user.id,
        page=page,
        page_size=page_size,
        status=status,
        record_type=type,
        keyword=keyword,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.delete("/batch")
def batch_delete_history(
    body: BatchDeleteRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        ids = [UUID(i) for i in body.ids]
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="无效的记录 ID",
        ) from exc
    count = HistoryService.batch_delete(db, current_user.id, ids)
    return {"success": True, "message": f"已删除 {count} 条记录", "deleted": count}


@router.get("/{record_id}/download")
def download_history_record(
    record_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    record = HistoryService.get_by_id(db, current_user.id, record_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记录不存在")
    zip_path = HistoryService.build_download_zip(record)
    filename = (record.filename or "record").rsplit(".", 1)[0] + "_result.zip"
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        filename=filename,
    )


@router.get("/{record_id}")
def get_history_detail(
    record_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    record = HistoryService.get_by_id(db, current_user.id, record_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记录不存在")
    return HistoryService._to_item(record)


@router.delete("/{record_id}")
def delete_history_record(
    record_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    ok = HistoryService.delete_by_id(db, current_user.id, record_id)
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记录不存在")
    return {"success": True, "message": "删除成功"}
