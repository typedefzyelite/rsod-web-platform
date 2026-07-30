#!/usr/bin/env python3
"""Package a trained V2 model for a GitHub Release and write SHA256."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path


INCLUDED_FILES = (
    "experiment_record.json",
    "best_metrics.json",
    "test_metrics.json",
    "history.json",
)


def sha256sum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_obj:
        while chunk := file_obj.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("dist/model_releases"))
    args = parser.parse_args()

    run_dir = args.run_dir.expanduser().resolve()
    model_dir = run_dir / "best_model"
    if not (model_dir / "config.json").is_file():
        raise FileNotFoundError(f"Model config not found: {model_dir / 'config.json'}")
    if not any(model_dir.glob("*.safetensors")):
        raise FileNotFoundError(f"Model weights not found in: {model_dir}")

    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / f"{run_dir.name}.zip"

    with tempfile.TemporaryDirectory(prefix="land-model-release-") as temp_name:
        staging = Path(temp_name) / run_dir.name
        shutil.copytree(model_dir, staging / "best_model")
        if (run_dir / "metadata").is_dir():
            shutil.copytree(run_dir / "metadata", staging / "metadata")
        for filename in INCLUDED_FILES:
            source = run_dir / filename
            if source.is_file():
                shutil.copy2(source, staging / filename)

        experiment_path = run_dir / "experiment_record.json"
        experiment = (
            json.loads(experiment_path.read_text(encoding="utf-8"))
            if experiment_path.is_file()
            else {}
        )
        release_readme = f"""# {run_dir.name}

SegFormer OpenEarthMap semantic-segmentation model for the Land Use platform.

- Base model: {experiment.get('base_model', 'unknown')}
- Validation mIoU: {experiment.get('best_val_iou', 'unknown')}
- Test mIoU: {experiment.get('test_miou', 'unknown')}
- Input size: {experiment.get('image_size', 'unknown')}

Copy this directory below `backend/models/segformer/finetuned/`, then point
`SEGFORMER_MODEL_PATH` to its `best_model` directory and
`SEGFORMER_EXPERIMENT_RECORD_PATH` to `experiment_record.json`.

OpenEarthMap source images have per-region licenses. See:
https://open-earth-map.org/attribution.html
"""
        (staging / "README.md").write_text(release_readme, encoding="utf-8")

        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:
            for path in sorted(staging.rglob("*")):
                if path.is_file():
                    zip_file.write(path, path.relative_to(staging.parent))

    checksum = sha256sum(archive_path)
    checksum_path = output_dir / "SHA256SUMS.txt"
    checksum_path.write_text(f"{checksum}  {archive_path.name}\n", encoding="utf-8")
    print(f"Release archive: {archive_path}")
    print(f"SHA256: {checksum}")
    print(f"Checksum file: {checksum_path}")


if __name__ == "__main__":
    main()
