from __future__ import annotations

"""
MinIO 存储实现。
"""

import json
import mimetypes
import tempfile
from pathlib import Path

from minio import Minio
from minio.error import S3Error

from app.core.platform_settings import platform_settings


class MinioStorage:
    def __init__(self):
        self.bucket = platform_settings.minio_bucket
        self.client = Minio(
            endpoint=platform_settings.minio_endpoint,
            access_key=platform_settings.minio_access_key,
            secret_key=platform_settings.minio_secret_key,
            secure=platform_settings.minio_secure,
        )
        self.public_base_url = platform_settings.minio_public_base_url
        self._ensure_bucket()
        self._ensure_public_read_policy()

    def _ensure_bucket(self) -> None:
        if self.client.bucket_exists(self.bucket):
            return
        if not platform_settings.minio_auto_create_bucket:
            raise RuntimeError(f"MinIO bucket 不存在: {self.bucket}")
        self.client.make_bucket(self.bucket)

    def _ensure_public_read_policy(self) -> None:
        """
        当配置了公共访问地址时，为 bucket 设置只读公开策略，
        以便前端可以直接通过 http://host:9000/bucket/object_key 访问图片。
        """
        if not self.public_base_url:
            return

        policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": ["*"]},
                    "Action": ["s3:GetBucketLocation", "s3:ListBucket"],
                    "Resource": [f"arn:aws:s3:::{self.bucket}"],
                },
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": ["*"]},
                    "Action": ["s3:GetObject"],
                    "Resource": [f"arn:aws:s3:::{self.bucket}/*"],
                },
            ],
        }
        self.client.set_bucket_policy(self.bucket, json.dumps(policy))

    def upload_bytes(
        self,
        content: bytes,
        object_key: str,
        content_type: str | None = None,
    ) -> str:
        import io

        stream = io.BytesIO(content)
        self.client.put_object(
            self.bucket,
            object_key,
            stream,
            length=len(content),
            content_type=content_type or self.guess_content_type(object_key),
        )
        return object_key

    def upload_file(
        self,
        local_path: str | Path,
        object_key: str,
        content_type: str | None = None,
    ) -> str:
        file_path = Path(local_path)
        self.client.fput_object(
            self.bucket,
            object_key,
            str(file_path),
            content_type=content_type or self.guess_content_type(object_key),
        )
        return object_key

    def download_to_temp(self, object_key: str, suffix: str | None = None) -> Path:
        object_name = object_key.strip("/\\").replace("\\", "/")
        temp = tempfile.NamedTemporaryFile(
            delete=False,
            suffix=suffix or Path(object_name).suffix,
        )
        temp.close()
        temp_path = Path(temp.name)
        try:
            self.client.fget_object(self.bucket, object_name, str(temp_path))
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return temp_path

    def open_bytes(self, object_key: str) -> bytes:
        response = self.client.get_object(self.bucket, object_key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def delete(self, object_key: str) -> None:
        try:
            self.client.remove_object(self.bucket, object_key)
        except S3Error as exc:
            if exc.code not in {"NoSuchKey", "NoSuchObject"}:
                raise

    def exists(self, object_key: str) -> bool:
        try:
            self.client.stat_object(self.bucket, object_key)
            return True
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchObject", "NoSuchBucket"}:
                return False
            raise

    def get_url(self, object_key: str) -> str:
        normalized = object_key.strip("/\\").replace("\\", "/")
        if self.public_base_url:
            return f"{self.public_base_url.rstrip('/')}/{normalized}"
        scheme = "https" if platform_settings.minio_secure else "http"
        return f"{scheme}://{platform_settings.minio_endpoint}/{self.bucket}/{normalized}"

    def guess_content_type(self, object_key: str) -> str:
        content_type, _ = mimetypes.guess_type(object_key)
        return content_type or "application/octet-stream"
