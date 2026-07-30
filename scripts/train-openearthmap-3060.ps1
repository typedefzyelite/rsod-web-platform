$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not (Test-Path ".venv")) {
    py -3.10 -m venv .venv
}

& ".\.venv\Scripts\Activate.ps1"
python -m pip install --upgrade pip
pip install -r backend/requirements-training.txt

Write-Host "[1/4] Downloading and extracting OpenEarthMap (~9.1 GB archive)..."
python backend/scripts/data_process/download_openearthmap.py --extract

Write-Host "[2/4] Building region-disjoint manifests and class statistics..."
python backend/scripts/data_process/prepare_openearthmap_v2.py --compute-class-stats

Write-Host "[3/4] Running a two-epoch smoke test..."
python backend/scripts/train/train_segformer_openearthmap.py `
    --model nvidia/segformer-b0-finetuned-ade-512-512 `
    --epochs 2 `
    --batch-size 2 `
    --grad-accum-steps 2 `
    --max-train-samples 32 `
    --max-val-samples 16 `
    --skip-test `
    --run-name smoke_openearthmap_b0

Write-Host "[4/4] Smoke test completed."
Write-Host "For the full RTX 3060 12 GB run, execute:"
Write-Host "python backend/scripts/train/train_segformer_openearthmap.py --model nvidia/segformer-b2-finetuned-ade-512-512 --image-size 512 --batch-size 2 --grad-accum-steps 4 --epochs 100 --patience 15"
