#!/usr/bin/env python3
"""Copy downloaded UCMerced (or zip extract) into backend/data/raw/."""
from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths import RAW_UCMERCED_IMAGES


def import_from_path(source: Path) -> None:
    source = source.resolve()
    if not source.exists():
        raise FileNotFoundError(f"Source not found: {source}")

    RAW_UCMERCED_IMAGES.parent.mkdir(parents=True, exist_ok=True)

    if source.suffix.lower() == ".zip":
        print(f"[import] extracting zip -> {RAW_UCMERCED_IMAGES.parent}")
        with zipfile.ZipFile(source, "r") as zf:
            zf.extractall(RAW_UCMERCED_IMAGES.parent)
        _normalize_layout(RAW_UCMERCED_IMAGES.parent)
        return

    images_dir = _find_images_root(source)
    if images_dir is None:
        raise RuntimeError(
            f"Cannot find class folders under {source}. "
            "Expected UCMerced_LandUse/Images/<class>/*.tif"
        )

    if RAW_UCMERCED_IMAGES.exists():
        shutil.rmtree(RAW_UCMERCED_IMAGES)
    RAW_UCMERCED_IMAGES.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(images_dir, RAW_UCMERCED_IMAGES)
    print(f"[ok] imported -> {RAW_UCMERCED_IMAGES}")


def _find_images_root(base: Path) -> Path | None:
    candidates = [
        base / "Images",
        base / "UCMerced_LandUse" / "Images",
        base,
    ]
    for path in candidates:
        if not path.exists():
            continue
        dirs = [p for p in path.iterdir() if p.is_dir()]
        if len(dirs) >= 5:
            return path
    return None


def _normalize_layout(base: Path) -> None:
    """Fix layout after zip extract (Images may be nested)."""
    found = _find_images_root(base)
    if found and found != RAW_UCMERCED_IMAGES:
        if RAW_UCMERCED_IMAGES.exists():
            shutil.rmtree(RAW_UCMERCED_IMAGES)
        found.rename(RAW_UCMERCED_IMAGES)


def main() -> None:
    parser = argparse.ArgumentParser(description="Import UCMerced raw dataset")
    parser.add_argument(
        "source",
        type=Path,
        help="Path to UCMerced zip, extract folder, or Images directory",
    )
    args = parser.parse_args()
    import_from_path(args.source)


if __name__ == "__main__":
    main()
