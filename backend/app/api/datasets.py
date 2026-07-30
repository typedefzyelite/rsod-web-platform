from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.platform_schemas import DatasetCreateRequest
from app.services.platform import dataset_service

router = APIRouter()


@router.get("")
def list_datasets(db: Annotated[Session, Depends(get_db)]):
    items = dataset_service.list_datasets(db)
    return {"success": True, "items": items, "total": len(items)}


@router.get("/{dataset_id}")
def get_dataset(dataset_id: str, db: Annotated[Session, Depends(get_db)]):
    items = dataset_service.list_datasets(db)
    for item in items:
        if item.get("id") == dataset_id:
            return {"success": True, "data": item}
    raise HTTPException(status_code=404, detail="数据集不存在")


@router.post("")
def create_dataset(
    body: DatasetCreateRequest,
    db: Annotated[Session, Depends(get_db)],
):
    record = dataset_service.create_dataset(db, body.name, body.description)
    return {"success": True, "message": "数据集已登记", "data": record}
