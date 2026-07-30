"""阶段 5：从组长仓库链接 UCMerced 处理数据（train/val/test）。

用法（在 backend 目录下）:
    python scripts/setup_phase5_data.py
    python scripts/setup_phase5_data.py --source "e:/documents/shengchanshixi/Land_use_classification_system/backend/data/processed/ucmerced_seg"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.utils.paths import Paths

SPLITS = ("train", "val", "test")
SUBDIRS = ("images", "masks")


def default_source() -> Path | None:
    sibling = (
        Paths.root().parent.parent
        / "Land_use_classification_system"
        / "backend"
        / "data"
        / "processed"
        / "ucmerced_seg"
    )
    return sibling if sibling.is_dir() else None


def link_or_copy(src: Path, dst: Path, prefer_symlink: bool) -> None:
    if dst.exists() or dst.is_symlink():
        print(f"  跳过（已存在）: {dst.relative_to(dst.parent.parent.parent)}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)

    if prefer_symlink:
        try:
            os.symlink(src, dst, target_is_directory=True)
            print(f"  链接: {dst} -> {src}")
            return
        except OSError:
            print("  符号链接失败（Windows 需开发者模式或管理员），改用目录联接…")
            try:
                import subprocess

                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(dst), str(src)],
                    check=True,
                    capture_output=True,
                )
                print(f"  联接: {dst} -> {src}")
                return
            except (OSError, subprocess.CalledProcessError):
                print("  联接失败，改为复制（耗时较长）…")

    import shutil

    shutil.copytree(src, dst)
    print(f"  复制: {src} -> {dst}")


def main() -> int:
    parser = argparse.ArgumentParser(description="链接 UCMerced 训练数据到本仓库")
    parser.add_argument("--source", type=str, default=None, help="组长仓库 processed/ucmerced_seg 路径")
    parser.add_argument(
        "--copy",
        action="store_true",
        help="使用复制而非符号链接（Windows 无管理员权限时可用）",
    )
    args = parser.parse_args()

    source = Path(args.source).resolve() if args.source else default_source()
    if source is None or not source.is_dir():
        print("未找到源数据目录。请指定 --source 指向含 train/val/test 的 ucmerced_seg。")
        return 1

    target_root = Paths.ucmerced_processed_data()
    print(f"源: {source}")
    print(f"目标: {target_root}")

    linked = 0
    for split in SPLITS:
        for sub in SUBDIRS:
            src = source / split / sub
            dst = target_root / split / sub
            if not src.is_dir():
                print(f"  警告: 源不存在 {src}")
                continue
            link_or_copy(src, dst, prefer_symlink=not args.copy)
            linked += 1

    if linked == 0:
        print("未链接任何目录，请检查源路径。")
        return 1

    print("\n完成。可调用 GET /api/platform/datasets 确认 ready=true。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
