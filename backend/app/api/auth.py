from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=128)


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


@router.post("/login")
def login(body: LoginRequest, db: Annotated[Session, Depends(get_db)]):
    try:
        user, token = AuthService.login(db, body.username, body.password)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    return {
        "success": True,
        "message": "登录成功",
        "token": token,
        "user": AuthService.user_to_dict(user),
    }


@router.post("/register")
def register(body: RegisterRequest, db: Annotated[Session, Depends(get_db)]):
    try:
        user = AuthService.register(
            db, body.username, body.email, body.password
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    return {
        "success": True,
        "message": "注册成功，请登录",
        "user": AuthService.user_to_dict(user),
    }


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordRequest):
    # 阶段一：仅返回成功，邮件服务后续接入
    return {
        "success": True,
        "message": "若该邮箱已注册，将收到重置密码邮件（演示环境未实际发送）",
    }


@router.post("/logout")
def logout():
    return {"success": True, "message": "已退出登录"}


@router.get("/me")
def get_me(current_user: Annotated[User, Depends(get_current_user)]):
    return {
        "success": True,
        "user": AuthService.user_to_dict(current_user),
    }
