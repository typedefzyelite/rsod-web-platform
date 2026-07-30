from fastapi import APIRouter
from app.api import (
    health_platform,
    datasets,
    training_tasks,
    model_registry,
    inference_history
)

router = APIRouter()

# 将各个子模块挂载到统一的平台路由下
router.include_router(health_platform.router, tags=["Platform Health"])
router.include_router(datasets.router, prefix="/datasets", tags=["Datasets"])
router.include_router(training_tasks.router, prefix="/training-tasks", tags=["Training Tasks"])
router.include_router(model_registry.router, prefix="/models", tags=["Models"])
router.include_router(inference_history.router, prefix="/inference-history", tags=["Inference History"])