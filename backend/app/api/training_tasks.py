from fastapi import APIRouter, HTTPException

from app.models.platform_schemas import TrainingTaskCreateRequest
from app.services.platform import training_service

router = APIRouter()


@router.get("")
def list_training_tasks():
    items = training_service.list_training_tasks()
    return {"success": True, "items": items, "total": len(items)}


@router.get("/{task_id}")
def get_training_task(task_id: str):
    task = training_service.get_training_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="训练任务不存在")
    return {"success": True, "data": task}


@router.post("")
def create_training_task(body: TrainingTaskCreateRequest):
    try:
        task = training_service.create_training_task(
            epochs=body.epochs,
            batch_size=body.batch_size,
            learning_rate=body.learning_rate,
            image_size=body.image_size,
            test_mode=body.test_mode,
            name=body.name,
            pipeline=body.pipeline,
            base_model=body.base_model,
            grad_accum_steps=body.grad_accum_steps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {
        "success": True,
        "message": "训练任务已创建",
        "data": task,
    }
