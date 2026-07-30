from __future__ import annotations

import asyncio
import io
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.models import AnalysisReviewEvent, AuditProject, ChangeAnalysis, ChangeAnalysisJob, PatchCorrection, ProjectAuditEvent, ProjectMember, User
from app.db.session import SessionLocal, get_db
from app.services.change_audit_service import CLASS_INFO, change_audit_service
from app.services.governance_service import log_project_action, notify_project_participants
from app.storage.factory import get_storage_client
from app.utils.file_utils import save_upload_to_storage

router = APIRouter(prefix="/change-audit", tags=["change-audit"])
logger = logging.getLogger(__name__)
ALLOWED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
_active_analysis_jobs: set[tuple[str, str]] = set()
_active_jobs_guard = asyncio.Lock()


class _JobCancelled(Exception):
    pass


class ProjectUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=10000)
    location: str = Field(default="", max_length=255)
    boundary_geojson: dict | None = None


class ReviewUpdate(BaseModel):
    status: str
    comment: str = Field(default="", max_length=2000)


class PatchCorrectionUpdate(BaseModel):
    from_id: int = Field(..., ge=0, le=5)
    to_id: int = Field(..., ge=0, le=5)
    risk_level: str
    note: str = Field(default="", max_length=2000)


def _project(db: Session, owner_id, project_id: UUID) -> AuditProject:
    item = db.get(AuditProject, project_id)
    if item is not None and item.owner_id != owner_id:
        membership = db.scalar(select(ProjectMember.id).where(
            ProjectMember.project_id == project_id, ProjectMember.user_id == owner_id,
            ProjectMember.status == "active",
        ))
        if membership is None:
            item = None
    if item is None:
        raise HTTPException(status_code=404, detail="审计项目不存在")
    return item


def _project_role(db: Session, project: AuditProject, user_id) -> str:
    if project.owner_id == user_id:
        return "owner"
    return db.scalar(select(ProjectMember.role).where(
        ProjectMember.project_id == project.id, ProjectMember.user_id == user_id,
        ProjectMember.status == "active",
    )) or "none"


def _require_project_role(db: Session, project: AuditProject, user_id, allowed: set[str]) -> None:
    role = _project_role(db, project, user_id)
    if role != "owner" and role not in allowed:
        raise HTTPException(status_code=403, detail="当前项目角色无权执行该操作")


def _accessible_project_ids(db: Session, user_id) -> list:
    owned = list(db.scalars(select(AuditProject.id).where(AuditProject.owner_id == user_id)).all())
    shared = list(db.scalars(select(ProjectMember.project_id).where(
        ProjectMember.user_id == user_id, ProjectMember.status == "active",
    )).all())
    return list(dict.fromkeys([*owned, *shared]))


def _analysis(db: Session, owner_id: UUID, analysis_id: UUID) -> ChangeAnalysis:
    item = db.get(ChangeAnalysis, analysis_id)
    if item is not None:
        _project(db, owner_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="审计记录不存在")
    return item


def _validate_upload(file: UploadFile, label: str) -> None:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_IMAGE_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"{label}仅支持 PNG、JPG、JPEG、TIF、TIFF")
    if file.size is not None and file.size > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"{label}超过 200MB 上传限制")


