#!/usr/bin/env python3
"""Split staging into train/val/test (70/15/15)."""
from __future__ import annotations

import argparse
import random
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths import PROCESSED_ROOT, SPLIT_SEED, STAGING_ROOT, TEST_RATIO, TRAIN_RATIO, VAL_RATIO


def split_dataset(
    staging_root: Path | None = None,
    processed_root: Path | None = None,
    seed: int = SPLIT_SEED,
) -> dict:
    staging = staging_root or STAGING_ROOT
    processed = processed_root or PROCESSED_ROOT
    staging_images = staging / "images"
    staging_masks = staging / "masks"

    if not staging_images.exists():
        raise FileNotFoundError("Run prepare_ucmerced_dataset.py first")

    for split in ("train", "val", "test"):
        for sub in ("images", "masks"):
            d = processed / split / sub
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True, exist_ok=True)

    all_files = [p.name for p in sorted(staging_images.iterdir()) if p.is_file()]
    rng = random.Random(seed)
    rng.shuffle(all_files)

    n = len(all_files)
    n_test = max(1, int(n * TEST_RATIO)) if n >= 10 else max(0, int(n * TEST_RATIO))
    n_val = max(1, int(n * VAL_RATIO)) if n >= 5 else max(0, int(n * VAL_RATIO))
    if n_test + n_val >= n:
        n_test = max(0, n // 10)
        n_val = max(0, n // 10)
    test_set = set(all_files[:n_test])
    val_set = set(all_files[n_test : n_test + n_val])

    counts = {"train": 0, "val": 0, "test": 0}
    for name in all_files:
        stem = Path(name).stem
        mask_name = f"{stem}.png"
        src_i, src_m = staging_images / name, staging_masks / mask_name
        if name in test_set:
            split = "test"
        elif name in val_set:
            split = "val"
        else:
            split = "train"
        shutil.copy2(src_i, processed / split / "images" / name)
        shutil.copy2(src_m, processed / split / "masks" / mask_name)
        counts[split] += 1

    print(f"[ok] split -> {processed}")
    print(f"     train={counts['train']} val={counts['val']} test={counts['test']}")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--staging", type=Path, default=None)
    parser.add_argument("--processed", type=Path, default=None)
    parser.add_argument("--seed", type=int, default=SPLIT_SEED)
    args = parser.parse_args()
    split_dataset(args.staging, args.processed, args.seed)


if __name__ == "__main__":
    main()
