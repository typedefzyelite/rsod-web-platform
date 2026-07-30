"""旧历史记录迁移到统一存储。

功能：
1. 运行轻量数据库迁移，确保 detection_records 补齐对象存储字段
2. 扫描历史 detection_records
3. 根据旧的 /static/... URL 回填：
   - original_image_key
   - result_image_key
   - mask_image_key
4. 当 STORAGE_BACKEND=minio 时，将旧本地文件上传到 MinIO
5. 保留原 image_url / result_image_url / mask_image_url，并更新为当前存储可访问 URL

用法（在 backend 目录下）:
    python scripts/migrate_history_to_storage.py
    python scripts/migrate_history_to_storage.py --dry-run
    python scripts/migrate_history_to_storage.py --limit 100
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.config import settings
from app.db.migrations import run_startup_migrations
from app.db.models import DetectionRecord
from app.db.session import SessionLocal, engine
from app.storage.factory import get_storage_client


def static_url_to_object_key(url: str | None) -> str | None:
    if not url:
        return None
    normalized = url.strip()
    if normalized.startswith("/static/"):
        return normalized.removeprefix("/static/").strip("/").replace("\\", "/")
    return None


def static_url_to_local_path(url: str | None) -> Path | None:
    object_key = static_url_to_object_key(url)
    if not object_key:
        return None
    path = Path(settings.static_dir) / Path(object_key)
    return path if path.is_file() else None


def upload_legacy_file_if_needed(object_key: str | None, url: str | None, dry_run: bool) -> tuple[bool, str | None]:
    if not object_key:
        return False, None

    storage = get_storage_client()
    current_url = storage.get_url(object_key)

    if storage.exists(object_key):
        return False, current_url

    local_path = static_url_to_local_path(url)
    if local_path is None:
        return False, current_url

    if dry_run:
        return True, current_url

    storage.upload_file(local_path, object_key)
    return True, current_url


def migrate_record(record: DetectionRecord, dry_run: bool = False) -> dict[str, int]:
    stats = {
        "records_seen": 1,
        "keys_filled": 0,
        "files_uploaded": 0,
        "urls_updated": 0,
        "records_changed": 0,
    }

    changed = False

    original_key = record.original_image_key or static_url_to_object_key(record.image_url)
    result_key = record.result_image_key or static_url_to_object_key(record.result_image_url)
    mask_key = record.mask_image_key or static_url_to_object_key(record.mask_image_url)

    if original_key and record.original_image_key != original_key:
        record.original_image_key = original_key
        stats["keys_filled"] += 1
        changed = True

    if result_key and record.result_image_key != result_key:
        record.result_image_key = result_key
        stats["keys_filled"] += 1
        changed = True

    if mask_key and record.mask_image_key != mask_key:
        record.mask_image_key = mask_key
        stats["keys_filled"] += 1
        changed = True

    for key_attr, url_attr in (
        ("original_image_key", "image_url"),
        ("result_image_key", "result_image_url"),
        ("mask_image_key", "mask_image_url"),
    ):
        object_key = getattr(record, key_attr)
        current_url = getattr(record, url_attr)

        uploaded, target_url = upload_legacy_file_if_needed(object_key, current_url, dry_run=dry_run)
        if uploaded:
            stats["files_uploaded"] += 1

        if object_key and target_url and current_url != target_url:
            setattr(record, url_attr, target_url)
            stats["urls_updated"] += 1
            changed = True

    if changed:
        stats["records_changed"] += 1

    return stats


def merge_stats(total: dict[str, int], current: dict[str, int]) -> None:
    for key, value in current.items():
        total[key] = total.get(key, 0) + value


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移旧历史记录到统一存储")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不写数据库、不上传文件")
    parser.add_argument("--limit", type=int, default=0, help="限制处理记录数，0 表示不限制")
    args = parser.parse_args()

    run_startup_migrations(engine)

    summary = {
        "records_seen": 0,
        "keys_filled": 0,
        "files_uploaded": 0,
        "urls_updated": 0,
        "records_changed": 0,
    }

    with SessionLocal() as db:
        query = select(DetectionRecord).order_by(DetectionRecord.created_at.desc())
        if args.limit and args.limit > 0:
            query = query.limit(args.limit)

        records = db.scalars(query).all()
        print(f"发现历史记录 {len(records)} 条，开始迁移...")

        for index, record in enumerate(records, start=1):
            stats = migrate_record(record, dry_run=args.dry_run)
            merge_stats(summary, stats)
            print(
                f"[{index}/{len(records)}] id={record.id} "
                f"changed={stats['records_changed']} "
                f"keys+={stats['keys_filled']} "
                f"uploaded+={stats['files_uploaded']} "
                f"urls+={stats['urls_updated']}"
            )

        if args.dry_run:
            db.rollback()
            print("Dry-run 完成，未写入数据库。")
        else:
            db.commit()
            print("迁移已提交到数据库。")

    print("\n迁移汇总：")
    for key, value in summary.items():
        print(f"- {key}: {value}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
