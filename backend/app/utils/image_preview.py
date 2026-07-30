from __future__ import annotations

import io
import logging
from pathlib import Path

from PIL import Image, ImageOps

from app.storage.path_builder import PathBuilder


TIFF_SUFFIXES = {".tif", ".tiff"}
logger = logging.getLogger(__name__)


def is_tiff_object(object_key: str | None) -> bool:
    return Path(object_key or "").suffix.lower() in TIFF_SUFFIXES


def preview_object_key(original_object_key: str) -> str:
    return PathBuilder.build_preview_object_key(original_object_key)


def ensure_browser_image_url(
    storage,
    original_object_key: str,
    source_path: str | Path | None = None,
) -> str:
    """Return a browser-displayable URL while preserving the original file.

    JPEG/PNG inputs keep their original URL. TIFF inputs receive a deterministic
    PNG preview stored beside the source object. If preview creation fails, the
    original URL is returned so inference itself is not blocked.
    """
    if not is_tiff_object(original_object_key):
        return storage.get_url(original_object_key)

    preview_key = preview_object_key(original_object_key)
    if storage.exists(preview_key):
        return storage.get_url(preview_key)

    temporary_path: Path | None = None
    image_path = Path(source_path) if source_path is not None else None
    try:
        if image_path is None:
            temporary_path = storage.download_to_temp(
                original_object_key,
                suffix=Path(original_object_key).suffix or ".tif",
            )
            image_path = temporary_path

        with Image.open(image_path) as image:
            preview = ImageOps.exif_transpose(image).convert("RGB")
            buffer = io.BytesIO()
            preview.save(buffer, format="PNG", optimize=True)

        storage.upload_bytes(
            buffer.getvalue(),
            preview_key,
            content_type="image/png",
        )
        return storage.get_url(preview_key)
    except Exception:
        logger.exception(
            "Failed to create browser preview for image object %s",
            original_object_key,
        )
        return storage.get_url(original_object_key)
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except Exception:
                pass
