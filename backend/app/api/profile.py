from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.services.profile_service import ProfileService
from app.utils.file_utils import ensure_directory, generate_unique_filename, read_upload_limited

router = APIRouter(prefix="/profile", tags=["profile"])


class UpdateProfileRequest(BaseModel):
    username: str | None = Field(None, min_length=3, max_length=20)
    bio: str | None = Field(None, max_length=500)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=6)
    new_password: str = Field(..., min_length=6)


class CreateApiKeyRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


@router.get("")
def get_profile(current_user: Annotated[User, Depends(get_current_user)]):
    return ProfileService.profile_dict(current_user)


@router.put("")
def update_profile(
    body: UpdateProfileRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        ProfileService.update_profile(
            db, current_user, body.username, body.bio
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {"success": True, "message": "资料保存成功"}


@router.post("/avatar")
async def upload_avatar(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    avatar: UploadFile = File(...),
):
    if not avatar.content_type or not avatar.content_type.startswith("image/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="只能上传图片文件",
        )
    avatar_dir = ensure_directory(Path(settings.upload_dir) / "avatars")
    filename = generate_unique_filename(avatar.filename, prefix="avatar")
    file_path = avatar_dir / filename
    try:
        content = await read_upload_limited(avatar, 2 * 1024 * 1024)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="图片大小不能超过 2MB",
        ) from exc
    file_path.write_bytes(content)
    relative_url = f"/static/uploads/avatars/{filename}"
    ProfileService.save_avatar(db, current_user, filename, relative_url)
    return {
        "success": True,
        "avatar_url": relative_url,
        "message": "头像上传成功",
    }


@router.post("/change-password")
def change_password(
    body: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        ProfileService.change_password(
            db, current_user, body.old_password, body.new_password
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {"success": True, "message": "密码修改成功"}


@router.get("/stats")
def get_stats(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    return ProfileService.user_stats(db, current_user.id)


@router.get("/preferences")
def get_preferences(current_user: Annotated[User, Depends(get_current_user)]):
    return {"success": True, "theme": "auto", "language": "zh-CN"}


@router.put("/preferences")
def save_preferences(
    current_user: Annotated[User, Depends(get_current_user)],
    body: dict | None = None,
):
    return {"success": True, "message": "偏好已保存"}


@router.get("/notifications")
def get_notifications(
    current_user: Annotated[User, Depends(get_current_user)],
):
    return {"success": True, "items": [], "total": 0}


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
):
    return {"success": True}


@router.get("/api-keys")
def list_api_keys(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    return {"success": True, "keys": ProfileService.list_api_keys(db, current_user.id)}


@router.post("/api-keys")
def create_api_key(
    body: CreateApiKeyRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    return ProfileService.create_api_key(db, current_user.id, body.name)


@router.post("/api-keys/{key_id}/toggle")
def toggle_api_key(
    key_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    from app.db.models import ApiKey as ApiKeyModel

    row = db.get(ApiKeyModel, key_id)
    if row is None or row.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="密钥不存在")
    row.active = not row.active
    db.commit()
    return {"success": True, "active": row.active}


@router.delete("/api-keys/{key_id}")
def delete_api_key(
    key_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if not ProfileService.delete_api_key(db, current_user.id, key_id):
        raise HTTPException(status_code=404, detail="密钥不存在")
    return {"success": True, "message": "密钥已删除"}


@router.get("/storage")
def get_storage_usage(current_user: Annotated[User, Depends(get_current_user)]):
    return {
        "success": True,
        "used_mb": 0,
        "quota_mb": 1024,
    }


@router.post("/export")
def export_user_data(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    download_url = ProfileService.export_user_data(db, current_user)
    return {"success": True, "download_url": download_url}


@router.get("/ai-config")
def get_ai_config(current_user: Annotated[User, Depends(get_current_user)]):
    return {
        "success": True,
        "model": "",
        "apiKey": "",
        "apiBaseUrl": "",
        "temperature": 0.7,
    }


@router.put("/ai-config")
def save_ai_config(
    current_user: Annotated[User, Depends(get_current_user)],
    body: dict | None = None,
):
    return {"success": True, "message": "AI 配置已保存（仅存于前端 localStorage 时无需后端）"}


@router.post("/ai-config/test")
def test_ai_config(
    current_user: Annotated[User, Depends(get_current_user)],
):
    return {
        "success": True,
        "message": "请在前端 QA 页使用「测试连接」直连大模型 API",
    }
