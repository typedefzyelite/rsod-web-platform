#!/usr/bin/env python3
"""Create minimal UCMerced-style raw data for pipeline test (63 images)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths import RAW_UCMERCED_IMAGES, UCMERCED_CLASSES


def main() -> None:
    RAW_UCMERCED_IMAGES.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)
    total = 0
    for i, name in enumerate(UCMERCED_CLASSES):
        d = RAW_UCMERCED_IMAGES / name
        d.mkdir(parents=True, exist_ok=True)
        for j in range(3):
            arr = np.zeros((256, 256, 3), dtype=np.uint8)
            arr[:, :, 0] = (i * 11 + j * 8) % 255
            arr[:, :, 1] = (i * 17) % 255
            arr[:, :, 2] = (j * 30 + 40) % 255
            arr += rng.integers(0, 25, arr.shape, dtype=np.uint8)
            Image.fromarray(arr).save(d / f"{name}{j + 1:02d}.tif")
            total += 1
    print(f"[ok] demo raw: {total} images -> {RAW_UCMERCED_IMAGES}")


if __name__ == "__main__":
    main()
