#!/usr/bin/env python3
"""Generate team-required metadata JSON, split.csv, dataset_stats.json."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths import (
    BACKEND_ROOT,
    CLASS_COLORS,
    CLASS_NAMES_CN,
    CLASS_TO_ID,
    METADATA_DIR,
    PROCESSED_ROOT,
    SPLIT_SEED,
    UCMERCED_CLASSES,
)


def _rel(path: Path) -> str:
    return str(path.relative_to(BACKEND_ROOT)).replace("\\", "/")


def _class_from_stem(stem: str) -> str:
    for name in sorted(UCMERCED_CLASSES, key=len, reverse=True):
        if stem.startswith(name + "_"):
            return name
    return stem.split("_", 1)[0]


def generate(processed_root: Path | None = None) -> dict:
    processed = processed_root or PROCESSED_ROOT
    metadata_dir = METADATA_DIR
    metadata_dir.mkdir(parents=True, exist_ok=True)

    class_to_idx = dict(CLASS_TO_ID)
    idx_to_class = {str(idx): name for name, idx in class_to_idx.items()}

    rows: list[dict] = []
    stats_splits = {"train": 0, "val": 0, "test": 0}

    for split in ("train", "val", "test"):
        img_dir = processed / split / "images"
        if not img_dir.exists():
            continue
        for img_path in sorted(img_dir.iterdir()):
            if not img_path.is_file():
                continue
            mask_path = processed / split / "masks" / f"{img_path.stem}.png"
            rows.append(
                {
                    "image_name": img_path.name,
                    "image_path": _rel(img_path),
                    "mask_path": _rel(mask_path),
                    "split": split,
                    "class_folder": _class_from_stem(img_path.stem),
                }
            )
            stats_splits[split] += 1

    files = {
        "class_to_idx.json": class_to_idx,
        "idx_to_class.json": idx_to_class,
        "class_names_cn.json": {k: CLASS_NAMES_CN.get(k, k) for k in UCMERCED_CLASSES},
        "class_colors.json": {k: CLASS_COLORS.get(k, "#808080") for k in UCMERCED_CLASSES},
    }
    for fname, data in files.items():
        out = metadata_dir / fname
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[ok] {out}")

    split_csv = metadata_dir / "split.csv"
    with split_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["image_name", "image_path", "mask_path", "split"]
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in writer.fieldnames})

    per_class = {c: 0 for c in UCMERCED_CLASSES}
    for row in rows:
        cf = row.get("class_folder", "")
        if cf in per_class:
            per_class[cf] += 1

    dataset_stats = {
        "dataset_name": "ucmerced_landuse_seg",
        "version": "v1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "split_seed": SPLIT_SEED,
        "total_samples": len(rows),
        "train_count": stats_splits["train"],
        "val_count": stats_splits["val"],
        "test_count": stats_splits["test"],
        "num_classes": len(UCMERCED_CLASSES),
        "image_size": [256, 256],
        "mask_format": "png_uint8_single_channel",
        "per_class_samples": per_class,
        "note": "UCMerced pseudo masks for scene-level labels; replace with real masks when available.",
    }
    stats_path = metadata_dir / "dataset_stats.json"
    stats_path.write_text(
        json.dumps(dataset_stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[ok] {stats_path}")

    config = {
        "dataset_name": "ucmerced_landuse_seg",
        "root_dir": _rel(processed),
        "train_images": _rel(processed / "train" / "images"),
        "train_masks": _rel(processed / "train" / "masks"),
        "val_images": _rel(processed / "val" / "images"),
        "val_masks": _rel(processed / "val" / "masks"),
        "test_images": _rel(processed / "test" / "images"),
        "test_masks": _rel(processed / "test" / "masks"),
        "num_classes": len(UCMERCED_CLASSES),
        "metadata_dir": _rel(metadata_dir),
        "split_csv": _rel(split_csv),
    }
    yaml_path = metadata_dir / "dataset_config.yaml"
    with yaml_path.open("w", encoding="utf-8") as f:
        yaml.dump(config, f, allow_unicode=True, sort_keys=False)
    print(f"[ok] {yaml_path}")

    return {"samples": len(rows), "metadata_dir": str(metadata_dir)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--processed", type=Path, default=None)
    args = parser.parse_args()
    generate(args.processed)


if __name__ == "__main__":
    main()