def _validate_boundary_geojson(boundary: dict | None) -> None:
    if boundary is None:
        return
    if len(json.dumps(boundary, ensure_ascii=False).encode("utf-8")) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="项目红线 GeoJSON 不能超过 5MB")
    boundary_type = boundary.get("type")
    geometries: list[dict] = []
    if boundary_type in {"Polygon", "MultiPolygon"}:
        geometries = [boundary]
    elif boundary_type == "Feature":
        geometry = boundary.get("geometry")
        if isinstance(geometry, dict):
            geometries = [geometry]
    elif boundary_type == "FeatureCollection":
        features = boundary.get("features")
        if not isinstance(features, list) or len(features) > 1000:
            raise HTTPException(status_code=400, detail="项目红线 FeatureCollection 格式无效或要素超过 1000 个")
        geometries = [feature.get("geometry") for feature in features if isinstance(feature, dict) and isinstance(feature.get("geometry"), dict)]
        if len(geometries) != len(features):
            raise HTTPException(status_code=400, detail="项目红线包含缺失 geometry 的要素")
    else:
        raise HTTPException(status_code=400, detail="项目红线必须是 Polygon、MultiPolygon、Feature 或 FeatureCollection")
    if not geometries or any(value.get("type") not in {"Polygon", "MultiPolygon"} for value in geometries):
        raise HTTPException(status_code=400, detail="项目红线只能包含 Polygon 或 MultiPolygon 几何")
    if any(not isinstance(value.get("coordinates"), list) or not value.get("coordinates") for value in geometries):
        raise HTTPException(status_code=400, detail="项目红线坐标为空或格式无效")


def _delete_storage_objects(*keys: str | None) -> None:
    storage = get_storage_client()
    for object_key in keys:
        if not object_key:
            continue
        try:
            storage.delete(object_key)
        except Exception:
            logger.warning("Failed to clean storage object %s", object_key, exc_info=True)


def _emit_job_outcome(db: Session, job: ChangeAnalysisJob, outcome: str) -> None:
    """把任务终态写入审计和收件箱；同一终态重复调用不会重复投递。"""
    action = f"analysis_job.{outcome}"
    existing = db.scalar(select(ProjectAuditEvent.id).where(
        ProjectAuditEvent.project_id == job.project_id,
        ProjectAuditEvent.action == action,
        ProjectAuditEvent.entity_id == str(job.id),
    ).limit(1))
    if existing is not None:
        return
    labels = {"completed": "分析完成", "failed": "分析失败", "cancelled": "分析已取消"}
    severity = {"completed": "info", "failed": "high", "cancelled": "medium"}[outcome]
    label = labels[outcome]
    detail = job.error_message if outcome == "failed" else f"{job.before_date} → {job.after_date}"
    log_project_action(
        db, project_id=job.project_id, actor=None, action=action,
        entity_type="analysis_job", entity_id=str(job.id),
        summary=f"{label}：{detail or ''}",
        payload={"status": job.status, "analysis_id": str(job.analysis_id) if job.analysis_id else None},
    )
    notify_project_participants(
        db, job.project, label, detail or label, severity=severity,
        notification_type="analysis_job", entity_type="analysis_job", entity_id=str(job.id),
        roles={"manager", "analyst", "reviewer"},
    )


def _commit_job_outcome(db: Session, job: ChangeAnalysisJob, outcome: str) -> None:
    """终态先可靠落库，再独立投递审计通知，避免通知故障反转任务结果。"""
    db.commit()
    try:
        _emit_job_outcome(db, job, outcome)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to emit outcome for change-analysis job %s", job.id)


def _run_analysis_job(project_id: UUID, owner_id: UUID, before_key: str, after_key: str, before_filename: str, after_filename: str, before_date: str, after_date: str, pixel_size_m: float, min_patch_area_m2: float) -> dict:
    """在线程池中使用独立数据库会话执行 CPU 密集型推理。"""
    worker_db = SessionLocal()
    try:
        project = worker_db.get(AuditProject, project_id)
        if project is None:
            raise ValueError("审计项目不存在或已被删除")
        item = change_audit_service.run(worker_db, project, before_key, after_key, before_filename, after_filename, before_date, after_date, pixel_size_m, min_patch_area_m2)
        return change_audit_service.serialize_analysis(item)
    finally:
        worker_db.close()


