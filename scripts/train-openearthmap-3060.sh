#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo_root"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi

source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r backend/requirements-training.txt

python backend/scripts/data_process/download_openearthmap.py --extract
python backend/scripts/data_process/prepare_openearthmap_v2.py --compute-class-stats

python backend/scripts/train/train_segformer_openearthmap.py \
  --model nvidia/segformer-b0-finetuned-ade-512-512 \
  --epochs 2 \
  --batch-size 2 \
  --grad-accum-steps 2 \
  --max-train-samples 32 \
  --max-val-samples 16 \
  --skip-test \
  --run-name smoke_openearthmap_b0

echo "Smoke test completed. See docs/OpenEarthMap重新训练与部署指南.md for the full run."
