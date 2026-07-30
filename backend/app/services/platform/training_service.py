"""通过子进程调用 train_segformer.py 管理训练任务。"""
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.services.platform.dataset_service import dataset_ready_for_training
from app.services.platform.state_store import load_training_tasks, save_training_tasks
from app.utils.paths import Paths


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_output_dir_from_log(log_path: str | None) -> str | None:
    if not log_path:
        return None
    path = Path(log_path)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="ignore")
    for line in reversed(text.splitlines()):
        for marker in ("Output directory:", "Output:"):
            if marker in line:
                return line.split(marker, 1)[1].strip()
    return None


def _process_running(pid: int) -> bool:
    try:
        if sys.platform == "win32":
            import ctypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
            )
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def _sync_task_status(task: dict) -> dict:
    """根据输出目录与进程状态刷新任务。"""
    if task.get("status") not in ("pending", "running"):
        return task

    if not task.get("output_dir"):
        parsed = _parse_output_dir_from_log(task.get("log_path"))
        if parsed:
            task["output_dir"] = parsed

    pid = task.get("pid")
    is_running = bool(pid and _process_running(int(pid)))

    output_dir = task.get("output_dir")
    if output_dir:
        out = Path(output_dir)
        model_ready = (out / "best_model.pth").is_file() or (
            (out / "best_model" / "config.json").is_file()
        )
        if (
            model_ready
            and (out / "experiment_record.json").is_file()
            and not is_running
        ):
            task["status"] = "completed"
            task["finished_at"] = _now_iso()
            task["message"] = "训练完成，已生成最佳模型产物"
            return task
        if (out / "history.json").is_file() and task.get("status") == "running":
            # 可能仍在写 best_model，暂不标完成
            pass

    if pid and task.get("status") == "running" and not is_running:
        out = Path(output_dir) if output_dir else None
        if out and (
            (out / "best_model.pth").is_file()
            or (out / "best_model" / "config.json").is_file()
        ):
            task["status"] = "completed"
            task["message"] = "训练完成"
        else:
            task["status"] = "failed"
            task["message"] = (
                task.get("message") or "训练进程已退出，请查看 log_path 排查原因"
            )
        task["finished_at"] = _now_iso()
    return task


def list_training_tasks() -> list[dict]:
    items = load_training_tasks()
    synced = [_sync_task_status(dict(t)) for t in items]
    if synced != items:
        save_training_tasks(synced)
    return synced


def get_training_task(task_id: str) -> dict | None:
    for task in list_training_tasks():
        if task.get("task_id") == task_id:
            return task
    return None


def create_training_task(
    *,
    epochs: int = 100,
    batch_size: int = 2,
    learning_rate: float = 6e-5,
    image_size: int = 512,
    test_mode: bool = True,
    name: str | None = None,
    pipeline: str = "openearthmap_v2",
    base_model: str = "nvidia/segformer-b2-finetuned-ade-512-512",
    grad_accum_steps: int = 4,
) -> dict:
    ready, reason = dataset_ready_for_training(pipeline)
    if not ready:
        raise ValueError(reason)

    if test_mode:
        epochs = min(epochs, 3)
        batch_size = min(batch_size, 2)

    task_id = f"train-{uuid.uuid4().hex[:12]}"
    train_script = Paths.train_scripts() / (
        "train_segformer.py"
        if pipeline == "legacy_ucmerced"
        else "train_segformer_openearthmap.py"
    )
    if not train_script.is_file():
        raise FileNotFoundError(f"训练脚本不存在: {train_script}")

    cmd = [sys.executable, str(train_script), "--epochs", str(epochs),
           "--batch-size", str(batch_size), "--lr", str(learning_rate),
           "--image-size", str(image_size)]
    if pipeline == "legacy_ucmerced":
        if test_mode:
            cmd.append("--test-mode")
    else:
        cmd.extend(["--model", base_model, "--grad-accum-steps", str(grad_accum_steps)])
        if test_mode:
            cmd.extend([
                "--max-train-samples", "32",
                "--max-val-samples", "16",
                "--skip-test",
            ])

    log_path = Paths.ensure_dir(Paths.data() / "platform" / "logs") / f"{task_id}.log"
    log_file = open(log_path, "w", encoding="utf-8")

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]

    proc = subprocess.Popen(
        cmd,
        cwd=str(Paths.root()),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
    )
    log_file.close()

    task = {
        "task_id": task_id,
        "name": name or f"SegFormer 训练 {task_id}",
        "status": "running",
        "params": {
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": learning_rate,
            "image_size": image_size,
            "test_mode": test_mode,
            "pipeline": pipeline,
            "base_model": base_model,
            "grad_accum_steps": grad_accum_steps,
        },
        "pid": proc.pid,
        "log_path": str(log_path),
        "output_dir": None,
        "created_at": _now_iso(),
        "started_at": _now_iso(),
        "finished_at": None,
        "message": "训练进程已启动",
    }

    items = load_training_tasks()
    items.insert(0, task)
    save_training_tasks(items)
    return task