def _execute_persistent_job(job_id: UUID) -> None:
    """在响应返回后执行任务，并将阶段、结果或错误持续写入数据库。"""
    worker_db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        claimed = worker_db.execute(
            update(ChangeAnalysisJob)
            .where(ChangeAnalysisJob.id == job_id, ChangeAnalysisJob.status == "queued")
            .values(
                status="running", progress=5, stage="准备分析", error_message=None,
                started_at=now, completed_at=None,
            )
            .execution_options(synchronize_session=False)
        )
        worker_db.commit()
        if claimed.rowcount != 1:
            return
        job = worker_db.get(ChangeAnalysisJob, job_id)
        if job is None:
            return
        project = worker_db.get(AuditProject, job.project_id)
        if project is None:
            job.status = "failed"
            job.stage = "项目不存在"
            job.error_message = "项目已被删除，无法继续处理。"
            job.completed_at = datetime.now(timezone.utc)
            _commit_job_outcome(worker_db, job, "failed")
            return

        def update_progress(progress: int, stage_name: str) -> None:
            worker_db.refresh(job)
            if job.status in {"cancelling", "cancelled"}:
                raise _JobCancelled("用户已取消分析任务")
            job.progress = max(job.progress, min(99, progress))
            job.stage = stage_name
            worker_db.commit()

        analysis = change_audit_service.run(
            worker_db,
            project,
            job.before_image_key,
            job.after_image_key,
            job.before_filename,
            job.after_filename,
            job.before_date,
            job.after_date,
            job.pixel_size_m,
            job.min_patch_area_m2,
            progress_callback=update_progress,
        )
        worker_db.refresh(job)
        cancellation_arrived_after_commit = job.status in {"cancelling", "cancelled"}
        job.analysis_id = analysis.id
        job.status = "completed"
        job.progress = 100
        job.stage = "分析已完成（取消请求到达过晚）" if cancellation_arrived_after_commit else "分析完成"
        job.completed_at = datetime.now(timezone.utc)
        _commit_job_outcome(worker_db, job, "completed")
    except Exception as exc:
        worker_db.rollback()
        job = worker_db.get(ChangeAnalysisJob, job_id)
        if job is not None:
            cancelled = isinstance(exc, _JobCancelled)
            job.status = "cancelled" if cancelled else "failed"
            job.stage = "任务已取消" if cancelled else "处理失败"
            job.error_message = None if cancelled else (str(exc)[:4000] or "分析过程中发生未知错误")
            job.completed_at = datetime.now(timezone.utc)
            _commit_job_outcome(worker_db, job, "cancelled" if cancelled else "failed")
        if not isinstance(exc, _JobCancelled):
            logger.exception("Change-analysis job %s failed", job_id)
    finally:
        worker_db.close()


def dispatch_next_queued_analysis_job() -> bool:
    """Run the oldest durable job; the conditional claim makes this multi-worker safe."""
    dispatcher_db = SessionLocal()
    try:
        abandoned_before = datetime.now(timezone.utc) - timedelta(hours=2)
        abandoned = list(dispatcher_db.scalars(
            select(ChangeAnalysisJob).where(
                ChangeAnalysisJob.status == "queued",
                ChangeAnalysisJob.updated_at < abandoned_before,
                (ChangeAnalysisJob.before_image_key == "") | (ChangeAnalysisJob.after_image_key == ""),
            )
        ).all())
        for item in abandoned:
            changed = dispatcher_db.execute(
                update(ChangeAnalysisJob)
                .where(
                    ChangeAnalysisJob.id == item.id,
                    ChangeAnalysisJob.status == "queued",
                    ChangeAnalysisJob.updated_at < abandoned_before,
                    (ChangeAnalysisJob.before_image_key == "") | (ChangeAnalysisJob.after_image_key == ""),
                )
                .values(
                    status="failed", stage="上传中断",
                    error_message="影像上传阶段超过两小时未完成，请重新提交两期影像。",
                    completed_at=datetime.now(timezone.utc),
                )
                .execution_options(synchronize_session=False)
            )
            dispatcher_db.commit()
            if changed.rowcount == 1:
                _delete_storage_objects(item.before_image_key, item.after_image_key)
        job_id = dispatcher_db.scalar(
            select(ChangeAnalysisJob.id)
            .where(
                ChangeAnalysisJob.status == "queued",
                ChangeAnalysisJob.before_image_key != "",
                ChangeAnalysisJob.after_image_key != "",
            )
            .order_by(ChangeAnalysisJob.created_at, ChangeAnalysisJob.id)
            .limit(1)
        )
    finally:
        dispatcher_db.close()
    if job_id is None:
        return False
    _execute_persistent_job(job_id)
    return True


