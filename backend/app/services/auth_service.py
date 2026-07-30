from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import User


class AuthService:
    @staticmethod
    def register(
        db: Session, username: str, email: str, password: str
    ) -> User:
        if db.scalar(select(User).where(User.username == username)):
            raise ValueError("用户名已存在")
        if db.scalar(select(User).where(User.email == email)):
            raise ValueError("邮箱已被注册")
        user = User(
            username=username,
            email=email,
            password_hash=hash_password(password),
            nickname=username,
            role="user",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    @staticmethod
    def login(db: Session, username: str, password: str) -> tuple[User, str]:
        login_id = username.strip()
        user = db.scalar(
            select(User).where(
                (User.username == login_id) | (User.email == login_id)
            )
        )
        if user is None or not verify_password(password, user.password_hash):
            raise ValueError("用户名或密码错误")
        if not user.is_active:
            raise ValueError("账号已被禁用")
        token = create_access_token(
            str(user.id),
            extra={"username": user.username, "role": user.role},
        )
        return user, token

    @staticmethod
    def user_to_dict(user: User) -> dict:
        return {
            "id": str(user.id),
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "avatar": user.avatar_url,
            "bio": user.bio,
        }
