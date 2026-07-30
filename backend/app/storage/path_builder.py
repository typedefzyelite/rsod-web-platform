from __future__ import annotations

from datetime import datetime
from pathlib import Path
import uuid


class PathBuilder:
    @staticmethod
    def _date_prefix(now: datetime | None = None) -> str:
        value = now or datetime.now()
        return f"{value:%Y/%m/%d}"

    @staticmethod
    def _normalized_suffix(filename: str | None, default_suffix: str = "") -> str:
        suffix = Path(filename or "").suffix.lower()
        if suffix:
            return suffix
        return default_suffix

    @staticmethod
    def build_dataset_uri(dataset_id: str, filename: str) -> str:
        return f"datasets/{dataset_id}/{filename}"

    @staticmethod
    def build_model_uri(model_name: str, version: str) -> str:
        return f"models/{model_name}/{version}/model.pth"

    @staticmethod
    def build_inference_uri(task_id: str, filename: str) -> str:
        return f"inferences/{task_id}/{filename}"

    @staticmethod
    def build_upload_object_key(
        original_filename: str | None = None,
        now: datetime | None = None,
    ) -> str:
        suffix = PathBuilder._normalized_suffix(original_filename)
        return f"uploads/{PathBuilder._date_prefix(now)}/{uuid.uuid4().hex}{suffix}"

    @staticmethod
    def build_result_object_key(
        original_filename: str | None = None,
        prefix: str = "result",
        now: datetime | None = None,
    ) -> str:
        # Result and mask images are encoded as PNG by the inference service.
        # Always use a matching extension so browsers and static servers apply
        # the correct MIME type even when the uploaded source is a TIFF.
        suffix = ".png"
        return (
            f"results/{PathBuilder._date_prefix(now)}/"
            f"{prefix}_{uuid.uuid4().hex}{suffix}"
        )

    @staticmethod
    def build_preview_object_key(original_object_key: str) -> str:
        """Build a deterministic browser-compatible preview key."""
        source = Path(original_object_key.strip("/\\").replace("\\", "/"))
        return str(source.with_name(f"{source.stem}_preview.png")).replace("\\", "/")

    @staticmethod
    def build_mask_object_key(
        original_filename: str | None = None,
        now: datetime | None = None,
    ) -> str:
        return PathBuilder.build_result_object_key(
            original_filename=original_filename,
            prefix="mask",
            now=now,
        )
