#!/usr/bin/env python3
"""Index OpenEarthMap image/mask pairs and create leakage-safe manifests.

The script does not copy the 9 GB dataset. It writes portable CSV manifests
whose paths are relative to the extracted dataset root. Splits are assigned by
region, preventing adjacent tiles from the same city appearing in both train
and validation sets.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.ai.landcover_classes import openearthmap_metadata
from app.utils.paths import Paths


DEFAULT_EXTRACT_ROOT = Paths.raw_data() / "openearthmap" / "extracted"
DEFAULT_OUTPUT_ROOT = Paths.processed_data() / "openearthmap_v2"
IMAGE_SUFFIXES = {".tif", ".tiff", ".png", ".jpg", ".jpeg"}


def find_dataset_root(search_root: Path) -> Path:
    candidates = [search_root, *[p for p in search_root.rglob("*") if p.is_dir()]]
    for candidate in candidates:
        region_dirs = [
            p for p in candidate.iterdir()
            if p.is_dir() and (p / "images").is_dir() and (p / "labels").is_dir()
        ] if candidate.is_dir() else []
        if region_dirs:
            return candidate
    raise FileNotFoundError(
        f"Could not find OpenEarthMap region folders below {search_root}. "
        "Expected <dataset>/<region>/images and <dataset>/<region>/labels."
    )


def collect_pairs(dataset_root: Path) -> list[dict[str, str]]:
    pairs: list[dict[str, str]] = []
    for region_dir in sorted(p for p in dataset_root.iterdir() if p.is_dir()):
        image_dir = region_dir / "images"
        label_dir = region_dir / "labels"
        if not image_dir.is_dir() or not label_dir.is_dir():
            continue

        labels_by_stem = {
            path.stem: path
            for path in label_dir.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        }
        for image_path in sorted(image_dir.iterdir()):
            if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            label_path = labels_by_stem.get(image_path.stem)
            if label_path is None:
                continue
            pairs.append(
                {
                    "region": region_dir.name,
                    "image": image_path.relative_to(dataset_root).as_posix(),
                    "mask": label_path.relative_to(dataset_root).as_posix(),
                }
            )
    if not pairs:
        raise RuntimeError(f"No paired images and labels found in {dataset_root}")
    return pairs


def assign_region_splits(
    pairs: list[dict[str, str]], seed: int, val_ratio: float, test_ratio: float
) -> dict[str, str]:
    region_counts = Counter(item["region"] for item in pairs)
    regions = list(region_counts)
    random.Random(seed).shuffle(regions)

    total_images = len(pairs)
    target_val = round(total_images * val_ratio)
    target_test = round(total_images * test_ratio)
    split_counts = {"train": 0, "val": 0, "test": 0}
    assignment: dict[str, str] = {}

    # Greedy assignment by image count keeps whole regions intact while getting
    # reasonably close to requested ratios.
    for region in sorted(regions, key=lambda name: region_counts[name], reverse=True):
        if split_counts["test"] < target_test:
            split = "test"
        elif split_counts["val"] < target_val:
            split = "val"
        else:
            split = "train"
        assignment[region] = split
        split_counts[split] += region_counts[region]

    if not all(split in assignment.values() for split in ("train", "val", "test")):
        raise RuntimeError("Dataset needs at least three regions for train/val/test splits")
    return assignment


def compute_histogram(
    dataset_root: Path, pairs: list[dict[str, str]], num_classes: int = 9
) -> list[int]:
    counts = np.zeros(num_classes, dtype=np.int64)
    for index, item in enumerate(pairs, start=1):
        image_path = dataset_root / item["image"]
        mask_path = dataset_root / item["mask"]
        with Image.open(image_path) as image_obj, Image.open(mask_path) as mask_obj:
            if image_obj.size != mask_obj.size:
                raise RuntimeError(
                    f"Image/mask size mismatch: {image_path} {image_obj.size} != "
                    f"{mask_path} {mask_obj.size}"
                )
            mask = np.asarray(mask_obj, dtype=np.int64)
        invalid_values = np.unique(mask[(mask < 0) | (mask >= num_classes)])
        if invalid_values.size:
            raise RuntimeError(
                f"Unexpected label ids in {mask_path}: {invalid_values.tolist()}"
            )
        valid = mask[(mask >= 0) & (mask < num_classes)]
        counts += np.bincount(valid.ravel(), minlength=num_classes)[:num_classes]
        if index % 250 == 0 or index == len(pairs):
            print(f"  class histogram {index}/{len(pairs)}", flush=True)
    return counts.tolist()


def write_manifest(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file_obj:
        writer = csv.DictWriter(file_obj, fieldnames=["region", "image", "mask"])
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract-root", type=Path, default=DEFAULT_EXTRACT_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--val-ratio", type=float, default=0.15)
    parser.add_argument("--test-ratio", type=float, default=0.15)
    parser.add_argument("--compute-class-stats", action="store_true")
    args = parser.parse_args()

    if args.val_ratio <= 0 or args.test_ratio <= 0:
        raise ValueError("Validation and test ratios must be positive")
    if args.val_ratio + args.test_ratio >= 0.8:
        raise ValueError("Validation + test ratio leaves too little training data")

    dataset_root = find_dataset_root(args.extract_root.expanduser().resolve())
    output_root = args.output_root.expanduser().resolve()
    metadata_dir = output_root / "metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    pairs = collect_pairs(dataset_root)
    assignment = assign_region_splits(
        pairs, seed=args.seed, val_ratio=args.val_ratio, test_ratio=args.test_ratio
    )

    split_rows = {"train": [], "val": [], "test": []}
    for item in pairs:
        split_rows[assignment[item["region"]]].append(item)

    for split, rows in split_rows.items():
        write_manifest(metadata_dir / f"{split}.csv", rows)

    metadata = openearthmap_metadata()
    for key in ("class_to_idx", "idx_to_class", "class_names_cn", "class_colors"):
        (metadata_dir / f"{key}.json").write_text(
            json.dumps(metadata[key], indent=2, ensure_ascii=False), encoding="utf-8"
        )

    region_splits: dict[str, list[str]] = {"train": [], "val": [], "test": []}
    for region, split in sorted(assignment.items()):
        region_splits[split].append(region)

    try:
        portable_dataset_root = dataset_root.relative_to(Paths.project_root()).as_posix()
    except ValueError:
        portable_dataset_root = str(dataset_root)

    stats = {
        "dataset_name": "OpenEarthMap",
        "dataset_version": "Zenodo-7223446-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_root": portable_dataset_root,
        "path_mode": "relative_to_dataset_root",
        "seed": args.seed,
        "num_classes": len(metadata["classes"]),
        "classes": metadata["classes"],
        "total_pairs": len(pairs),
        "split_counts": {name: len(rows) for name, rows in split_rows.items()},
        "region_splits": region_splits,
        "note": (
            "OpenEarthMap RGB/label pairs only. xBD images missing from the official "
            "archive are automatically skipped. Splits are region-disjoint."
        ),
    }
    if args.compute_class_stats:
        # Class weights must be derived from training labels only; including
        # validation/test distributions would leak information across splits.
        stats["class_pixel_counts"] = compute_histogram(
            dataset_root, split_rows["train"]
        )
        stats["class_pixel_counts_split"] = "train"

    (metadata_dir / "dataset_stats.json").write_text(
        json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (metadata_dir / "merged_classes.json").write_text(
        json.dumps(metadata["merged_classes"], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"Dataset root: {dataset_root}")
    print(f"Paired samples: {len(pairs)}")
    for split in ("train", "val", "test"):
        print(
            f"  {split}: {len(split_rows[split])} images, "
            f"{len(region_splits[split])} regions"
        )
    print(f"Metadata written to: {metadata_dir}")


if __name__ == "__main__":
    main()
