"""数据集发现与注册。"""
import csv
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import PlatformDataset
from app.utils.paths import Paths


def _count_split_images(split: str) -> int:
    images_dir = Paths.ucmerced_processed_data() / split / "images"
    if not images_dir.is_dir():
        return 0
    return sum(1 for p in images_dir.iterdir() if p.is_file())


def _load_dataset_stats() -> dict:
    stats_path = Paths.ucmerced_metadata() / "dataset_stats.json"
    if not stats_path.is_file():
        return {}
    try:
        return json.loads(stats_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def build_ucmerced_dataset_item() -> dict:
    stats = _load_dataset_stats()
    train_n = _count_split_images("train")
    val_n = _count_split_images("val")
    test_n = _count_split_images("test")
    ready = train_n > 0 and val_n > 0
    return {
        "id": "ucmerced_seg",
        "name": stats.get("dataset_name", "ucmerced_landuse_seg"),
        "description": "UCMerced 土地利用语义分割（21 类，伪掩膜）",
        "source": "builtin",
        "path": str(Paths.ucmerced_processed_data()),
        "ready": ready,
        "stats": {
            "total_samples": stats.get("total_samples"),
            "train_count": train_n or stats.get("train_count"),
            "val_count": val_n or stats.get("val_count"),
            "test_count": test_n or stats.get("test_count"),
            "num_classes": stats.get("num_classes", 21),
        },
        "metadata_dir": str(Paths.ucmerced_metadata()),
    }


def _openearthmap_metadata_dir() -> Path:
    return Paths.processed_data() / "openearthmap_v2" / "metadata"


def _count_manifest_rows(path: Path) -> int:
    if not path.is_file():
        return 0
    with path.open("r", encoding="utf-8", newline="") as file_obj:
        return sum(1 for _ in csv.DictReader(file_obj))


def build_openearthmap_dataset_item() -> dict:
    metadata_dir = _openearthmap_metadata_dir()
    stats_path = metadata_dir / "dataset_stats.json"
    stats = {}
    if stats_path.is_file():
        try:
            stats = json.loads(stats_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            stats = {}
    counts = {
        split: _count_manifest_rows(metadata_dir / f"{split}.csv")
        for split in ("train", "val", "test")
    }
    data_root = Path(stats.get("dataset_root", "")) if stats.get("dataset_root") else None
    if data_root is not None and not data_root.is_absolute():
        data_root = Paths.project_root() / data_root
    ready = (
        counts["train"] > 0
        and counts["val"] > 0
        and data_root is not None
        and data_root.is_dir()
    )
    return {
        "id": "openearthmap_v2",
        "name": "OpenEarthMap V2",
        "description": "OpenEarthMap 9 类真实像素语义分割标注（推荐）",
        "source": "official-zenodo-7223446",
        "path": str(data_root) if data_root else None,
        "ready": ready,
        "stats": {
            "total_samples": sum(counts.values()),
            "train_count": counts["train"],
            "val_count": counts["val"],
            "test_count": counts["test"],
            "num_classes": stats.get("num_classes", 9),
        },
        "metadata_dir": str(metadata_dir),
    }


def list_datasets(db: Session) -> list[dict]:
    items = [build_openearthmap_dataset_item(), build_ucmerced_dataset_item()]
    rows = db.scalars(select(PlatformDataset).order_by(PlatformDataset.id)).all()
    for row in rows:
        items.append(
            {
                "id": f"db-{row.id}",
                "name": row.name,
                "description": row.description,
                "source": "registered",
                "ready": False,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
        )
    return items


def create_dataset(db: Session, name: str, description: str | None = None) -> dict:
    record = PlatformDataset(name=name, description=description)
    db.add(record)
    db.commit()
    db.refresh(record)
    return {
        "id": f"db-{record.id}",
        "name": record.name,
        "description": record.description,
        "source": "registered",
        "ready": False,
        "created_at": record.created_at.isoformat() if record.created_at else None,
    }


def dataset_ready_for_training(dataset_id: str = "openearthmap_v2") -> tuple[bool, str]:
    if dataset_id == "legacy_ucmerced":
        item = build_ucmerced_dataset_item()
        missing_message = (
            "训练数据未就绪：请将 processed/ucmerced_seg 的 train/val 目录补齐，"
            "或运行 scripts/setup_phase5_data.py。"
        )
    else:
        item = build_openearthmap_dataset_item()
        missing_message = (
            "OpenEarthMap V2 未就绪：请先运行 download_openearthmap.py --extract，"
            "再运行 prepare_openearthmap_v2.py --compute-class-stats。"
        )
    if item["ready"]:
        return True, ""
    return False, missing_message
