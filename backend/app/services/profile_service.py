import hashlib
import json
import secrets
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password, verify_password
from app.db.models import ApiKey, DetectionRecord, User


class ProfileService:
    @staticmethod
    def profile_dict(user: User) -> dict:
        role_label = user.role
        if user.role == "user":
            role_label = "普通用户"
        elif user.role == "guest":
            role_label = "游客"
        return {
            "success": True,
            "username": user.username,
            "email": user.email,
            "bio": user.bio or "",
            "avatar": user.avatar_url or "",
            "role": role_label,
            "last_login": (
                user.updated_at.isoformat() if user.updated_at else None
            ),
        }

    @staticmethod
    def update_profile(
        db: Session, user: User, username: str | None, bio: str | None
    ) -> User:
        if username and username != user.username:
            exists = db.scalar(
                select(User).where(
                    User.username == username, User.id != user.id
                )
            )
            if exists:
                raise ValueError("用户名已被占用")
            user.username = username
        if bio is not None:
            user.bio = bio
        user.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(user)
        return user

    @staticmethod
    def change_password(
        db: Session, user: User, old_password: str, new_password: str
    ) -> None:
        if not verify_password(old_password, user.password_hash):
            raise ValueError("当前密码不正确")
        user.password_hash = hash_password(new_password)
        user.updated_at = datetime.now(timezone.utc)
        db.commit()

    @staticmethod
    def save_avatar(db: Session, user: User, filename: str, relative_url: str) -> str:
        user.avatar_url = relative_url
        user.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(user)
        return relative_url

    @staticmethod
    def list_api_keys(db: Session, user_id: uuid.UUID) -> list[dict]:
        rows = db.scalars(
            select(ApiKey)
            .where(ApiKey.user_id == user_id)
            .order_by(ApiKey.created_at.desc())
        ).all()
        return [
            {
                "id": str(row.id),
                "name": row.name,
                "key": f"{row.key_prefix}***",
                "active": row.active,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]

    @staticmethod
    def create_api_key(db: Session, user_id: uuid.UUID, name: str) -> dict:
        raw_key = f"sk-{secrets.token_urlsafe(24)}"
        row = ApiKey(
            user_id=user_id,
            name=name,
            key_hash=hashlib.sha256(raw_key.encode()).hexdigest(),
            key_prefix=raw_key[:12],
            active=True,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        key_obj = {
            "id": str(row.id),
            "name": row.name,
            "key": raw_key,
            "active": row.active,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        return {"success": True, "key": key_obj}

    @staticmethod
    def delete_api_key(db: Session, user_id: uuid.UUID, key_id: uuid.UUID) -> bool:
        row = db.get(ApiKey, key_id)
        if row is None or row.user_id != user_id:
            return False
        db.delete(row)
        db.commit()
        return True

    @staticmethod
    def user_stats(db: Session, user_id: uuid.UUID) -> dict:
        total = db.scalar(
            select(func.count())
            .select_from(DetectionRecord)
            .where(DetectionRecord.user_id == user_id)
        ) or 0
        return {
            "success": True,
            "total_detections": total,
            "total_qa": 0,
        }

    @staticmethod
    def export_user_data(db: Session, user: User) -> str:
        records = db.scalars(
            select(DetectionRecord)
            .where(DetectionRecord.user_id == user.id)
            .order_by(DetectionRecord.created_at.desc())
        ).all()
        payload = {
            "user": ProfileService.profile_dict(user),
            "detection_records": [
                {
                    "id": str(r.id),
                    "filename": r.filename,
                    "status": r.status,
                    "model_name": r.model_name,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "class_stats": r.class_stats,
                }
                for r in records
            ],
            "exported_at": datetime.now(timezone.utc).isoformat(),
        }
        export_dir = Path(settings.static_dir) / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)
        json_path = export_dir / f"user_{user.id.hex}_export.json"
        zip_path = export_dir / f"user_{user.id.hex}_export.zip"
        json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(json_path, arcname="user_data_export.json")
        json_path.unlink(missing_ok=True)
        return f"/static/exports/{zip_path.name}"