def _owned_job(db: Session, owner_id: UUID, job_id: UUID) -> ChangeAnalysisJob:
    item = db.get(ChangeAnalysisJob, job_id)
    if item is not None:
        _project(db, owner_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="分析任务不存在")
    return item


def _project_has_active_job(db: Session, project_id: UUID) -> bool:
    return db.scalar(
        select(ChangeAnalysisJob.id).where(
            ChangeAnalysisJob.project_id == project_id,
            ChangeAnalysisJob.status.in_({"queued", "running", "cancelling"}),
        ).limit(1)
    ) is not None


def _project_payload(db: Session, user_id, project: AuditProject, include_analyses: bool = False) -> dict:
    data = change_audit_service.serialize_project(project, include_analyses=include_analyses)
    data["collaboration_role"] = _project_role(db, project, user_id)
    data["is_owner"] = project.owner_id == user_id
    return data


@router.get("/projects")
def list_projects(current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    ids = _accessible_project_ids(db, current_user.id)
    items = db.scalars(select(AuditProject).where(AuditProject.id.in_(ids)).order_by(AuditProject.created_at.desc())).all()
    analyses = [analysis for project in items for analysis in project.analyses]
    effective_summaries = [change_audit_service.serialize_analysis(item, details=False)["summary"] for item in analyses]
    overview = {
        "project_count": len(items),
        "analysis_count": len(analyses),
        "pending_review_count": sum((item.review_status or "pending") == "pending" for item in analyses),
        "high_risk_patch_count": sum(summary.get("effective_high_risk_patch_count", summary.get("high_risk_patch_count", 0)) for summary in effective_summaries),
        "changed_area_m2": round(sum(summary.get("effective_matrix_changed_area_m2", summary.get("changed_area_m2", 0)) for summary in effective_summaries), 2),
        "active_job_count": sum(job.status in {"queued", "running", "cancelling"} for project in items for job in project.analysis_jobs),
    }
    return {"success": True, "items": [_project_payload(db, current_user.id, item) for item in items], "overview": overview}


@router.post("/projects")
def create_project(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    name: str = Form(...),
    description: str = Form(""),
    location: str = Form(""),
    boundary_geojson: str = Form(""),
):
    if not name.strip():
        raise HTTPException(status_code=400, detail="项目名称不能为空")
    if len(name.strip()) > 120 or len(description) > 10_000 or len(location) > 255:
        raise HTTPException(status_code=400, detail="项目名称、说明或位置超过长度限制")
    if len(boundary_geojson.encode("utf-8")) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="项目红线 GeoJSON 不能超过 5MB")
    boundary = None
    if boundary_geojson.strip():
        try:
            boundary = json.loads(boundary_geojson)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="项目红线不是有效的 GeoJSON") from exc
        if not isinstance(boundary, dict):
            raise HTTPException(status_code=400, detail="项目红线必须是 GeoJSON 对象")
        _validate_boundary_geojson(boundary)
    item = AuditProject(owner_id=current_user.id, name=name.strip(), description=description.strip() or None, location=location.strip() or None, boundary_geojson=boundary)
    db.add(item)
    db.flush()
    log_project_action(db, project_id=item.id, actor=current_user, action="project.created", entity_type="project", entity_id=str(item.id), summary=f"创建审计与治理项目 {item.name}")
    db.commit()
    db.refresh(item)
    return {"success": True, "data": _project_payload(db, current_user.id, item)}


