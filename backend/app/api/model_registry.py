from fastapi import APIRouter, HTTPException

from app.models.platform_schemas import ModelActivateRequest, ModelRegisterRequest
from app.services.detection_service import detection_service
from app.services.platform import model_registry_service

router = APIRouter()


@router.get("")
def list_models():
    items = model_registry_service.scan_registered_models()
    return {"success": True, "items": items, "total": len(items)}


@router.post("/register")
def register_model(body: ModelRegisterRequest):
    try:
        data = model_registry_service.register_model(body.run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"success": True, "data": data}


@router.post("/activate")
def activate_model(body: ModelActivateRequest):
    try:
        data = model_registry_service.activate_model(body.run_id, body.alias)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    detection_service.reload()
    return {"success": True, "data": data}


@router.get("/active")
def get_active_model():
    return {"success": True, "data": model_registry_service.get_active_model()}
