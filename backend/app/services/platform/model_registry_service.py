"""扫描 finetuned 目录并管理激活模型。"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.services.platform.state_store import load_active_model, save_active_model
from app.utils.paths import Paths


def _read_experiment(run_dir: Path) -> dict:
    exp = run_dir / "experiment_record.json"
    if not exp.is_file():
        return {}
    try:
        return json.loads(exp.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _resolve_model_artifact(run_dir: Path) -> Path:
    """Prefer the V2 Hugging Face directory, then fall back to legacy weights."""
    model_dir = run_dir / "best_model"
    if model_dir.is_dir() and (model_dir / "config.json").is_file():
        return model_dir
    return run_dir / "best_model.pth"


def scan_registered_models() -> list[dict]:
    finetuned = Paths.segformer_finetuned()
    if not finetuned.is_dir():
        return []

    active = load_active_model()
    active_dir = active.get("model_dir") if active else None

    items: list[dict] = []
    for run_dir in sorted(finetuned.iterdir(), reverse=True):
        if not run_dir.is_dir():
            continue
        exp = _read_experiment(run_dir)
        weight = _resolve_model_artifact(run_dir)
        checkpoint = run_dir / "last_checkpoint.pt"
        if not checkpoint.is_file():
            checkpoint = run_dir / "checkpoint.pth"
        items.append(
            {
                "id": run_dir.name,
                "name": exp.get("model_version", run_dir.name),
                "version": run_dir.name.split("_")[-1] if "_" in run_dir.name else "v1",
                "storage_uri": str(run_dir),
                "has_weights": weight.is_file() or weight.is_dir(),
                "has_checkpoint": checkpoint.is_file(),
                "best_val_iou": exp.get("best_val_iou"),
                "train_date": exp.get("train_date"),
                "is_active": active_dir is not None and str(run_dir) == str(active_dir),
            }
        )
    return items


def get_active_model() -> dict:
    active = load_active_model()
    if active:
        weight = _resolve_model_artifact(Path(active["model_dir"]))
        return {
            "alias": active.get("alias", "current-production"),
            "model_version_id": active.get("model_version_id"),
            "model_uri": active.get("model_dir"),
            "weight_exists": weight.is_file() or weight.is_dir(),
            "activated_at": active.get("activated_at"),
        }

    default_dir = Path(settings.segformer_model_path).parent
    return {
        "alias": "current-production",
        "model_version_id": default_dir.name if default_dir.exists() else None,
        "model_uri": str(default_dir) if default_dir.exists() else None,
        "weight_exists": os.path.isfile(settings.segformer_model_path)
        or os.path.isdir(settings.segformer_model_path),
        "activated_at": None,
    }


def register_model(run_id: str) -> dict:
    run_dir = Paths.segformer_finetuned() / run_id
    if not run_dir.is_dir():
        raise FileNotFoundError(f"训练输出目录不存在: {run_id}")
    exp = _read_experiment(run_dir)
    return {
        "id": run_id,
        "name": exp.get("model_version", run_id),
        "storage_uri": str(run_dir),
        "has_weights": (
            _resolve_model_artifact(run_dir).is_file()
            or _resolve_model_artifact(run_dir).is_dir()
        ),
        "message": "模型已登记（扫描目录即可用于推理激活）",
    }


def activate_model(run_id: str, alias: str = "current-production") -> dict:
    run_dir = Paths.segformer_finetuned() / run_id
    if not run_dir.is_dir():
        raise FileNotFoundError(f"训练输出目录不存在: {run_id}")

    weight = _resolve_model_artifact(run_dir)
    if not weight.exists():
        raise FileNotFoundError(f"最佳模型产物不存在: {weight}")
    payload = {
        "alias": alias,
        "model_version_id": run_id,
        "model_dir": str(run_dir.resolve()),
        "model_path": str(weight.resolve()),
        "experiment_record_path": str((run_dir / "experiment_record.json").resolve()),
        "activated_at": datetime.now(timezone.utc).isoformat(),
    }
    save_active_model(payload)
    return {
        "alias": alias,
        "model_version_id": run_id,
        "model_uri": str(run_dir),
        "weight_exists": weight.is_file() or weight.is_dir(),
        "message": "已设为当前生产模型；检测服务将在下次推理前重载权重",
    }


def resolve_active_paths() -> dict[str, str] | None:
    """供 detection_service 解析当前激活模型路径。"""
    active = load_active_model()
    if not active:
        return None
    paths = {}
    if active.get("model_path"):
        paths["model_path"] = active["model_path"]
    if active.get("experiment_record_path"):
        paths["experiment_record_path"] = active["experiment_record_path"]
    return paths or None
