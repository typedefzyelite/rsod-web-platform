#!/usr/bin/env python3
"""Prepare UCMerced: copy images + pseudo masks to staging."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths import (
    CLASS_TO_ID,
    IMAGE_SUFFIXES,
    RAW_IMAGES,
    RAW_MASKS,
    RAW_UCMERCED_IMAGES,
    STAGING_ROOT,
    pick_class_folders,
)


def find_ucmerced_images_dir() -> Path | None:
    for path in (RAW_UCMERCED_IMAGES, RAW_UCMERCED_IMAGES.parent):
        if path.exists() and any(path.iterdir()):
            subdirs = [p for p in path.iterdir() if p.is_dir()]
            if subdirs:
                return path
    return None


def has_paired_raw() -> bool:
    return RAW_IMAGES.exists() and RAW_MASKS.exists()


def prepare_from_paired(staging: Path) -> dict:
    images_out = staging / "images"
    masks_out = staging / "masks"
    images_out.mkdir(parents=True, exist_ok=True)
    masks_out.mkdir(parents=True, exist_ok=True)
    count = 0
    for img_path in sorted(RAW_IMAGES.rglob("*")):
        if img_path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        rel = img_path.relative_to(RAW_IMAGES)
        mask_path = RAW_MASKS / rel.with_suffix(".png")
        if not mask_path.exists():
            mask_path = RAW_MASKS / rel
        if not mask_path.exists():
            continue
        out_name = rel.as_posix().replace("/", "_")
        shutil.copy2(img_path, images_out / f"{out_name}{img_path.suffix.lower()}")
        shutil.copy2(mask_path, masks_out / f"{Path(out_name).stem}.png")
        count += 1
    print(f"[ok] paired raw -> staging ({count} samples)")
    return {"total": count, "mode": "paired"}


def prepare_from_ucmerced(staging: Path, raw_dir: Path) -> dict:
    images_out = staging / "images"
    masks_out = staging / "masks"
    if staging.exists():
        shutil.rmtree(staging)
    images_out.mkdir(parents=True, exist_ok=True)
    masks_out.mkdir(parents=True, exist_ok=True)

    class_folders = pick_class_folders(raw_dir)
    total = 0
    per_class: dict[str, int] = {}
    for canonical, class_dir in sorted(class_folders.items()):
        cid = CLASS_TO_ID[canonical]
        per_class[canonical] = 0
        for img_path in sorted(class_dir.iterdir()):
            if img_path.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            stem = f"{canonical}_{img_path.stem}"
            shutil.copy2(img_path, images_out / f"{stem}{img_path.suffix.lower()}")
            with Image.open(img_path) as im:
                mask = np.full(im.size[::-1], cid, dtype=np.uint8)
            Image.fromarray(mask, mode="L").save(masks_out / f"{stem}.png")
            per_class[canonical] += 1
            total += 1

    print(f"[ok] UCMerced pseudo-mask -> staging ({total} samples, {len(class_folders)} classes)")
    return {"total": total, "mode": "ucmerced", "per_class": per_class}


def prepare(staging_root: Path | None = None) -> dict:
    staging = staging_root or STAGING_ROOT
    if has_paired_raw():
        if staging.exists():
            shutil.rmtree(staging)
        return prepare_from_paired(staging)

    raw_dir = find_ucmerced_images_dir()
    if raw_dir is None:
        raise FileNotFoundError(
            f"No raw data at {RAW_UCMERCED_IMAGES} or {RAW_IMAGES}+{RAW_MASKS}\n"
            "Run: python scripts/data_process/import_raw_dataset.py <your_dataset_path>"
        )
    return prepare_from_ucmerced(staging, raw_dir)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--staging", type=Path, default=None)
    args = parser.parse_args()
    prepare(args.staging)


if __name__ == "__main__":
    main()
