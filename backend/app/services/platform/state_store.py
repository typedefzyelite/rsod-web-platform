"""平台侧 JSON 状态持久化（训练任务、激活模型）。"""
import json
from pathlib import Path
from threading import Lock

from app.utils.paths import Paths

_lock = Lock()
_PLATFORM_DIR = Paths.data() / "platform"


def platform_dir() -> Path:
    return Paths.ensure_dir(_PLATFORM_DIR)


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def training_tasks_path() -> Path:
    return platform_dir() / "training_tasks.json"


def active_model_path() -> Path:
    return platform_dir() / "active_model.json"


def load_training_tasks() -> list[dict]:
    with _lock:
        data = _read_json(training_tasks_path(), {"items": []})
    return list(data.get("items", []))


def save_training_tasks(items: list[dict]) -> None:
    with _lock:
        _write_json(training_tasks_path(), {"items": items})


def load_active_model() -> dict | None:
    with _lock:
        data = _read_json(active_model_path(), None)
    return data if isinstance(data, dict) else None


def save_active_model(payload: dict) -> dict:
    with _lock:
        _write_json(active_model_path(), payload)
    return payload