@router.get("/projects/{project_id}")
def project_detail(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    return {"success": True, "data": _project_payload(db, current_user.id, _project(db, current_user.id, project_id), include_analyses=True)}


@router.put("/projects/{project_id}")
def update_project(project_id: UUID, body: ProjectUpdate, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _project(db, current_user.id, project_id)
    _require_project_role(db, item, current_user.id, {"manager"})
    _validate_boundary_geojson(body.boundary_geojson)
    item.name = body.name.strip()
    item.description = body.description.strip() or None
    item.location = body.location.strip() or None
    item.boundary_geojson = body.boundary_geojson
    log_project_action(db, project_id=item.id, actor=current_user, action="project.updated", entity_type="project", entity_id=str(item.id), summary=f"更新项目设置 {item.name}")
    db.commit()
    db.refresh(item)
    return {"success": True, "message": "项目已更新", "data": _project_payload(db, current_user.id, item, include_analyses=True)}


@router.delete("/projects/{project_id}")
async def delete_project(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    job_key = ("project", str(project_id))
    async with _active_jobs_guard:
        if job_key in _active_analysis_jobs:
            raise HTTPException(status_code=409, detail="分析正在运行，暂时不能删除该项目")
    item = _project(db, current_user.id, project_id)
    if item.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="只有项目所有者可以删除项目")
    if _project_has_active_job(db, project_id):
        raise HTTPException(status_code=409, detail="分析正在运行，暂时不能删除该项目")
    object_keys = change_audit_service.project_asset_keys(item)
    db.delete(item)
    db.commit()
    failed_keys = change_audit_service.delete_storage_keys(object_keys)
    return {
        "success": True,
        "message": "项目及其审计记录已删除" if not failed_keys else "项目记录已删除，少量存储对象等待生命周期清理",
        "storage_cleanup_pending": len(failed_keys),
    }


@router.post("/projects/{project_id}/analysis-jobs", status_code=status.HTTP_202_ACCEPTED)
async def create_analysis_job(
    project_id: UUID,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    before_file: UploadFile = File(...),
    after_file: UploadFile = File(...),
    before_date: str = Form(...),
    after_date: str = Form(...),
    pixel_size_m: float = Form(0.5),
    min_patch_area_m2: float = Form(20.0),
):
    project = _project(db, current_user.id, project_id)
    _require_project_role(db, project, current_user.id, {"manager", "analyst"})
    if before_date >= after_date:
        raise HTTPException(status_code=400, detail="后期影像日期必须晚于前期影像")
    if pixel_size_m <= 0 or min_patch_area_m2 < 0:
        raise HTTPException(status_code=400, detail="像元分辨率必须大于0，最小斑块面积不能小于0")
    _validate_upload(before_file, "前期影像")
    _validate_upload(after_file, "后期影像")
    storage = get_storage_client()
    before_key: str | None = None
    after_key: str | None = None
    async with _active_jobs_guard:
        if _project_has_active_job(db, project_id) or ("project", str(project_id)) in _active_analysis_jobs:
            raise HTTPException(status_code=409, detail="该项目已有分析任务正在运行，请勿重复提交")
        job = ChangeAnalysisJob(
            project_id=project_id, status="queued", progress=0, stage="上传影像",
            before_date=before_date, after_date=after_date,
            before_filename=before_file.filename or "before", after_filename=after_file.filename or "after",
            before_image_key="", after_image_key="", pixel_size_m=pixel_size_m,
            min_patch_area_m2=min_patch_area_m2,
        )
        db.add(job)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="该项目已有分析任务正在运行，请勿重复提交") from exc
        db.refresh(job)
    try:
        before_key, _ = await save_upload_to_storage(before_file, max_bytes=MAX_UPLOAD_BYTES)
        job.before_image_key = before_key
        db.commit()
        after_key, _ = await save_upload_to_storage(after_file, max_bytes=MAX_UPLOAD_BYTES)
        job.after_image_key = after_key
        job.stage = "等待处理"
        log_project_action(db, project_id=project_id, actor=current_user, action="analysis_job.submitted", entity_type="analysis_job", entity_id=str(job.id), summary=f"提交双时相分析任务：{before_date} → {after_date}")
        db.commit()
        db.refresh(job)
    except asyncio.CancelledError:
        db.rollback()
        persisted_job = db.get(ChangeAnalysisJob, job.id)
        if persisted_job is not None:
            db.delete(persisted_job)
            db.commit()
        _delete_storage_objects(before_key, after_key)
        raise
    except Exception as exc:
        db.rollback()
        persisted_job = db.get(ChangeAnalysisJob, job.id)
        if persisted_job is not None:
            db.delete(persisted_job)
            db.commit()
        _delete_storage_objects(before_key, after_key)
        if isinstance(exc, ValueError) and "上传文件超过" in str(exc):
            raise HTTPException(status_code=413, detail="上传影像超过 200MB 限制") from exc
        raise

    background_tasks.add_task(_execute_persistent_job, job.id)
    return {
        "success": True,
        "message": "分析任务已提交，可以离开页面后稍后查看结果",
        "data": change_audit_service.serialize_job(job),
    }


@router.get("/analysis-jobs/{job_id}")
def analysis_job_detail(
    job_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    job = _owned_job(db, current_user.id, job_id)
    return {"success": True, "data": change_audit_service.serialize_job(job, include_result=True)}


@router.post("/analysis-jobs/{job_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry_analysis_job(
    job_id: UUID,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    job = _owned_job(db, current_user.id, job_id)
    _require_project_role(db, job.project, current_user.id, {"manager", "analyst"})
    if job.status not in {"failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="只有失败、中断或已取消的任务可以重试")
    storage = get_storage_client()
    if not storage.exists(job.before_image_key) or not storage.exists(job.after_image_key):
        raise HTTPException(status_code=410, detail="原始上传文件已不存在，请重新提交两期影像")
    job_key = ("project", str(job.project_id))
    async with _active_jobs_guard:
        if _project_has_active_job(db, job.project_id) or job_key in _active_analysis_jobs:
            raise HTTPException(status_code=409, detail="该项目已有分析任务正在运行")
        job.status = "queued"
        job.progress = 0
        job.stage = "等待重试"
        job.error_message = None
        job.started_at = None
        job.completed_at = None
        log_project_action(db, project_id=job.project_id, actor=current_user, action="analysis_job.retried", entity_type="analysis_job", entity_id=str(job.id), summary="重新提交失败或取消的分析任务")
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="该项目已有分析任务正在运行") from exc
    db.refresh(job)
    background_tasks.add_task(_execute_persistent_job, job.id)
    return {"success": True, "message": "任务已重新提交", "data": change_audit_service.serialize_job(job)}


@router.post("/analysis-jobs/{job_id}/cancel")
def cancel_analysis_job(
    job_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    job = _owned_job(db, current_user.id, job_id)
    _require_project_role(db, job.project, current_user.id, {"manager", "analyst"})
    terminal = False
    changed = db.execute(
        update(ChangeAnalysisJob)
        .where(ChangeAnalysisJob.id == job.id, ChangeAnalysisJob.status == "queued")
        .values(status="cancelled", stage="任务已取消", completed_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount == 1:
        terminal = True
    else:
        changed = db.execute(
            update(ChangeAnalysisJob)
            .where(ChangeAnalysisJob.id == job.id, ChangeAnalysisJob.status == "running")
            .values(status="cancelling", stage="正在安全停止")
            .execution_options(synchronize_session=False)
        )
    db.expire_all()
    job = db.get(ChangeAnalysisJob, job_id)
    if changed.rowcount != 1 and job is not None and job.status == "cancelling":
        return {"success": True, "message": "任务正在停止", "data": change_audit_service.serialize_job(job)}
    if changed.rowcount != 1 or job is None:
        raise HTTPException(status_code=409, detail="当前任务状态不能取消")
    log_project_action(db, project_id=job.project_id, actor=current_user, action="analysis_job.cancel_requested", entity_type="analysis_job", entity_id=str(job.id), summary=f"请求取消分析任务（{job.status}）")
    if terminal:
        _emit_job_outcome(db, job, "cancelled")
    db.commit()
    db.refresh(job)
    return {"success": True, "message": "已提交取消请求", "data": change_audit_service.serialize_job(job)}


@router.post("/projects/{project_id}/analyses")
async def create_analysis(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    before_file: UploadFile = File(...),
    after_file: UploadFile = File(...),
    before_date: str = Form(...),
    after_date: str = Form(...),
    pixel_size_m: float = Form(0.5),
    min_patch_area_m2: float = Form(20.0),
):
    project = _project(db, current_user.id, project_id)
    _require_project_role(db, project, current_user.id, {"manager", "analyst"})
    if before_date >= after_date:
        raise HTTPException(status_code=400, detail="后期影像日期必须晚于前期影像")
    if pixel_size_m <= 0 or min_patch_area_m2 < 0:
        raise HTTPException(status_code=400, detail="像元分辨率必须大于0，最小斑块面积不能小于0")
    _validate_upload(before_file, "前期影像")
    _validate_upload(after_file, "后期影像")
    if _project_has_active_job(db, project_id):
        raise HTTPException(status_code=409, detail="该项目已有后台分析任务正在运行，请勿重复提交")
    job_key = ("project", str(project_id))
    async with _active_jobs_guard:
        if job_key in _active_analysis_jobs:
            raise HTTPException(status_code=409, detail="该项目已有分析任务正在运行，请勿重复提交")
        _active_analysis_jobs.add(job_key)
    storage = get_storage_client()
    before_key: str | None = None
    after_key: str | None = None
    try:
        before_key, _ = await save_upload_to_storage(before_file, max_bytes=MAX_UPLOAD_BYTES)
        after_key, _ = await save_upload_to_storage(after_file, max_bytes=MAX_UPLOAD_BYTES)
        data = await run_in_threadpool(
            _run_analysis_job,
            project_id, current_user.id, before_key, after_key,
            before_file.filename or "before", after_file.filename or "after",
            before_date, after_date, pixel_size_m, min_patch_area_m2,
        )
        log_project_action(db, project_id=project_id, actor=current_user, action="analysis.completed", entity_type="analysis", entity_id=data.get("id"), summary=f"完成双时相变化审计：{before_date} → {after_date}")
        db.commit()
        return {"success": True, "message": "双时相变化审计完成", "data": data}
    except asyncio.CancelledError:
        _delete_storage_objects(before_key, after_key)
        raise
    except ValueError as exc:
        _delete_storage_objects(before_key, after_key)
        status_code = 413 if "上传文件超过" in str(exc) else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    except RuntimeError as exc:
        _delete_storage_objects(before_key, after_key)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception:
        _delete_storage_objects(before_key, after_key)
        raise
    finally:
        async with _active_jobs_guard:
            _active_analysis_jobs.discard(job_key)


@router.get("/analyses/{analysis_id}")
def analysis_detail(analysis_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _analysis(db, current_user.id, analysis_id)
    return {"success": True, "data": change_audit_service.serialize_analysis(item)}


@router.put("/analyses/{analysis_id}/review")
def review_analysis(analysis_id: UUID, body: ReviewUpdate, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    if body.status not in {"pending", "approved", "rejected"}:
        raise HTTPException(status_code=400, detail="复核状态只能是 pending、approved 或 rejected")
    item = _analysis(db, current_user.id, analysis_id)
    _require_project_role(db, item.project, current_user.id, {"manager", "reviewer"})
    previous_status = item.review_status or "pending"
    actor_name = current_user.nickname or current_user.username
    item.review_status = body.status
    item.review_comment = body.comment.strip() or None
    item.reviewed_by_name = actor_name
    item.reviewed_at = datetime.now(timezone.utc)
    db.add(AnalysisReviewEvent(
        analysis_id=item.id,
        actor_id=current_user.id,
        actor_name=actor_name,
        previous_status=previous_status,
        new_status=body.status,
        comment=body.comment.strip() or None,
    ))
    log_project_action(db, project_id=item.project_id, actor=current_user, action="analysis.reviewed", entity_type="analysis", entity_id=str(item.id), summary=f"复核审计结论：{previous_status} → {body.status}")
    notify_project_participants(
        db, item.project, "审计结论已复核", f"{item.before_date} → {item.after_date}：{body.status}",
        notification_type="analysis", entity_type="analysis", entity_id=str(item.id), roles={"manager", "analyst", "reviewer"},
    )
    db.commit()
    db.refresh(item)
    return {"success": True, "message": "复核意见已保存", "data": change_audit_service.serialize_analysis(item)}


@router.post("/analyses/{analysis_id}/patches/{patch_id}/corrections")
def correct_patch(
    analysis_id: UUID,
    patch_id: int,
    body: PatchCorrectionUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if body.risk_level not in {"low", "medium", "high"}:
        raise HTTPException(status_code=400, detail="风险等级只能是 low、medium 或 high")
    item = _analysis(db, current_user.id, analysis_id)
    _require_project_role(db, item.project, current_user.id, {"manager", "analyst", "reviewer"})
    # 锁定分析记录，确保同一斑块的纠错版本号不会被并发请求重复占用。
    item = db.scalar(select(ChangeAnalysis).where(ChangeAnalysis.id == analysis_id).with_for_update()) or item
    original = next((patch for patch in (item.patches or []) if int(patch.get("id", -1)) == patch_id), None)
    if original is None:
        raise HTTPException(status_code=404, detail="变化斑块不存在")

    existing = [value for value in item.patch_corrections if value.patch_id == patch_id]
    version = max((value.version for value in existing), default=0) + 1
    same_class = body.from_id == body.to_id
    risk_level = "low" if same_class else body.risk_level
    corrected_values = {
        "from_id": body.from_id,
        "from_name_cn": CLASS_INFO[body.from_id][1],
        "to_id": body.to_id,
        "to_name_cn": CLASS_INFO[body.to_id][1],
        "risk_level": risk_level,
        "risk_reason": "人工确认未发生地类变化" if same_class else "人工复核调整",
        "dismissed": same_class,
    }
    correction = PatchCorrection(
        analysis_id=item.id,
        patch_id=patch_id,
        version=version,
        actor_id=current_user.id,
        actor_name=current_user.nickname or current_user.username,
        original_values={
            "from_id": original.get("from_id"),
            "from_name_cn": original.get("from_name_cn"),
            "to_id": original.get("to_id"),
            "to_name_cn": original.get("to_name_cn"),
            "risk_level": original.get("risk_level"),
        },
        corrected_values=corrected_values,
        note=body.note.strip() or None,
    )
    db.add(correction)
    item.review_status = "pending"
    item.review_comment = "斑块判读已调整，等待重新确认。"
    item.reviewed_by_name = current_user.nickname or current_user.username
    item.reviewed_at = datetime.now(timezone.utc)
    log_project_action(db, project_id=item.project_id, actor=current_user, action="analysis.patch_corrected", entity_type="patch_correction", entity_id=f"{item.id}:{patch_id}:v{version}", summary=f"纠正审计斑块 #{patch_id}（版本 {version}）")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该斑块刚被其他人员更新，请刷新后重试") from exc
    db.refresh(item)
    return {
        "success": True,
        "message": "斑块纠错已保存，原始判读和历史版本均已保留",
        "data": change_audit_service.serialize_analysis(item),
    }


@router.get("/analyses/{analysis_id}/evidence.zip")
def download_evidence(analysis_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _analysis(db, current_user.id, analysis_id)
    payload = change_audit_service.evidence_zip(item)
    return StreamingResponse(io.BytesIO(payload), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="audit_{item.id}.zip"'})


@router.get("/analyses/{analysis_id}/report.pdf")
def download_report(analysis_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _analysis(db, current_user.id, analysis_id)
    payload = change_audit_service.report_pdf(item)
    return StreamingResponse(io.BytesIO(payload), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="audit_{item.id}.pdf"'})
