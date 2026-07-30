#!/usr/bin/env python3
"""Validate raw / staging / processed dataset."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths import IMAGE_SUFFIXES, METADATA_DIR, PROCESSED_ROOT, RAW_UCMERCED_IMAGES, STAGING_ROOT


def check_pairs(img_dir: Path, mask_dir: Path, label: str) -> list[str]:
    errors = []
    if not img_dir.exists():
        return [f"MISSING {label} images: {img_dir}"]
    images = {p.stem for p in img_dir.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES}
    masks = {p.stem for p in mask_dir.iterdir() if p.suffix.lower() == ".png"} if mask_dir.exists() else set()
    if len(images) != len(masks):
        errors.append(f"{label}: image/mask count mismatch {len(images)} vs {len(masks)}")
    if images - masks:
        errors.append(f"{label}: {len(images - masks)} images without mask")
    print(f"[{label}] images={len(images)} matched={len(images & masks)}")
    return errors


def check_metadata() -> list[str]:
    errors = []
    required = [
        "class_to_idx.json",
        "idx_to_class.json",
        "class_names_cn.json",
        "class_colors.json",
        "split.csv",
        "dataset_stats.json",
        "dataset_config.yaml",
    ]
    for fname in required:
        if not (METADATA_DIR / fname).exists():
            errors.append(f"MISSING metadata/{fname}")
    if (METADATA_DIR / "class_to_idx.json").exists():
        data = json.loads((METADATA_DIR / "class_to_idx.json").read_text(encoding="utf-8"))
        print(f"[metadata] classes={len(data)} files ok")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("raw", "staging", "processed", "all"), default="processed")
    args = parser.parse_args()
    errors: list[str] = []

    if args.stage in ("raw", "all"):
        if RAW_UCMERCED_IMAGES.exists():
            n = sum(1 for _ in RAW_UCMERCED_IMAGES.rglob("*") if _.suffix.lower() in IMAGE_SUFFIXES)
            print(f"[raw] UCMerced images={n}")
        else:
            errors.append(f"raw not found: {RAW_UCMERCED_IMAGES}")

    if args.stage in ("staging", "all") and STAGING_ROOT.exists():
        errors.extend(check_pairs(STAGING_ROOT / "images", STAGING_ROOT / "masks", "staging"))

    if args.stage in ("processed", "all"):
        for split in ("train", "val", "test"):
            errors.extend(
                check_pairs(
                    PROCESSED_ROOT / split / "images",
                    PROCESSED_ROOT / split / "masks",
                    split,
                )
            )
        errors.extend(check_metadata())

    if errors:
        print("\n[FAIL]")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    print("\n[PASS] dataset check ok")


if __name__ == "__main__":
    main()
