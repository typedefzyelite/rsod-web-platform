#!/usr/bin/env python3
"""Full pipeline: prepare -> split -> metadata -> check."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_dataset import main as check_main
from generate_metadata import generate
from prepare_ucmerced_dataset import prepare
from split_train_val_test import split_dataset


def run() -> None:
    print("=== 1/4 prepare ===")
    prepare()
    print("\n=== 2/4 split train/val/test ===")
    split_dataset()
    print("\n=== 3/4 generate metadata ===")
    generate()
    print("\n=== 4/4 check ===")
    sys.argv = ["check_dataset.py", "--stage", "processed"]
    check_main()
    print("\n[DONE] data pipeline finished.")


if __name__ == "__main__":
    run()
