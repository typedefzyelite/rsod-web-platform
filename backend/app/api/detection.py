"""土地利用分析相关接口。

该模块承担前端“分析页”的后端入口职责，包含：
- 模型列表查询；
- 分析历史兼容查询；
- 历史详情查询；
- 目标类别列表查询；
- 单图语义分割分析上传与执行。
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_current_user_optional
from app.db.models import User
from app.db.session import get_db
from app.models.schemas import (
    SingleDetectionResponse,
    TargetListResponse,
)
from app.services.detection_service import detection_service
from app.services.history_service import HistoryService
from app.services.model_catalog import list_available_models
from app.services.target_service import load_target_list
from app.storage.factory import get_storage_client
from app.utils.file_utils import ensure_directories, save_upload_to_storage
from app.utils.image_preview import is_tiff_object, preview_object_key

router = APIRouter(prefix="/detection", tags=["detection"])

# 分析接口依赖上传目录与结果目录存在，因此在模块加载时提前兜底创建。
ensure_directories()


@router.get("/models/list")
def get_model_list():
    """返回前端可选模型列表及默认模型标识。"""
    models = list_available_models()
    default = next((m["id"] for m in models if m.get("available")), None)
    if default is None and models:
        default = models[0]["id"]
    return {
        "success": True,
        "message": "获取成功",
        "data": models,
        "default_model": default or "segformer-ucmerced-v1",
    }


@router.get("/history")
def get_detection_history(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
):
    """兼容旧前端路径，与 GET /api/history 一致。"""
    items, total = HistoryService.list_for_user(
        db,
        current_user.id,
        page=page,
        page_size=page_size,
    )
    return {
        "success": True,
        "message": "获取成功",
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/detail/{record_id}")
def get_detection_detail(
    record_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """查询单条分析记录详情，供历史详情或报告页回显使用。"""
    record = HistoryService.get_by_id(db, current_user.id, record_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记录不存在")
    return {
        "success": True,
        "message": "获取成功",
        "data": HistoryService._to_item(record),
    }


@router.get("/targets/list", response_model=TargetListResponse)
async def get_target_list():
    """返回前端展示用的地类目标列表。"""
    targets = load_target_list()
    return TargetListResponse(
        success=True,
        message="获取成功",
        data=targets,
    )


@router.post("/single", response_model=SingleDetectionResponse)
async def detect_single_image(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_current_user_optional)],
    file: UploadFile = File(...),
    model_name: str = Form("segformer-ucmerced-v1"),
):
    """执行单图土地利用分析主流程。

    处理顺序：
    1. 将前端上传文件保存到当前存储后端；
    2. 调用 `DetectionService` 执行 SegFormer 推理；
    3. 若用户已登录，则将结果写入历史记录；
    4. 将分析结果包装为统一响应模型返回给前端。
    """
    image_object_key = None
    result = None
    try:
        image_object_key, _ = await save_upload_to_storage(file, max_bytes=200 * 1024 * 1024)

        result = detection_service.detect_single_image(
            image_object_key=image_object_key,
            original_filename=file.filename,
            model_name=model_name,
        )

        # 先完成响应模型校验，再提交历史记录；提交后只执行无异常的 return，
        # 避免极端情况下数据库已引用文件而异常清理又删除了文件。
        response = SingleDetectionResponse(
            success=True,
            message="土地利用分析成功",
            data=result,
        )

        # 游客模式允许直接体验分析；登录用户则额外写入历史，便于后续查询和下载。
        if current_user is not None:
            HistoryService.create_from_detection(
                db,
                current_user.id,
                result,
                filename=file.filename,
            )

        return response
    except Exception as exc:
        db.rollback()
        storage = get_storage_client()
        cleanup_keys = [image_object_key]
        if image_object_key and is_tiff_object(image_object_key):
            cleanup_keys.append(preview_object_key(image_object_key))
        if result is not None:
            cleanup_keys.extend([result.result_image_key, result.mask_image_key])
        for object_key in cleanup_keys:
            if object_key:
                try:
                    storage.delete(object_key)
                except Exception:
                    pass
        if isinstance(exc, ValueError) and "上传文件超过" in str(exc):
            raise HTTPException(status_code=413, detail="上传影像超过 200MB 限制") from exc
        if isinstance(exc, RuntimeError):
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"分析失败: {str(exc)}") from exc
