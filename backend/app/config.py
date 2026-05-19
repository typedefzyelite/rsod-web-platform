import os
from typing import List

from pydantic import BaseModel


class Settings(BaseModel):
    APP_NAME: str = "RSOD Detection Platform"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    HOST: str = "0.0.0.0"
    PORT: int = 8000

    STATIC_DIR: str = "static"
    UPLOAD_DIR: str = "static/uploads"
    RESULT_DIR: str = "static/results"

    YOLO_MODEL_PATH: str = "yolo11n.pt"
    CONFIDENCE_THRESHOLD: float = 0.5
    IOU_THRESHOLD: float = 0.45

    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ]


def get_settings() -> Settings:
    settings = Settings()
    env_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    if os.path.exists(env_file):
        with open(env_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if hasattr(settings, key):
                    field_type = type(getattr(settings, key))
                    try:
                        if field_type is bool:
                            setattr(
                                settings,
                                key,
                                value.lower() in ("true", "1", "yes"),
                            )
                        elif field_type is int:
                            setattr(settings, key, int(value))
                        elif field_type is float:
                            setattr(settings, key, float(value))
                        elif field_type is list:
                            setattr(settings, key, [v.strip() for v in value.split(",")])
                        else:
                            setattr(settings, key, value)
                    except ValueError:
                        pass
    return settings


settings = get_settings()
