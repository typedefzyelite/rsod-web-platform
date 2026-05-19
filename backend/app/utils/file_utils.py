import os
import uuid

from fastapi import UploadFile

from app.config import settings


def ensure_directories() -> None:
    for directory in (
        settings.STATIC_DIR,
        settings.UPLOAD_DIR,
        settings.RESULT_DIR,
    ):
        os.makedirs(directory, exist_ok=True)


def get_file_url(filename: str, folder: str) -> str:
    if folder.startswith("static/"):
        return f"/{folder}/{filename}"
    return f"/static/{folder}/{filename}"


async def save_upload_file(file: UploadFile, upload_dir: str) -> str:
    ext = os.path.splitext(file.filename or "")[1] or ".jpg"
    filename = f"temp_{uuid.uuid4().hex}{ext}"
    path = os.path.join(upload_dir, filename)
    content = await file.read()
    with open(path, "wb") as f:
        f.write(content)
    return filename
