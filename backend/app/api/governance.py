from __future__ import annotations

import hashlib
import hmac
import csv
import io
import json
import logging
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.core.deps import get_current_user
from app.config import settings
from app.db.models import (
    AuditProject,
    CaseEvidence,
    ChangeAnalysis,
    ChangeAnalysisJob,
    ComplianceIndicator,
    FieldWorkOrder,
    GovernanceCase,
    GovernanceNotification,
    IndicatorObservation,
    LandAsset,
    MonitoringPlan,
    PolicyRule,
    ProjectAuditEvent,
    ProjectMember,
    ProjectRetentionPolicy,
    ProgramCaseLink,
    ProgramFinanceEntry,
    ProgramMilestone,
    RemediationProgram,
    StakeholderReport,
    RegulatoryDocument,
    User,
)
from app.db.session import get_db
from app.services.governance_service import (
    CASE_STATUS_FLOW,
    actor_name,
    append_ledger_event,
    create_case,
    create_case_idempotently,
    dashboard,
    duplicate_stakeholder_reports,
    evaluate_rule,
    ingest_analysis_signals,
    indicator_status,
    log_project_action,
    make_stakeholder_report_number,
    make_work_order_number,
    notify,
    notify_project_participants,
    mask_contact,
    plan_inspection_route,
    project_insights,
    program_finance_violation,
    remediation_portfolio,
    remediation_completion_blockers,
    serialize_asset,
    serialize_case,
    serialize_evidence,
    serialize_indicator,
    serialize_monitoring_plan,
    serialize_notification,
    serialize_member,
    serialize_project_audit_event,
    serialize_regulatory_document,
    serialize_retention_policy,
    serialize_remediation_program,
    serialize_rule,
    serialize_work_order,
    serialize_stakeholder_report,
    simulate_governance_capacity,
    stakeholder_privacy_violation,
    transition_case,
    utc_now,
    verify_ledger,
)
from app.storage.factory import get_storage_client
from app.storage.path_builder import PathBuilder
from app.utils.archive_utils import sha256_file, sha256_zip_entry, unsafe_zip_name
from app.utils.file_utils import read_upload_limited


router = APIRouter(prefix="/governance", tags=["governance"])
MAX_EVIDENCE_BYTES = 50 * 1024 * 1024
logger = logging.getLogger(__name__)


def _safe_delete_object(storage, object_key: str | None) -> bool:
    if not object_key:
        return True
    try:
        storage.delete(object_key)
        return True
    except Exception:
        logger.warning("Storage object cleanup deferred for %s", object_key, exc_info=True)
        return False


def _remove_temporary_archive(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except Exception:
        logger.warning("Temporary archive cleanup deferred for %s", path, exc_info=True)


class AssetInput(BaseModel):
    code: str = Field(..., min_length=1, max_length=80)
    name: str = Field(..., min_length=1, max_length=160)
    asset_type: str = Field(default="parcel", max_length=40)
    current_use: str | None = Field(default=None, max_length=80)
    planned_use: str | None = Field(default=None, max_length=80)
    area_m2: float = Field(default=0, ge=0)
    geometry: dict | None = None
    owner_name: str | None = Field(default=None, max_length=120)
    responsible_name: str | None = Field(default=None, max_length=120)
    responsible_phone: str | None = Field(default=None, max_length=40)
    contract_start: str | None = Field(default=None, max_length=20)
    contract_end: str | None = Field(default=None, max_length=20)
    status: str = Field(default="active", max_length=30)
    tags: list[str] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)


class RuleInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    category: str = Field(default="compliance", max_length=50)
    conditions: list[dict[str, Any]] = Field(default_factory=list)
    match_mode: str = "all"
    severity: str = "medium"
    score: int = Field(default=50, ge=0, le=100)
    sla_hours: int = Field(default=72, ge=1, le=8760)
    auto_create_case: bool = True
    enabled: bool = True


class RuleTestInput(BaseModel):
    signal: dict[str, Any]


class CaseInput(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    asset_id: UUID | None = None
    source: str = Field(default="manual", max_length=40)
    source_ref: str | None = Field(default=None, max_length=120)
    category: str = Field(default="other", max_length=50)
    priority: str = "medium"
    risk_score: int | None = Field(default=None, ge=0, le=100)
    risk_explanation: list[str] = Field(default_factory=list)
    assignee_name: str | None = Field(default=None, max_length=100)
    due_at: datetime | None = None
    location_text: str | None = Field(default=None, max_length=255)
    geometry: dict | None = None


class CaseTransitionInput(BaseModel):
    status: str
    comment: str = Field(default="", max_length=3000)
    assignee_name: str | None = Field(default=None, max_length=100)
    resolution: str | None = Field(default=None, max_length=5000)


class WorkOrderInput(BaseModel):
    title: str = Field(..., min_length=1, max_length=180)
    order_type: str = Field(default="inspection", max_length=30)
    assignee_name: str = Field(..., min_length=1, max_length=100)
    scheduled_at: datetime | None = None
    checklist: list[dict[str, Any]] = Field(default_factory=list)


class WorkOrderUpdate(BaseModel):
    status: str
    findings: str = Field(default="", max_length=5000)
    checklist: list[dict[str, Any]] = Field(default_factory=list)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    accuracy_m: float | None = Field(default=None, ge=0)


class BulkCaseActionInput(BaseModel):
    case_ids: list[UUID] = Field(..., min_length=1, max_length=200)
    action: str
    target_status: str | None = None
    assignee_name: str | None = Field(default=None, max_length=100)
    priority: str | None = None
    due_at: datetime | None = None
    comment: str = Field(default="", max_length=3000)
    resolution: str | None = Field(default=None, max_length=5000)
    dry_run: bool = False


class MonitoringPlanInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    source_type: str = Field(default="manual_upload", max_length=40)
    cadence_days: int = Field(default=30, ge=1, le=3650)
    enabled: bool = True
    next_run_at: datetime | None = None
    thresholds: dict[str, Any] = Field(default_factory=dict)
    recipients: list[str] = Field(default_factory=list)


class MemberInput(BaseModel):
    account: str = Field(..., min_length=1, max_length=100)
    role: str = "viewer"


class MemberRoleInput(BaseModel):
    role: str


class IndicatorInput(BaseModel):
    code: str = Field(..., min_length=1, max_length=80)
    name: str = Field(..., min_length=1, max_length=160)
    category: str = Field(default="land_control", max_length=50)
    unit: str = Field(..., min_length=1, max_length=30)
    direction: str = "max"
    target_value: float
    warning_value: float | None = None
    period: str | None = Field(default=None, max_length=40)
    responsible_name: str | None = Field(default=None, max_length=100)
    description: str = Field(default="", max_length=2000)
    auto_create_case: bool = True
    enabled: bool = True


class IndicatorObservationInput(BaseModel):
    value: float
    observed_at: datetime | None = None
    source: str = Field(default="manual", max_length=50)
    note: str = Field(default="", max_length=2000)


class RetentionPolicyInput(BaseModel):
    evidence_retention_days: int = Field(default=2555, ge=30, le=36500)
    source_imagery_retention_days: int = Field(default=1095, ge=30, le=36500)
    closed_case_archive_days: int = Field(default=180, ge=1, le=36500)
    retain_audit_log_forever: bool = True
    legal_hold: bool = False
    legal_hold_reason: str = Field(default="", max_length=2000)


class RemediationProgramInput(BaseModel):
    code: str = Field(..., min_length=1, max_length=80)
    name: str = Field(..., min_length=1, max_length=180)
    program_type: str = Field(default="remediation", max_length=50)
    status: str = "planned"
    manager_name: str = Field(..., min_length=1, max_length=100)
    budget_amount: float = Field(default=0, ge=0, le=1_000_000_000_000)
    target_area_m2: float = Field(default=0, ge=0)
    start_at: datetime | None = None
    due_at: datetime | None = None
    objective: str = Field(default="", max_length=5000)


class ProgramCaseLinkInput(BaseModel):
    case_ids: list[UUID] = Field(..., min_length=1, max_length=500)


class ProgramMilestoneInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=180)
    status: str = "pending"
    weight: int = Field(default=10, ge=0, le=100)
    due_at: datetime | None = None
    note: str = Field(default="", max_length=3000)
    sort_order: int = Field(default=0, ge=0, le=10000)


class ProgramFinanceInput(BaseModel):
    entry_type: str
    amount: float = Field(..., gt=0, le=1_000_000_000_000)
    occurred_at: datetime | None = None
    vendor_name: str | None = Field(default=None, max_length=180)
    reference_no: str | None = Field(default=None, max_length=120)
    description: str = Field(..., min_length=1, max_length=500)


class CapacityScenarioInput(BaseModel):
    horizon_weeks: int = Field(default=12, ge=1, le=104)
    available_staff: float = Field(default=3, ge=0, le=10000)
    productive_hours_per_staff_week: float = Field(default=24, gt=0, le=168)
    average_effort_hours_per_case: float = Field(default=12, gt=0, le=10000)
    incoming_cases_per_week: float | None = Field(default=None, ge=0, le=1_000_000)
    target_backlog: int = Field(default=0, ge=0, le=1_000_000)


class StakeholderReportInput(BaseModel):
    channel: str = Field(default="hotline", max_length=30)
    reporter_type: str = Field(default="citizen", max_length=30)
    reporter_alias: str | None = Field(default=None, max_length=100)
    contact: str | None = Field(default=None, max_length=200)
    privacy_consent: bool = False
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1, max_length=10000)
    category: str = Field(default="other", max_length=50)
    priority: str = "medium"
    location_text: str | None = Field(default=None, max_length=255)
    geometry: dict | None = None
    submitted_at: datetime | None = None


class StakeholderTriageInput(BaseModel):
    status: str
    priority: str | None = None
    triage_note: str = Field(default="", max_length=5000)
    duplicate_of_id: UUID | None = None


def _accessible_project_ids(db: Session, user_id) -> list:
    owned = list(db.scalars(select(AuditProject.id).where(AuditProject.owner_id == user_id)).all())
    shared = list(db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user_id, ProjectMember.status == "active")).all())
    return list(dict.fromkeys([*owned, *shared]))


def _project(db: Session, user_id, project_id: UUID) -> AuditProject:
    item = db.get(AuditProject, project_id)
    if item is not None and item.owner_id != user_id:
        membership = db.scalar(select(ProjectMember.id).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id, ProjectMember.status == "active"))
        if membership is None:
            item = None
    if item is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    return item


def _project_role(db: Session, project: AuditProject, user_id) -> str:
    if project.owner_id == user_id:
        return "owner"
    role = db.scalar(select(ProjectMember.role).where(ProjectMember.project_id == project.id, ProjectMember.user_id == user_id, ProjectMember.status == "active"))
    return role or "none"


def _require_role(db: Session, project: AuditProject, user_id, allowed: set[str]) -> str:
    role = _project_role(db, project, user_id)
    if role not in allowed and role != "owner":
        raise HTTPException(status_code=403, detail="当前项目角色无权执行该操作")
    return role


def _asset(db: Session, user_id, asset_id: UUID) -> LandAsset:
    item = db.get(LandAsset, asset_id)
    if item is not None:
        _project(db, user_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="空间资产不存在")
    return item


def _rule(db: Session, user_id, rule_id: UUID) -> PolicyRule:
    item = db.get(PolicyRule, rule_id)
    if item is not None:
        _project(db, user_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="治理规则不存在")
    return item


def _case(db: Session, user_id, case_id: UUID) -> GovernanceCase:
    item = db.get(GovernanceCase, case_id)
    if item is not None:
        _project(db, user_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="治理案件不存在")
    return item


def _plan(db: Session, user_id, plan_id: UUID) -> MonitoringPlan:
    item = db.get(MonitoringPlan, plan_id)
    if item is not None:
        _project(db, user_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="监测计划不存在")
    return item


def _indicator(db: Session, user_id, indicator_id: UUID) -> ComplianceIndicator:
    item = db.get(ComplianceIndicator, indicator_id)
    if item is not None:
        _project(db, user_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="管控指标不存在")
    return item


def _program(db: Session, user_id, program_id: UUID) -> RemediationProgram:
    item = db.get(RemediationProgram, program_id)
    if item is not None:
        _project(db, user_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="整改专项不存在")
    return item


def _milestone(db: Session, user_id, milestone_id: UUID) -> ProgramMilestone:
    item = db.get(ProgramMilestone, milestone_id)
    if item is not None:
        _program(db, user_id, item.program_id)
    if item is None:
        raise HTTPException(status_code=404, detail="专项里程碑不存在")
    return item


def _stakeholder_report(db: Session, user_id, report_id: UUID) -> StakeholderReport:
    item = db.get(StakeholderReport, report_id)
    if item is not None:
        _project(db, user_id, item.project_id)
    if item is None:
        raise HTTPException(status_code=404, detail="社会线索不存在")
    return item


def _validate_rule(body: RuleInput) -> None:
    if body.match_mode not in {"all", "any"}:
        raise HTTPException(status_code=400, detail="规则匹配方式只能是 all 或 any")
    if body.severity not in {"low", "medium", "high", "critical"}:
        raise HTTPException(status_code=400, detail="规则等级无效")
    allowed_operators = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains", "between", "exists"}
    for index, condition in enumerate(body.conditions, start=1):
        if not str(condition.get("field", "")).strip():
            raise HTTPException(status_code=400, detail=f"第 {index} 条条件缺少字段")
        if condition.get("operator", "eq") not in allowed_operators:
            raise HTTPException(status_code=400, detail=f"第 {index} 条条件操作符不受支持")


def _nonnegative_float(value: Any) -> float:
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def _spreadsheet_safe(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    stripped = value.lstrip()
    return "'" + value if stripped.startswith(("=", "+", "-", "@")) else value


@router.get("/dashboard")
def governance_dashboard(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    project_id: UUID | None = None,
):
    accessible_ids = _accessible_project_ids(db, current_user.id)
    project_query = select(AuditProject).where(AuditProject.id.in_(accessible_ids))
    if project_id:
        project_query = project_query.where(AuditProject.id == project_id)
    projects = list(db.scalars(project_query).all())
    ids = [item.id for item in projects]
    if not ids:
        return {"success": True, "data": dashboard([], [], [], [])}
    cases = list(db.scalars(select(GovernanceCase).where(GovernanceCase.project_id.in_(ids))).all())
    assets = list(db.scalars(select(LandAsset).where(LandAsset.project_id.in_(ids))).all())
    plans = list(db.scalars(select(MonitoringPlan).where(MonitoringPlan.project_id.in_(ids))).all())
    return {"success": True, "data": dashboard(projects, cases, assets, plans)}


@router.get("/projects")
def list_governance_projects(current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    ids = _accessible_project_ids(db, current_user.id)
    items = db.scalars(select(AuditProject).where(AuditProject.id.in_(ids)).order_by(AuditProject.updated_at.desc())).all()
    return {"success": True, "items": [{
        "id": str(item.id), "name": item.name, "description": item.description,
        "location": item.location, "role": _project_role(db, item, current_user.id),
        "is_owner": item.owner_id == current_user.id, "created_at": item.created_at,
    } for item in items]}


@router.get("/projects/{project_id}/insights")
def get_project_insights(
    project_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    project = _project(db, current_user.id, project_id)
    analyses = list(db.scalars(select(ChangeAnalysis).where(ChangeAnalysis.project_id == project_id)).all())
    cases = list(db.scalars(select(GovernanceCase).where(GovernanceCase.project_id == project_id)).unique().all())
    assets = list(db.scalars(select(LandAsset).where(LandAsset.project_id == project_id)).unique().all())
    rules = list(db.scalars(select(PolicyRule).where(PolicyRule.project_id == project_id)).all())
    indicators = list(db.scalars(select(ComplianceIndicator).where(ComplianceIndicator.project_id == project_id)).unique().all())
    return {"success": True, "data": project_insights(project, analyses, cases, assets, rules, indicators)}


@router.post("/projects/{project_id}/capacity-scenario")
def run_capacity_scenario(
    project_id: UUID, body: CapacityScenarioInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer"})
    cases = list(db.scalars(select(GovernanceCase).where(GovernanceCase.project_id == project_id)).all())
    result = simulate_governance_capacity(cases, **body.model_dump())
    return {"success": True, "data": result}


REPORT_STATUSES = {"received", "triaged", "investigating", "merged", "rejected", "closed", "converted"}
REPORT_CHANNELS = {"hotline", "web", "wechat", "letter", "in_person", "government_transfer", "other"}


def _contact_fingerprint(value: str | None) -> str | None:
    normalized = "".join((value or "").strip().lower().split())
    if not normalized:
        return None
    return hmac.new(settings.jwt_secret_key.encode("utf-8"), normalized.encode("utf-8"), hashlib.sha256).hexdigest()


@router.get("/projects/{project_id}/stakeholder-reports")
def list_stakeholder_reports(
    project_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)], status: str | None = None,
    keyword: str | None = None, limit: int = Query(default=300, ge=1, le=1000),
):
    _project(db, current_user.id, project_id)
    query = select(StakeholderReport).where(StakeholderReport.project_id == project_id)
    if status: query = query.where(StakeholderReport.status == status)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        query = query.where(or_(StakeholderReport.report_no.ilike(pattern), StakeholderReport.title.ilike(pattern), StakeholderReport.description.ilike(pattern)))
    items = list(db.scalars(query.order_by(StakeholderReport.submitted_at.desc()).limit(limit)).unique().all())
    return {"success": True, "items": [serialize_stakeholder_report(item) for item in items], "total": len(items)}


@router.post("/projects/{project_id}/stakeholder-reports")
def create_stakeholder_report(
    project_id: UUID, body: StakeholderReportInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer", "inspector"})
    if body.channel not in REPORT_CHANNELS:
        raise HTTPException(status_code=400, detail="线索渠道无效")
    if body.priority not in {"low", "medium", "high", "critical"}:
        raise HTTPException(status_code=400, detail="线索优先级无效")
    privacy_violation = stakeholder_privacy_violation(body.contact, body.privacy_consent)
    if privacy_violation:
        raise HTTPException(status_code=400, detail=privacy_violation)
    submitted = body.submitted_at or utc_now()
    fingerprint = _contact_fingerprint(body.contact)
    recent_start = submitted - timedelta(days=90)
    recent = list(db.scalars(select(StakeholderReport).where(
        StakeholderReport.project_id == project_id,
        StakeholderReport.submitted_at >= recent_start,
    )).all())
    duplicates = duplicate_stakeholder_reports(
        recent, contact_fingerprint=fingerprint, title=body.title, category=body.category,
    )
    sla_hours = {"critical": 4, "high": 24, "medium": 72, "low": 168}[body.priority]
    item = StakeholderReport(
        project_id=project_id, report_no=make_stakeholder_report_number(), channel=body.channel,
        reporter_type=body.reporter_type, reporter_alias=(body.reporter_alias or "").strip() or None,
        contact_masked=mask_contact(body.contact), contact_fingerprint=fingerprint,
        privacy_consent=body.privacy_consent, title=body.title.strip(), description=body.description.strip(),
        category=body.category, priority=body.priority, status="received",
        location_text=(body.location_text or "").strip() or None, geometry=body.geometry,
        due_at=submitted + timedelta(hours=sla_hours), submitted_at=submitted,
        created_by_name=actor_name(current_user),
    )
    db.add(item); db.flush()
    log_project_action(db, project_id=project_id, actor=current_user, action="stakeholder_report.received", entity_type="stakeholder_report", entity_id=str(item.id), summary=f"登记社会线索 {item.report_no} · {item.title}", payload={"channel": item.channel, "possible_duplicates": len(duplicates)})
    notify_project_participants(
        db, project, f"新社会线索：{item.report_no}", item.title, severity=item.priority,
        notification_type="stakeholder_report", entity_type="stakeholder_report", entity_id=str(item.id),
        roles={"manager", "reviewer"},
    )
    db.commit(); db.refresh(item)
    return {"success": True, "message": "线索已登记，联系方式仅保存脱敏值与不可逆指纹", "data": serialize_stakeholder_report(item), "possible_duplicates": [serialize_stakeholder_report(value) for value in duplicates[:10]]}


@router.post("/stakeholder-reports/{report_id}/triage")
def triage_stakeholder_report(
    report_id: UUID, body: StakeholderTriageInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    item = _stakeholder_report(db, current_user.id, report_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer"})
    if body.status not in REPORT_STATUSES - {"converted"}:
        raise HTTPException(status_code=400, detail="线索研判状态无效")
    if item.status == "converted":
        raise HTTPException(status_code=409, detail="已转案件的线索不能再修改研判状态")
    if body.priority and body.priority not in {"low", "medium", "high", "critical"}:
        raise HTTPException(status_code=400, detail="线索优先级无效")
    duplicate = None
    if body.status == "merged":
        if not body.duplicate_of_id or body.duplicate_of_id == item.id:
            raise HTTPException(status_code=400, detail="合并线索必须选择另一条主线索")
        duplicate = db.get(StakeholderReport, body.duplicate_of_id)
        if duplicate is None or duplicate.project_id != item.project_id:
            raise HTTPException(status_code=400, detail="主线索不属于当前项目")
    previous = item.status
    item.status = body.status
    item.priority = body.priority or item.priority
    item.triage_note = body.triage_note.strip() or None
    item.duplicate_of_id = duplicate.id if duplicate else None
    log_project_action(db, project_id=item.project_id, actor=current_user, action="stakeholder_report.triaged", entity_type="stakeholder_report", entity_id=str(item.id), summary=f"线索 {item.report_no}：{previous} → {item.status}", payload={"duplicate_of_id": str(item.duplicate_of_id) if item.duplicate_of_id else None})
    db.commit(); db.refresh(item)
    return {"success": True, "message": "线索研判已保存", "data": serialize_stakeholder_report(item)}


@router.post("/stakeholder-reports/{report_id}/convert-to-case")
def convert_stakeholder_report_to_case(
    report_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    item = _stakeholder_report(db, current_user.id, report_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer"})
    if item.status in {"merged", "rejected", "closed"}:
        raise HTTPException(status_code=409, detail="当前线索状态不能转为案件")
    if item.converted_case_id:
        return {"success": True, "message": "线索已经转为案件", "data": serialize_case(item.converted_case, details=True)}
    case, created = create_case_idempotently(
        db, project_id=item.project_id, reporter=actor_name(current_user),
        title=f"社会线索：{item.title}", description=item.description,
        source="complaint", source_ref=f"stakeholder_report:{item.id}", category=item.category,
        priority=item.priority, owner_id=project.owner_id, location_text=item.location_text,
        geometry=item.geometry, explanations=[f"线索渠道：{item.channel}", f"原始编号：{item.report_no}"],
    )
    item.converted_case_id = case.id; item.status = "converted"
    if created:
        log_project_action(db, project_id=item.project_id, actor=current_user, action="stakeholder_report.converted", entity_type="stakeholder_report", entity_id=str(item.id), summary=f"线索 {item.report_no} 转为案件 {case.case_no}")
    db.commit(); db.refresh(case)
    return {"success": True, "message": "线索已转为正式治理案件并保留来源链", "data": serialize_case(case, details=True)}


def _retention_policy(db: Session, project: AuditProject, actor: User) -> ProjectRetentionPolicy:
    item = db.scalar(select(ProjectRetentionPolicy).where(ProjectRetentionPolicy.project_id == project.id))
    if item is None:
        item = ProjectRetentionPolicy(project_id=project.id, updated_by_name=actor_name(actor))
        db.add(item)
        db.flush()
    return item


@router.get("/projects/{project_id}/retention-policy")
def get_retention_policy(
    project_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    project = _project(db, current_user.id, project_id)
    item = _retention_policy(db, project, current_user)
    db.commit(); db.refresh(item)
    now = utc_now()
    closed_cutoff = now - timedelta(days=item.closed_case_archive_days)
    evidence_cutoff = now - timedelta(days=item.evidence_retention_days)
    imagery_cutoff = now - timedelta(days=item.source_imagery_retention_days)
    closed_cases = list(db.scalars(select(GovernanceCase).where(
        GovernanceCase.project_id == project_id, GovernanceCase.status == "closed",
        GovernanceCase.closed_at.is_not(None), GovernanceCase.closed_at <= closed_cutoff,
    )).all())
    old_evidence = list(db.scalars(select(CaseEvidence).join(GovernanceCase).where(
        GovernanceCase.project_id == project_id, CaseEvidence.created_at <= evidence_cutoff,
    )).all())
    old_analyses = list(db.scalars(select(ChangeAnalysis).where(
        ChangeAnalysis.project_id == project_id, ChangeAnalysis.created_at <= imagery_cutoff,
    )).all())
    return {"success": True, "data": {
        "policy": serialize_retention_policy(item),
        "assessment": {
            "legal_hold_blocks_disposition": item.legal_hold,
            "closed_cases_ready_for_cold_archive": len(closed_cases),
            "evidence_objects_at_retention_boundary": sum(bool(value.object_key) for value in old_evidence),
            "source_imagery_sets_at_retention_boundary": len(old_analyses),
            "estimated_source_objects": len(old_analyses) * 2,
            "closed_case_cutoff": closed_cutoff, "evidence_cutoff": evidence_cutoff,
            "source_imagery_cutoff": imagery_cutoff,
            "note": "本评估只列出候选项，不会自动删除证据、影像或审计日志。",
        },
    }}


@router.put("/projects/{project_id}/retention-policy")
def update_retention_policy(
    project_id: UUID, body: RetentionPolicyInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager"})
    if body.legal_hold and not body.legal_hold_reason.strip():
        raise HTTPException(status_code=400, detail="启用法律保全时必须填写原因")
    item = _retention_policy(db, project, current_user)
    previous_hold = item.legal_hold
    for key, value in body.model_dump(exclude={"legal_hold_reason"}).items():
        setattr(item, key, value)
    item.legal_hold_reason = body.legal_hold_reason.strip() or None
    item.updated_by_name = actor_name(current_user)
    log_project_action(
        db, project_id=project_id, actor=current_user, action="retention.policy_updated",
        entity_type="retention_policy", entity_id=str(item.id), summary="更新项目数据保留与法律保全策略",
        payload={"previous_legal_hold": previous_hold, "legal_hold": item.legal_hold},
    )
    db.commit(); db.refresh(item)
    return {"success": True, "message": "数据保留策略已更新", "data": serialize_retention_policy(item)}


PROGRAM_STATUSES = {"planned", "active", "on_hold", "completed", "cancelled"}
MILESTONE_STATUSES = {"pending", "in_progress", "blocked", "completed"}


@router.get("/projects/{project_id}/remediation-programs")
def list_remediation_programs(
    project_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    _project(db, current_user.id, project_id)
    items = list(db.scalars(select(RemediationProgram).where(
        RemediationProgram.project_id == project_id
    ).order_by(RemediationProgram.updated_at.desc())).unique().all())
    return {"success": True, "data": remediation_portfolio(items)}


@router.post("/projects/{project_id}/remediation-programs")
def create_remediation_program(
    project_id: UUID, body: RemediationProgramInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    if body.status not in PROGRAM_STATUSES:
        raise HTTPException(status_code=400, detail="专项状态无效")
    if body.start_at and body.due_at and body.due_at <= body.start_at:
        raise HTTPException(status_code=400, detail="专项完成期限必须晚于开始时间")
    values = body.model_dump(exclude={"budget_amount", "objective"})
    item = RemediationProgram(
        project_id=project_id, budget_amount=Decimal(str(body.budget_amount)),
        objective=body.objective.strip() or None, created_by_name=actor_name(current_user), **values,
    )
    if item.status == "completed":
        item.completed_at = utc_now()
    db.add(item)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="同一项目内整改专项编码不能重复") from exc
    log_project_action(db, project_id=project_id, actor=current_user, action="program.created", entity_type="remediation_program", entity_id=str(item.id), summary=f"创建整改专项 {item.code} · {item.name}")
    db.commit(); db.refresh(item)
    return {"success": True, "message": "整改专项已创建", "data": serialize_remediation_program(item, details=True)}


@router.put("/remediation-programs/{program_id}")
def update_remediation_program(
    program_id: UUID, body: RemediationProgramInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    item = _program(db, current_user.id, program_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    if body.status not in PROGRAM_STATUSES:
        raise HTTPException(status_code=400, detail="专项状态无效")
    if body.start_at and body.due_at and body.due_at <= body.start_at:
        raise HTTPException(status_code=400, detail="专项完成期限必须晚于开始时间")
    current_finance = serialize_remediation_program(item)
    if body.budget_amount < max(current_finance["actual_spend"], current_finance["committed_amount"]):
        raise HTTPException(status_code=409, detail="基础预算不能低于已承诺金额或累计实际支出")
    if body.status == "completed":
        blockers = remediation_completion_blockers(item)
        if any(blockers.values()):
            raise HTTPException(status_code=409, detail={
                "message": "专项完成前必须完成全部里程碑并关闭全部关联案件",
                **blockers,
            })
    previous_status = item.status
    for key, value in body.model_dump(exclude={"budget_amount", "objective"}).items():
        setattr(item, key, value)
    item.budget_amount = Decimal(str(body.budget_amount))
    item.objective = body.objective.strip() or None
    item.completed_at = utc_now() if item.status == "completed" and previous_status != "completed" else (None if item.status != "completed" else item.completed_at)
    log_project_action(db, project_id=item.project_id, actor=current_user, action="program.updated", entity_type="remediation_program", entity_id=str(item.id), summary=f"更新整改专项 {item.code} · {item.name}", payload={"previous_status": previous_status, "status": item.status})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="同一项目内整改专项编码不能重复") from exc
    db.refresh(item)
    return {"success": True, "message": "整改专项已更新", "data": serialize_remediation_program(item, details=True)}


@router.post("/remediation-programs/{program_id}/cases")
def link_program_cases(
    program_id: UUID, body: ProgramCaseLinkInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    item = _program(db, current_user.id, program_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer"})
    case_ids = list(dict.fromkeys(body.case_ids))
    cases = list(db.scalars(
        select(GovernanceCase).where(GovernanceCase.id.in_(case_ids))
        .order_by(GovernanceCase.id).with_for_update()
    ).unique().all())
    if len(cases) != len(case_ids) or any(value.project_id != item.project_id for value in cases):
        raise HTTPException(status_code=400, detail="关联案件必须全部属于当前项目")
    existing = set(db.scalars(select(ProgramCaseLink.case_id).where(ProgramCaseLink.program_id == item.id)).all())
    created = 0
    for case in cases:
        if case.id in existing:
            continue
        db.add(ProgramCaseLink(program_id=item.id, case_id=case.id, linked_by_name=actor_name(current_user)))
        append_ledger_event(db, case, "program_linked", actor_name(current_user), f"纳入整改专项 {item.code} · {item.name}", {"program_id": str(item.id)})
        created += 1
    log_project_action(db, project_id=item.project_id, actor=current_user, action="program.cases_linked", entity_type="remediation_program", entity_id=str(item.id), summary=f"专项关联 {created} 个治理案件")
    db.commit(); db.refresh(item)
    return {"success": True, "message": f"已关联 {created} 个案件", "data": serialize_remediation_program(item, details=True)}


@router.delete("/remediation-programs/{program_id}/cases/{case_id}")
def unlink_program_case(
    program_id: UUID, case_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    item = _program(db, current_user.id, program_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer"})
    link = db.scalar(select(ProgramCaseLink).where(ProgramCaseLink.program_id == item.id, ProgramCaseLink.case_id == case_id))
    if link is None:
        raise HTTPException(status_code=404, detail="案件未关联该整改专项")
    case = db.scalar(select(GovernanceCase).where(GovernanceCase.id == case_id).with_for_update())
    append_ledger_event(db, case, "program_unlinked", actor_name(current_user), f"移出整改专项 {item.code} · {item.name}", {"program_id": str(item.id)})
    db.delete(link)
    log_project_action(db, project_id=item.project_id, actor=current_user, action="program.case_unlinked", entity_type="remediation_program", entity_id=str(item.id), summary=f"专项移出案件 {case.case_no}")
    db.commit()
    return {"success": True, "message": "案件已移出整改专项"}


@router.post("/remediation-programs/{program_id}/milestones")
def create_program_milestone(
    program_id: UUID, body: ProgramMilestoneInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    program = _program(db, current_user.id, program_id)
    project = _project(db, current_user.id, program.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    if body.status not in MILESTONE_STATUSES:
        raise HTTPException(status_code=400, detail="里程碑状态无效")
    item = ProgramMilestone(program_id=program.id, **body.model_dump(exclude={"note"}), note=body.note.strip() or None)
    if item.status == "completed": item.completed_at = utc_now()
    db.add(item); db.flush()
    log_project_action(db, project_id=program.project_id, actor=current_user, action="program.milestone_created", entity_type="program_milestone", entity_id=str(item.id), summary=f"专项 {program.code} 新增里程碑：{item.name}")
    db.commit(); db.refresh(program)
    return {"success": True, "message": "里程碑已创建", "data": serialize_remediation_program(program, details=True)}


@router.put("/program-milestones/{milestone_id}")
def update_program_milestone(
    milestone_id: UUID, body: ProgramMilestoneInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    item = _milestone(db, current_user.id, milestone_id)
    program = item.program
    project = _project(db, current_user.id, program.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer", "inspector"})
    if body.status not in MILESTONE_STATUSES:
        raise HTTPException(status_code=400, detail="里程碑状态无效")
    previous = item.status
    for key, value in body.model_dump(exclude={"note"}).items(): setattr(item, key, value)
    item.note = body.note.strip() or None
    item.completed_at = utc_now() if item.status == "completed" and previous != "completed" else (None if item.status != "completed" else item.completed_at)
    log_project_action(db, project_id=program.project_id, actor=current_user, action="program.milestone_updated", entity_type="program_milestone", entity_id=str(item.id), summary=f"里程碑 {item.name}：{previous} → {item.status}")
    db.commit(); db.refresh(program)
    return {"success": True, "message": "里程碑已更新", "data": serialize_remediation_program(program, details=True)}


@router.post("/remediation-programs/{program_id}/finance-entries")
def append_program_finance_entry(
    program_id: UUID, body: ProgramFinanceInput,
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
):
    program = _program(db, current_user.id, program_id)
    project = _project(db, current_user.id, program.project_id)
    _require_role(db, project, current_user.id, {"manager"})
    # PostgreSQL serializes concurrent finance entries on the program row so
    # each budget check sees all previously committed entries.
    program = db.scalar(
        select(RemediationProgram).where(RemediationProgram.id == program_id).with_for_update()
    )
    if program is None:
        raise HTTPException(status_code=404, detail="整改专项不存在")
    violation = program_finance_violation(program, body.entry_type, body.amount)
    if violation:
        raise HTTPException(status_code=400 if "类型无效" in violation else 409, detail=violation)
    amount = Decimal(str(body.amount))
    item = ProgramFinanceEntry(
        program_id=program.id, entry_type=body.entry_type, amount=amount,
        occurred_at=body.occurred_at or utc_now(), vendor_name=(body.vendor_name or "").strip() or None,
        reference_no=(body.reference_no or "").strip() or None, description=body.description.strip(),
        actor_name=actor_name(current_user),
    )
    db.add(item); db.flush()
    log_project_action(db, project_id=program.project_id, actor=current_user, action="program.finance_appended", entity_type="program_finance_entry", entity_id=str(item.id), summary=f"专项 {program.code} 追加资金流水：{body.entry_type} {body.amount:,.2f}")
    db.commit(); db.refresh(program)
    return {"success": True, "message": "资金流水已追加且不可覆盖", "data": serialize_remediation_program(program, details=True)}


@router.get("/projects/{project_id}/assets")
def list_assets(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    _project(db, current_user.id, project_id)
    items = db.scalars(select(LandAsset).where(LandAsset.project_id == project_id).order_by(LandAsset.updated_at.desc())).all()
    return {"success": True, "items": [serialize_asset(item) for item in items]}


@router.post("/projects/{project_id}/assets")
def create_asset(project_id: UUID, body: AssetInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    item = LandAsset(project_id=project_id, **body.model_dump())
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="同一项目内资产编码不能重复") from exc
    db.refresh(item)
    log_project_action(db, project_id=project_id, actor=current_user, action="asset.created", entity_type="asset", entity_id=str(item.id), summary=f"创建空间资产 {item.code} · {item.name}")
    db.commit()
    return {"success": True, "message": "空间资产已建档", "data": serialize_asset(item)}


@router.put("/assets/{asset_id}")
def update_asset(asset_id: UUID, body: AssetInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _asset(db, current_user.id, asset_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    for key, value in body.model_dump().items():
        setattr(item, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="同一项目内资产编码不能重复") from exc
    db.refresh(item)
    log_project_action(db, project_id=item.project_id, actor=current_user, action="asset.updated", entity_type="asset", entity_id=str(item.id), summary=f"更新空间资产 {item.code} · {item.name}")
    db.commit()
    return {"success": True, "message": "资产台账已更新", "data": serialize_asset(item)}


@router.delete("/assets/{asset_id}")
def delete_asset(asset_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _asset(db, current_user.id, asset_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager"})
    if any(case.status != "closed" for case in item.cases):
        raise HTTPException(status_code=409, detail="该资产仍有关联未结案件，不能删除")
    object_keys = [document.object_key for document in item.regulatory_documents if document.object_key]
    log_project_action(db, project_id=item.project_id, actor=current_user, action="asset.deleted", entity_type="asset", entity_id=str(item.id), summary=f"删除空间资产 {item.code} · {item.name}")
    db.delete(item)
    db.commit()
    storage = get_storage_client()
    cleanup_failed = 0
    for object_key in object_keys:
        cleanup_failed += not _safe_delete_object(storage, object_key)
    return {"success": True, "message": "资产已删除", "storage_cleanup_pending": cleanup_failed}


@router.post("/projects/{project_id}/assets/import-geojson")
async def import_assets_geojson(
    project_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)], file: UploadFile = File(...),
    update_existing: bool = Form(True),
):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    try:
        content = await read_upload_limited(file, 20 * 1024 * 1024)
    except ValueError as exc:
        raise HTTPException(status_code=413, detail="GeoJSON 文件不能超过 20MB") from exc
    try:
        payload = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="文件不是有效的 UTF-8 GeoJSON") from exc
    if payload.get("type") == "Feature":
        features = [payload]
    elif payload.get("type") == "FeatureCollection":
        features = payload.get("features") or []
    else:
        raise HTTPException(status_code=400, detail="仅支持 Feature 或 FeatureCollection")
    if len(features) > 10_000:
        raise HTTPException(status_code=413, detail="单次最多导入 10000 个空间资产")
    existing = {
        item.code: item for item in db.scalars(select(LandAsset).where(LandAsset.project_id == project_id)).all()
    }
    created = updated = skipped = 0
    errors: list[dict[str, Any]] = []
    for index, feature in enumerate(features, start=1):
        geometry = feature.get("geometry")
        properties = feature.get("properties") or {}
        code = str(properties.get("code") or properties.get("asset_code") or f"GEO-{index:05d}").strip()[:80]
        name = str(properties.get("name") or properties.get("asset_name") or f"空间资产 {index}").strip()[:160]
        if not geometry or not isinstance(geometry, dict):
            errors.append({"index": index, "code": code, "reason": "缺少 geometry"})
            continue
        values = {
            "name": name, "asset_type": str(properties.get("asset_type") or "parcel")[:40],
            "current_use": str(properties.get("current_use") or properties.get("land_use") or "")[:80] or None,
            "planned_use": str(properties.get("planned_use") or "")[:80] or None,
            "area_m2": _nonnegative_float(properties.get("area_m2")), "geometry": geometry,
            "owner_name": str(properties.get("owner_name") or "")[:120] or None,
            "responsible_name": str(properties.get("responsible_name") or "")[:120] or None,
            "responsible_phone": str(properties.get("responsible_phone") or "")[:40] or None,
            "status": str(properties.get("status") or "active")[:30],
            "tags": properties.get("tags") if isinstance(properties.get("tags"), list) else [],
            "attributes": {key: value for key, value in properties.items() if key not in {
                "code", "asset_code", "name", "asset_name", "asset_type", "current_use", "land_use",
                "planned_use", "area_m2", "owner_name", "responsible_name", "responsible_phone", "status", "tags",
            }},
        }
        item = existing.get(code)
        if item is not None:
            if not update_existing:
                skipped += 1
                continue
            for key, value in values.items():
                setattr(item, key, value)
            updated += 1
        else:
            item = LandAsset(project_id=project_id, code=code, **values)
            db.add(item)
            existing[code] = item
            created += 1
    db.commit()
    log_project_action(db, project_id=project_id, actor=current_user, action="asset.bulk_imported", entity_type="asset", summary=f"批量导入空间资产：新增 {created}，更新 {updated}", payload={"created": created, "updated": updated, "skipped": skipped, "errors": len(errors)})
    db.commit()
    return {"success": True, "message": f"导入完成：新增 {created}，更新 {updated}，跳过 {skipped}，异常 {len(errors)}", "data": {"created": created, "updated": updated, "skipped": skipped, "errors": errors[:100]}}


@router.get("/projects/{project_id}/assets/export.geojson")
def export_assets_geojson(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    items = db.scalars(select(LandAsset).where(LandAsset.project_id == project_id).order_by(LandAsset.code)).all()
    features = []
    for item in items:
        properties = serialize_asset(item)
        properties.pop("geometry", None)
        features.append({"type": "Feature", "id": str(item.id), "geometry": item.geometry, "properties": properties})
    content = json.dumps({"type": "FeatureCollection", "name": project.name, "features": features}, ensure_ascii=False, indent=2, default=str).encode("utf-8")
    return StreamingResponse(io.BytesIO(content), media_type="application/geo+json", headers={"Content-Disposition": f'attachment; filename="assets_{project.id}.geojson"'})


@router.get("/projects/{project_id}/rules")
def list_rules(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    _project(db, current_user.id, project_id)
    items = db.scalars(select(PolicyRule).where(PolicyRule.project_id == project_id).order_by(PolicyRule.updated_at.desc())).all()
    return {"success": True, "items": [serialize_rule(item) for item in items]}


@router.post("/projects/{project_id}/rules")
def create_rule(project_id: UUID, body: RuleInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    _validate_rule(body)
    item = PolicyRule(project_id=project_id, created_by_name=actor_name(current_user), **body.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    log_project_action(db, project_id=project_id, actor=current_user, action="rule.created", entity_type="rule", entity_id=str(item.id), summary=f"创建治理规则 {item.name}")
    db.commit()
    return {"success": True, "message": "治理规则已创建", "data": serialize_rule(item)}


@router.put("/rules/{rule_id}")
def update_rule(rule_id: UUID, body: RuleInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    _validate_rule(body)
    item = _rule(db, current_user.id, rule_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    for key, value in body.model_dump().items():
        setattr(item, key, value)
    item.version += 1
    db.commit()
    db.refresh(item)
    log_project_action(db, project_id=item.project_id, actor=current_user, action="rule.updated", entity_type="rule", entity_id=str(item.id), summary=f"更新治理规则 {item.name} 至 v{item.version}")
    db.commit()
    return {"success": True, "message": "规则已更新并生成新版本", "data": serialize_rule(item)}


@router.post("/rules/{rule_id}/test")
def test_rule(rule_id: UUID, body: RuleTestInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    return {"success": True, "data": evaluate_rule(_rule(db, current_user.id, rule_id), body.signal)}


@router.post("/projects/{project_id}/rules/bootstrap")
def bootstrap_rules(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    existing_names = set(db.scalars(select(PolicyRule.name).where(PolicyRule.project_id == project_id)).all())
    templates = [
        {
            "name": "红线外建设占用", "description": "红线外出现建设、交通或裸地扩张，进入紧急核查。",
            "category": "boundary_violation", "conditions": [{"field": "outside_boundary", "operator": "eq", "value": True}],
            "severity": "critical", "score": 95, "sla_hours": 12,
        },
        {
            "name": "生态与耕地转建设", "description": "农业、植被或水域转为建设、道路或裸地。",
            "category": "land_conversion", "conditions": [
                {"field": "from_id", "operator": "in", "value": [3, 4, 5]},
                {"field": "to_id", "operator": "in", "value": [0, 1, 2]},
            ], "severity": "high", "score": 82, "sla_hours": 48,
        },
        {
            "name": "大面积地表扰动", "description": "单斑块超过 1000 平方米且得到视觉证据支持。",
            "category": "large_disturbance", "conditions": [
                {"field": "area_m2", "operator": "gte", "value": 1000},
                {"field": "visual_support_ratio", "operator": "gte", "value": 0.2},
            ], "severity": "high", "score": 78, "sla_hours": 48,
        },
        {
            "name": "弱证据人工复核", "description": "仅由语义模型发现、视觉证据不足的变化进入人工研判。",
            "category": "quality_review", "conditions": [{"field": "evidence_level", "operator": "eq", "value": "semantic_only"}],
            "severity": "medium", "score": 55, "sla_hours": 120,
        },
    ]
    created = []
    for template in templates:
        if template["name"] in existing_names:
            continue
        item = PolicyRule(
            project_id=project_id, created_by_name=actor_name(current_user), match_mode="all",
            auto_create_case=True, enabled=True, **template,
        )
        db.add(item)
        created.append(item)
    db.commit()
    for item in created:
        db.refresh(item)
    log_project_action(db, project_id=project_id, actor=current_user, action="rule.templates_loaded", entity_type="rule", summary=f"载入 {len(created)} 条行业规则模板")
    db.commit()
    return {"success": True, "message": f"已补充 {len(created)} 条规则", "items": [serialize_rule(item) for item in created]}


@router.get("/cases")
def list_cases(
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
    project_id: UUID | None = None, status: str | None = None, priority: str | None = None,
    source: str | None = None, assignee: str | None = None, keyword: str | None = None,
    overdue: bool | None = None, limit: int = Query(default=200, ge=1, le=1000),
):
    query = select(GovernanceCase).where(GovernanceCase.project_id.in_(_accessible_project_ids(db, current_user.id)))
    if project_id: query = query.where(GovernanceCase.project_id == project_id)
    if status: query = query.where(GovernanceCase.status == status)
    if priority: query = query.where(GovernanceCase.priority == priority)
    if source: query = query.where(GovernanceCase.source == source)
    if assignee: query = query.where(GovernanceCase.assignee_name == assignee)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        query = query.where(or_(GovernanceCase.case_no.ilike(pattern), GovernanceCase.title.ilike(pattern), GovernanceCase.description.ilike(pattern)))
    query = query.order_by(GovernanceCase.created_at.desc()).limit(limit)
    items = list(db.scalars(query).unique().all())
    if overdue is not None:
        now = datetime.now(timezone.utc)
        items = [item for item in items if serialize_case(item)["overdue"] is overdue]
    return {"success": True, "items": [serialize_case(item) for item in items], "total": len(items)}


@router.post("/cases/bulk-actions")
def bulk_case_actions(
    body: BulkCaseActionInput, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    case_ids = list(dict.fromkeys(body.case_ids))
    items = list(db.scalars(
        select(GovernanceCase).where(GovernanceCase.id.in_(case_ids))
        .order_by(GovernanceCase.id).with_for_update()
    ).unique().all())
    if len(items) != len(case_ids):
        raise HTTPException(status_code=404, detail="部分案件不存在")
    allowed_actions = {"assign", "set_priority", "set_due_at", "transition"}
    if body.action not in allowed_actions:
        raise HTTPException(status_code=400, detail="不支持的批量操作")
    projects = {item.project_id: _project(db, current_user.id, item.project_id) for item in items}
    for project in projects.values():
        roles = {"manager", "analyst", "reviewer", "inspector"}
        if body.action == "transition" and body.target_status == "closed":
            roles = {"manager", "reviewer"}
        elif body.action in {"set_priority", "set_due_at"}:
            roles = {"manager", "analyst", "reviewer"}
        _require_role(db, project, current_user.id, roles)
    if body.action == "assign" and not (body.assignee_name or "").strip():
        raise HTTPException(status_code=400, detail="批量分派必须填写责任人")
    if body.action == "set_priority" and body.priority not in {"low", "medium", "high", "critical"}:
        raise HTTPException(status_code=400, detail="批量风险等级无效")
    if body.action == "set_due_at" and body.due_at is None:
        raise HTTPException(status_code=400, detail="批量调整时限必须填写目标时间")
    if body.action == "transition" and not body.target_status:
        raise HTTPException(status_code=400, detail="批量流转必须填写目标状态")
    validation = []
    for item in items:
        issue = None
        if body.action == "transition":
            if body.target_status == item.status:
                issue = "已经处于目标状态"
            elif body.target_status not in CASE_STATUS_FLOW.get(item.status, set()):
                issue = f"不能从 {item.status} 流转到 {body.target_status}"
            elif body.target_status == "closed" and not (body.resolution or item.resolution):
                issue = "关闭案件必须填写统一处置结论"
        validation.append({"case_id": str(item.id), "case_no": item.case_no, "valid": issue is None, "issue": issue})
    invalid = [value for value in validation if not value["valid"]]
    if invalid:
        raise HTTPException(status_code=409, detail={"message": "批量操作校验未通过，未修改任何案件", "items": invalid})
    if body.dry_run:
        db.rollback()
        return {"success": True, "message": f"预检通过：{len(items)} 个案件可执行", "data": {"dry_run": True, "items": validation}}

    project_counts = Counter(item.project_id for item in items)
    actor = actor_name(current_user)
    for item in items:
        if body.action == "assign":
            previous = item.assignee_name
            assignee = body.assignee_name.strip()
            if item.status in {"new", "triaged"}:
                transition_case(db, item, "assigned", actor, body.comment or "批量分派", assignee)
            else:
                item.assignee_name = assignee
                append_ledger_event(db, item, "assignee_changed", actor, f"责任人调整为 {assignee}", {"previous": previous, "current": assignee, "comment": body.comment})
        elif body.action == "set_priority":
            previous = item.priority
            item.priority = body.priority
            item.risk_score = max(item.risk_score, {"low": 25, "medium": 50, "high": 75, "critical": 95}[body.priority])
            append_ledger_event(db, item, "priority_changed", actor, f"风险等级从 {previous} 调整为 {body.priority}", {"comment": body.comment})
        elif body.action == "set_due_at":
            previous = item.due_at
            item.due_at = body.due_at
            append_ledger_event(db, item, "due_at_changed", actor, "批量调整处置时限", {"previous": previous, "current": body.due_at, "comment": body.comment})
        else:
            transition_case(db, item, body.target_status, actor, body.comment, body.assignee_name, body.resolution)
    for project_id, count in project_counts.items():
        log_project_action(
            db, project_id=project_id, actor=current_user, action=f"case.bulk_{body.action}",
            entity_type="case", summary=f"批量处理 {count} 个案件",
            payload={"action": body.action, "count": count, "target_status": body.target_status,
                     "priority": body.priority, "assignee_name": body.assignee_name},
        )
        notify_project_participants(
            db, projects[project_id], "案件批量处理完成", f"{actor} 已批量处理 {count} 个案件",
            notification_type="case", roles={"manager", "reviewer"},
            identifiers={body.assignee_name or ""},
        )
    db.commit()
    return {"success": True, "message": f"已原子完成 {len(items)} 个案件的批量处理", "data": {"dry_run": False, "count": len(items)}}


@router.get("/field-operations/route-plan")
def field_route_plan(
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
    project_id: UUID, assignee: str | None = None,
    start_lon: float | None = Query(default=None, ge=-180, le=180),
    start_lat: float | None = Query(default=None, ge=-90, le=90),
    max_stops: int = Query(default=30, ge=1, le=100),
):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer", "inspector"})
    if (start_lon is None) != (start_lat is None):
        raise HTTPException(status_code=400, detail="起点经纬度必须同时填写")
    query = select(GovernanceCase).where(
        GovernanceCase.project_id == project_id,
        GovernanceCase.status != "closed",
    )
    if assignee:
        query = query.where(GovernanceCase.assignee_name == assignee)
    cases = list(db.scalars(query.order_by(GovernanceCase.risk_score.desc()).limit(max_stops)).all())
    result = plan_inspection_route(cases, (start_lon, start_lat) if start_lon is not None else None)
    result.update({"project_id": str(project_id), "assignee": assignee, "generated_at": utc_now()})
    return {"success": True, "data": result}


@router.post("/projects/{project_id}/cases")
def create_manual_case(project_id: UUID, body: CaseInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer", "inspector"})
    if body.asset_id:
        asset = _asset(db, current_user.id, body.asset_id)
        if asset.project_id != project.id:
            raise HTTPException(status_code=400, detail="资产不属于当前项目")
    item = create_case(
        db, project_id=project.id, reporter=actor_name(current_user), title=body.title,
        description=body.description.strip() or None, source=body.source, source_ref=body.source_ref,
        category=body.category, priority=body.priority, owner_id=project.owner_id,
        asset_id=body.asset_id, risk_score=body.risk_score, explanations=body.risk_explanation,
        due_at=body.due_at, assignee_name=body.assignee_name,
        location_text=body.location_text, geometry=body.geometry,
    )
    db.commit()
    db.refresh(item)
    return {"success": True, "message": "案件已登记并写入证据链", "data": serialize_case(item, details=True)}


@router.get("/cases/{case_id}")
def case_detail(case_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    return {"success": True, "data": serialize_case(_case(db, current_user.id, case_id), details=True)}


@router.get("/cases-export.csv")
def export_cases_csv(
    current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
    project_id: UUID | None = None,
):
    query = select(GovernanceCase).where(GovernanceCase.project_id.in_(_accessible_project_ids(db, current_user.id)))
    if project_id:
        query = query.where(GovernanceCase.project_id == project_id)
    items = db.scalars(query.order_by(GovernanceCase.created_at.desc())).unique().all()
    buffer = io.StringIO()
    fields = ["case_no", "title", "source", "category", "priority", "risk_score", "status", "asset_code", "asset_name", "assignee_name", "reporter_name", "due_at", "overdue", "resolution", "created_at", "closed_at"]
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    for item in items:
        data = serialize_case(item)
        writer.writerow({key: _spreadsheet_safe(data.get(key)) for key in fields})
    payload = ("\ufeff" + buffer.getvalue()).encode("utf-8")
    return StreamingResponse(io.BytesIO(payload), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="governance_cases.csv"'})


@router.get("/cases/{case_id}/dossier.zip")
def download_case_dossier(case_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _case(db, current_user.id, case_id)
    storage = get_storage_client()
    serialized = serialize_case(item, details=True)
    temporary = tempfile.NamedTemporaryFile(prefix="landscope_dossier_", suffix=".zip", delete=False)
    dossier_path = Path(temporary.name)
    temporary.close()
    manifest = {"case_no": item.case_no, "generated_at": utc_now().isoformat(), "ledger_valid": verify_ledger(item), "files": []}
    try:
        with zipfile.ZipFile(dossier_path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("case.json", json.dumps(serialized, ensure_ascii=False, indent=2, default=str))
            archive.writestr("ledger.json", json.dumps(serialized["ledger"], ensure_ascii=False, indent=2, default=str))
            archive.writestr("work_orders.json", json.dumps(serialized["work_orders"], ensure_ascii=False, indent=2, default=str))
            for index, evidence in enumerate(item.evidences, start=1):
                verification = {"evidence_id": str(evidence.id), "title": evidence.title, "declared_hash": evidence.content_hash, "actual_hash": None, "valid": None, "archived_path": None}
                if evidence.object_key and storage.exists(evidence.object_key):
                    raw_name = str((evidence.metadata_json or {}).get("filename") or f"evidence_{index}")
                    safe_name = "".join(character for character in Path(raw_name).name if character.isalnum() or character in "._- ")[:120] or f"evidence_{index}"
                    archived_path = f"evidence/{index:03d}_{safe_name}"
                    object_path = storage.download_to_temp(evidence.object_key, suffix=Path(safe_name).suffix)
                    try:
                        actual_hash, _ = sha256_file(object_path)
                        archive.write(object_path, archived_path)
                        verification.update(actual_hash=actual_hash, valid=actual_hash == evidence.content_hash, archived_path=archived_path)
                    finally:
                        _remove_temporary_archive(object_path)
                manifest["files"].append(verification)
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2, default=str))
            archive.writestr("README.txt", "LandScope 治理案件卷宗。manifest.json 记录每个证据文件的声明哈希、实际哈希及一致性校验结果；ledger.json 为追加式案件事件链。若 ledger_valid 或证据 valid 为 false，应停止使用该卷宗并核查数据完整性。")
    except Exception:
        _remove_temporary_archive(dossier_path)
        raise
    return FileResponse(
        dossier_path, media_type="application/zip", filename=f"case_{item.case_no}.zip",
        background=BackgroundTask(_remove_temporary_archive, dossier_path),
    )


@router.post("/cases/{case_id}/transition")
def transition(case_id: UUID, body: CaseTransitionInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _case(db, current_user.id, case_id)
    project = _project(db, current_user.id, item.project_id)
    allowed_roles = {"manager", "reviewer"} if body.status == "closed" else {"manager", "analyst", "reviewer", "inspector"}
    _require_role(db, project, current_user.id, allowed_roles)
    item = db.scalar(select(GovernanceCase).where(GovernanceCase.id == case_id).with_for_update())
    try:
        transition_case(db, item, body.status, actor_name(current_user), body.comment, body.assignee_name, body.resolution)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    notify_project_participants(
        db, project, f"案件状态更新：{item.case_no}", f"{item.title} → {body.status}",
        entity_type="case", entity_id=str(item.id), identifiers={item.assignee_name or ""},
    )
    db.commit()
    db.refresh(item)
    return {"success": True, "message": "案件状态已流转", "data": serialize_case(item, details=True), "allowed_next": sorted(CASE_STATUS_FLOW.get(item.status, set()))}


@router.post("/cases/{case_id}/work-orders")
def create_work_order(case_id: UUID, body: WorkOrderInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    case = _case(db, current_user.id, case_id)
    project = _project(db, current_user.id, case.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer"})
    case = db.scalar(select(GovernanceCase).where(GovernanceCase.id == case_id).with_for_update())
    checklist = body.checklist or [
        {"key": "location", "label": "现场位置与案件范围一致", "checked": False},
        {"key": "land_use", "label": "核实现状地类与占用面积", "checked": False},
        {"key": "evidence", "label": "采集全景、近景及定位证据", "checked": False},
        {"key": "party", "label": "记录责任主体与现场陈述", "checked": False},
    ]
    item = FieldWorkOrder(
        case_id=case.id, order_no=make_work_order_number(), title=body.title,
        order_type=body.order_type, status="pending", assignee_name=body.assignee_name,
        scheduled_at=body.scheduled_at, checklist=checklist,
    )
    db.add(item)
    db.flush()
    append_ledger_event(db, case, "work_order_created", actor_name(current_user), f"创建工单 {item.order_no}", {"work_order_id": str(item.id), "assignee_name": item.assignee_name})
    if case.status in {"new", "triaged"}:
        transition_case(db, case, "assigned", actor_name(current_user), "创建现场工单后自动分派", body.assignee_name)
    notify_project_participants(
        db, project, f"现场工单已派发：{item.order_no}", item.title,
        notification_type="work_order", entity_type="case", entity_id=str(case.id),
        identifiers={item.assignee_name},
    )
    db.commit()
    db.refresh(item)
    return {"success": True, "message": "现场工单已创建", "data": serialize_work_order(item)}


@router.put("/work-orders/{order_id}")
def update_work_order(order_id: UUID, body: WorkOrderUpdate, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = db.get(FieldWorkOrder, order_id)
    if item is None:
        raise HTTPException(status_code=404, detail="现场工单不存在")
    project = _project(db, current_user.id, item.case.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer", "inspector"})
    item = db.scalar(select(FieldWorkOrder).where(FieldWorkOrder.id == order_id).with_for_update())
    case = db.scalar(select(GovernanceCase).where(GovernanceCase.id == item.case_id).with_for_update())
    if body.status not in {"pending", "in_progress", "completed", "cancelled"}:
        raise HTTPException(status_code=400, detail="工单状态无效")
    work_order_flow = {
        "pending": {"pending", "in_progress", "cancelled"},
        "in_progress": {"in_progress", "completed", "cancelled"},
        "completed": {"completed"}, "cancelled": {"cancelled"},
    }
    if body.status not in work_order_flow.get(item.status, set()):
        raise HTTPException(status_code=409, detail=f"工单不能从 {item.status} 流转到 {body.status}")
    if body.status == "completed" and not body.findings.strip():
        raise HTTPException(status_code=400, detail="完成现场工单前必须填写核查结论")
    if body.status == "completed" and (not body.checklist or any(not check.get("checked") for check in body.checklist)):
        raise HTTPException(status_code=400, detail="完成现场工单前必须逐项完成检查清单")
    for index, check in enumerate(body.checklist, start=1):
        if not isinstance(check, dict) or not str(check.get("label", "")).strip():
            raise HTTPException(status_code=400, detail=f"第 {index} 个检查项缺少名称")
    item.status = body.status
    item.findings = body.findings.strip() or None
    item.checklist = body.checklist
    item.longitude, item.latitude, item.accuracy_m = body.longitude, body.latitude, body.accuracy_m
    item.completed_at = utc_now() if body.status == "completed" else None
    append_ledger_event(
        db, case, "work_order_updated", actor_name(current_user), f"工单 {item.order_no} 更新为 {body.status}",
        {"work_order_id": str(item.id), "status": body.status, "findings": item.findings, "location": [item.longitude, item.latitude], "accuracy_m": item.accuracy_m},
    )
    db.commit()
    db.refresh(item)
    return {"success": True, "message": "现场记录已保存", "data": serialize_work_order(item)}


@router.post("/cases/{case_id}/evidence")
async def add_evidence(
    case_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
    evidence_type: str = Form(...), title: str = Form(...), description: str = Form(""),
    captured_at: str = Form(""), metadata_json: str = Form("{}"), external_url: str = Form(""),
    file: UploadFile | None = File(default=None),
):
    case = _case(db, current_user.id, case_id)
    project = _project(db, current_user.id, case.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer", "inspector"})
    if not title.strip():
        raise HTTPException(status_code=400, detail="证据标题不能为空")
    try:
        metadata = json.loads(metadata_json or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="证据元数据不是有效 JSON") from exc
    parsed_captured = None
    if captured_at.strip():
        try:
            parsed_captured = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="采集时间格式无效") from exc
    content = b""
    object_key = None
    storage = None
    url = external_url.strip() or None
    if file is not None:
        if file.size is not None and file.size > MAX_EVIDENCE_BYTES:
            raise HTTPException(status_code=413, detail="单个证据文件不能超过 50MB")
        try:
            content = await read_upload_limited(file, MAX_EVIDENCE_BYTES)
        except ValueError as exc:
            raise HTTPException(status_code=413, detail="单个证据文件不能超过 50MB") from exc
        object_key = PathBuilder.build_upload_object_key(f"evidence{Path(file.filename or '').suffix}")
        storage = get_storage_client()
        storage.upload_bytes(content, object_key, content_type=file.content_type)
        url = storage.get_url(object_key)
        metadata.update({"filename": file.filename, "size": len(content), "content_type": file.content_type})
    hash_material = content if content else json.dumps({"url": url, "title": title, "metadata": metadata}, ensure_ascii=False, sort_keys=True).encode("utf-8")
    item = CaseEvidence(
        case_id=case.id, evidence_type=evidence_type, title=title.strip(),
        description=description.strip() or None, object_key=object_key, external_url=url,
        content_hash=hashlib.sha256(hash_material).hexdigest(), captured_at=parsed_captured,
        captured_by_name=actor_name(current_user), metadata_json=metadata,
    )
    try:
        case = db.scalar(select(GovernanceCase).where(GovernanceCase.id == case_id).with_for_update())
        db.add(item)
        db.flush()
        append_ledger_event(db, case, "evidence_added", actor_name(current_user), f"新增证据：{item.title}", {"evidence_id": str(item.id), "content_hash": item.content_hash, "evidence_type": item.evidence_type})
        db.commit()
    except Exception:
        db.rollback()
        if object_key and storage is not None:
            _safe_delete_object(storage, object_key)
        raise
    db.refresh(item)
    return {"success": True, "message": "证据已固化并写入哈希链", "data": serialize_evidence(item)}


@router.get("/cases/{case_id}/ledger/verify")
def verify_case_ledger(case_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _case(db, current_user.id, case_id)
    valid = verify_ledger(item)
    return {"success": True, "data": {"valid": valid, "event_count": len(item.events), "head_hash": max(item.events, key=lambda value: value.sequence).event_hash if item.events else None}}


@router.post("/analyses/{analysis_id}/ingest")
def ingest_analysis(analysis_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    analysis = db.get(ChangeAnalysis, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="分析记录不存在")
    project = _project(db, current_user.id, analysis.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer"})
    rules = list(db.scalars(select(PolicyRule).where(PolicyRule.project_id == analysis.project_id, PolicyRule.enabled.is_(True))).all())
    if not rules:
        raise HTTPException(status_code=409, detail="当前项目没有已启用的治理规则，请先初始化或创建规则")
    result = ingest_analysis_signals(db, analysis=analysis, rules=rules, reporter=actor_name(current_user), owner_id=project.owner_id)
    db.commit()
    return {
        "success": True, "message": f"完成 {result['evaluated']} 次规则判定，新建 {len(result['created_cases'])} 个案件",
        "data": {"evaluated": result["evaluated"], "matches": result["matches"], "created_cases": [serialize_case(item) for item in result["created_cases"]]},
    }


@router.get("/projects/{project_id}/monitoring-plans")
def list_monitoring_plans(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    _project(db, current_user.id, project_id)
    items = db.scalars(select(MonitoringPlan).where(MonitoringPlan.project_id == project_id).order_by(MonitoringPlan.next_run_at)).all()
    return {"success": True, "items": [serialize_monitoring_plan(item) for item in items]}


@router.post("/projects/{project_id}/monitoring-plans")
def create_monitoring_plan(project_id: UUID, body: MonitoringPlanInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    item = MonitoringPlan(
        project_id=project_id, created_by_name=actor_name(current_user),
        next_run_at=body.next_run_at or utc_now() + timedelta(days=body.cadence_days), **body.model_dump(exclude={"next_run_at"}),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    log_project_action(db, project_id=project_id, actor=current_user, action="monitoring.created", entity_type="monitoring_plan", entity_id=str(item.id), summary=f"创建周期监测计划 {item.name}")
    db.commit()
    return {"success": True, "message": "周期监测计划已创建", "data": serialize_monitoring_plan(item)}


@router.put("/monitoring-plans/{plan_id}")
def update_monitoring_plan(plan_id: UUID, body: MonitoringPlanInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _plan(db, current_user.id, plan_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    for key, value in body.model_dump().items(): setattr(item, key, value)
    db.commit(); db.refresh(item)
    return {"success": True, "message": "监测计划已更新", "data": serialize_monitoring_plan(item)}


@router.post("/monitoring-plans/{plan_id}/complete-cycle")
def complete_monitoring_cycle(plan_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _plan(db, current_user.id, plan_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "inspector"})
    item.last_run_at = utc_now()
    item.next_run_at = item.last_run_at + timedelta(days=item.cadence_days)
    notify_project_participants(
        db, project, f"监测周期完成：{item.name}", f"下一次计划时间：{item.next_run_at.isoformat()}",
        notification_type="monitoring", entity_type="monitoring_plan", entity_id=str(item.id),
        roles={"manager", "analyst"}, identifiers=set(item.recipients or []),
    )
    db.commit(); db.refresh(item)
    return {"success": True, "message": "本周期已归档并自动排定下一周期", "data": serialize_monitoring_plan(item)}


@router.get("/projects/{project_id}/compliance")
def compliance_overview(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    _project(db, current_user.id, project_id)
    indicators = list(db.scalars(select(ComplianceIndicator).where(ComplianceIndicator.project_id == project_id).order_by(ComplianceIndicator.updated_at.desc())).all())
    documents = list(db.scalars(select(RegulatoryDocument).join(LandAsset).where(LandAsset.project_id == project_id).order_by(RegulatoryDocument.expires_date)).all())
    serialized_indicators = [serialize_indicator(item, details=True) for item in indicators]
    serialized_documents = [serialize_regulatory_document(item) for item in documents]
    status_counts: dict[str, int] = {}
    for item in serialized_indicators:
        status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1
    return {"success": True, "data": {
        "indicators": serialized_indicators, "documents": serialized_documents,
        "summary": {
            "indicator_count": len(indicators), "indicator_status": status_counts,
            "exceeded_indicator_count": status_counts.get("exceeded", 0),
            "unreported_indicator_count": status_counts.get("unreported", 0),
            "document_count": len(documents),
            "expiring_document_count": sum(item["computed_status"] == "expiring" for item in serialized_documents),
            "expired_document_count": sum(item["computed_status"] == "expired" for item in serialized_documents),
        },
    }}


@router.post("/projects/{project_id}/indicators")
def create_indicator(project_id: UUID, body: IndicatorInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    if body.direction not in {"max", "min", "exact"}:
        raise HTTPException(status_code=400, detail="指标方向只能是 max、min 或 exact")
    item = ComplianceIndicator(project_id=project_id, **body.model_dump(exclude={"description"}), description=body.description.strip() or None)
    db.add(item)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="同一项目内指标编码不能重复") from exc
    log_project_action(db, project_id=project_id, actor=current_user, action="indicator.created", entity_type="indicator", entity_id=str(item.id), summary=f"创建管控指标 {item.code} · {item.name}")
    db.commit(); db.refresh(item)
    return {"success": True, "message": "管控指标已创建", "data": serialize_indicator(item, details=True)}


@router.put("/indicators/{indicator_id}")
def update_indicator(indicator_id: UUID, body: IndicatorInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _indicator(db, current_user.id, indicator_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst"})
    if body.direction not in {"max", "min", "exact"}:
        raise HTTPException(status_code=400, detail="指标方向无效")
    for key, value in body.model_dump().items():
        setattr(item, key, value.strip() or None if key == "description" else value)
    log_project_action(db, project_id=item.project_id, actor=current_user, action="indicator.updated", entity_type="indicator", entity_id=str(item.id), summary=f"更新管控指标 {item.code} · {item.name}")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="同一项目内指标编码不能重复") from exc
    db.refresh(item)
    return {"success": True, "message": "管控指标已更新", "data": serialize_indicator(item, details=True)}


@router.post("/indicators/{indicator_id}/observations")
def record_indicator_observation(indicator_id: UUID, body: IndicatorObservationInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = _indicator(db, current_user.id, indicator_id)
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer", "inspector"})
    previous_status = indicator_status(item)
    observation = IndicatorObservation(
        indicator_id=item.id, value=body.value, observed_at=body.observed_at or utc_now(),
        source=body.source, note=body.note.strip() or None, actor_name=actor_name(current_user),
    )
    db.add(observation)
    item.current_value = body.value
    db.flush()
    current_status = indicator_status(item)
    log_project_action(
        db, project_id=item.project_id, actor=current_user, action="indicator.observed",
        entity_type="indicator", entity_id=str(item.id), summary=f"填报指标 {item.name}：{body.value} {item.unit}",
        payload={"previous_status": previous_status, "current_status": current_status, "source": body.source},
    )
    created_case = None
    if current_status in {"warning", "exceeded"}:
        notify_project_participants(
            db, project, f"指标{'越界' if current_status == 'exceeded' else '预警'}：{item.name}",
            f"当前值 {body.value} {item.unit}，目标 {item.target_value} {item.unit}",
            severity="high" if current_status == "exceeded" else "medium", notification_type="indicator",
            entity_type="indicator", entity_id=str(item.id), identifiers={item.responsible_name or ""}, roles={"manager", "reviewer"},
        )
    if current_status == "exceeded" and item.auto_create_case:
        created_case, _ = create_case_idempotently(
            db, project_id=item.project_id, reporter=actor_name(current_user),
            title=f"管控指标越界：{item.name}", description=f"当前值 {body.value} {item.unit}，目标值 {item.target_value} {item.unit}",
            source="indicator", source_ref=f"indicator:{item.id}:observation:{observation.id}", category=item.category,
            priority="high", owner_id=project.owner_id, risk_score=85,
            explanations=[f"指标方向：{item.direction}", f"当前值：{body.value}", f"目标值：{item.target_value}"],
            assignee_name=item.responsible_name,
        )
    db.commit(); db.refresh(item)
    return {"success": True, "message": "指标观测已追加保存", "data": {"indicator": serialize_indicator(item, details=True), "created_case": serialize_case(created_case) if created_case else None}}


@router.post("/assets/{asset_id}/documents")
async def create_regulatory_document(
    asset_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
    document_type: str = Form(...), title: str = Form(...), document_no: str = Form(""),
    issuer: str = Form(""), issued_date: str = Form(""), expires_date: str = Form(""),
    notes: str = Form(""), file: UploadFile | None = File(default=None),
):
    asset = _asset(db, current_user.id, asset_id)
    project = _project(db, current_user.id, asset.project_id)
    _require_role(db, project, current_user.id, {"manager", "analyst", "reviewer"})
    if not title.strip():
        raise HTTPException(status_code=400, detail="证照标题不能为空")
    for label, value in (("签发日期", issued_date), ("到期日期", expires_date)):
        if value:
            try:
                datetime.fromisoformat(value).date()
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"{label}格式无效") from exc
    content = b""; object_key = file_url = content_hash = None; storage = None
    if file is not None:
        try:
            content = await read_upload_limited(file, MAX_EVIDENCE_BYTES)
        except ValueError as exc:
            raise HTTPException(status_code=413, detail="单个证照文件不能超过 50MB") from exc
        object_key = PathBuilder.build_upload_object_key(f"document{Path(file.filename or '').suffix}")
        storage = get_storage_client(); storage.upload_bytes(content, object_key, content_type=file.content_type)
        file_url = storage.get_url(object_key); content_hash = hashlib.sha256(content).hexdigest()
    item = RegulatoryDocument(
        asset_id=asset.id, document_type=document_type[:50], document_no=document_no.strip()[:120] or None,
        title=title.strip()[:200], issuer=issuer.strip()[:160] or None, issued_date=issued_date or None,
        expires_date=expires_date or None, status="valid", object_key=object_key, file_url=file_url,
        content_hash=content_hash, notes=notes.strip() or None, created_by_name=actor_name(current_user),
    )
    try:
        db.add(item); db.flush()
        log_project_action(db, project_id=asset.project_id, actor=current_user, action="document.created", entity_type="regulatory_document", entity_id=str(item.id), summary=f"为资产 {asset.code} 登记证照：{item.title}")
        serialized = serialize_regulatory_document(item)
        if serialized["computed_status"] in {"expired", "expiring"}:
            notify_project_participants(
                db, project, f"证照到期提醒：{item.title}", f"资产 {asset.code} · 到期日 {item.expires_date}",
                severity="high" if serialized["computed_status"] == "expired" else "medium",
                notification_type="document", entity_type="asset", entity_id=str(asset.id),
                identifiers={asset.responsible_name or ""}, roles={"manager"},
            )
        db.commit(); db.refresh(item)
    except Exception:
        db.rollback()
        if object_key and storage is not None:
            _safe_delete_object(storage, object_key)
        raise
    return {"success": True, "message": "证照已登记并完成文件哈希", "data": serialize_regulatory_document(item)}


@router.get("/projects/{project_id}/members")
def list_project_members(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    members = db.scalars(select(ProjectMember).where(ProjectMember.project_id == project_id).order_by(ProjectMember.created_at)).all()
    owner = db.get(User, project.owner_id)
    owner_item = {
        "id": f"owner:{project.owner_id}", "project_id": str(project.id), "user_id": str(project.owner_id),
        "username": owner.username if owner else "unknown", "nickname": owner.nickname if owner else None,
        "email": owner.email if owner else None, "role": "owner", "status": "active",
        "invited_by_name": None, "created_at": project.created_at, "updated_at": project.updated_at,
    }
    role = _project_role(db, project, current_user.id)
    permissions = {
        "manage_members": role == "owner", "manage_rules": role in {"owner", "manager", "analyst"},
        "manage_assets": role in {"owner", "manager", "analyst"},
        "manage_monitoring": role in {"owner", "manager", "analyst"},
        "close_cases": role in {"owner", "manager", "reviewer"},
        "field_work": role in {"owner", "manager", "analyst", "reviewer", "inspector"},
        "view_only": role == "viewer",
    }
    return {"success": True, "items": [owner_item, *[serialize_member(item) for item in members]], "current_role": role, "permissions": permissions}


@router.post("/projects/{project_id}/members")
def add_project_member(project_id: UUID, body: MemberInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, set())
    if body.role not in {"manager", "analyst", "reviewer", "inspector", "viewer"}:
        raise HTTPException(status_code=400, detail="成员角色无效")
    account = body.account.strip()
    target = db.scalar(select(User).where(or_(User.username == account, User.email == account)))
    if target is None:
        raise HTTPException(status_code=404, detail="没有找到该用户名或邮箱对应的已注册账户")
    if target.id == project.owner_id:
        raise HTTPException(status_code=409, detail="项目所有者无需重复添加")
    existing = db.scalar(select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.user_id == target.id))
    if existing is not None:
        existing.role = body.role
        existing.status = "active"
        item = existing
        action = "member.reactivated"
    else:
        item = ProjectMember(project_id=project_id, user_id=target.id, role=body.role, status="active", invited_by_name=actor_name(current_user))
        db.add(item)
        action = "member.added"
    db.flush()
    log_project_action(db, project_id=project_id, actor=current_user, action=action, entity_type="member", entity_id=str(item.id), summary=f"添加协作成员 {target.username}（{body.role}）")
    notify(db, target.id, f"你已加入项目：{project.name}", f"项目角色：{body.role}", notification_type="collaboration", entity_type="project", entity_id=str(project.id))
    db.commit(); db.refresh(item)
    return {"success": True, "message": "项目成员已添加", "data": serialize_member(item)}


@router.put("/members/{member_id}")
def update_project_member(member_id: UUID, body: MemberRoleInput, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = db.get(ProjectMember, member_id)
    if item is None:
        raise HTTPException(status_code=404, detail="项目成员不存在")
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, set())
    if body.role not in {"manager", "analyst", "reviewer", "inspector", "viewer"}:
        raise HTTPException(status_code=400, detail="成员角色无效")
    previous = item.role; item.role = body.role
    log_project_action(db, project_id=item.project_id, actor=current_user, action="member.role_changed", entity_type="member", entity_id=str(item.id), summary=f"成员 {item.user.username} 角色从 {previous} 调整为 {body.role}")
    notify(db, item.user_id, f"项目角色已调整：{project.name}", f"{previous} → {body.role}", notification_type="collaboration", entity_type="project", entity_id=str(project.id))
    db.commit(); db.refresh(item)
    return {"success": True, "message": "成员角色已更新", "data": serialize_member(item)}


@router.delete("/members/{member_id}")
def remove_project_member(member_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = db.get(ProjectMember, member_id)
    if item is None:
        raise HTTPException(status_code=404, detail="项目成员不存在")
    project = _project(db, current_user.id, item.project_id)
    _require_role(db, project, current_user.id, set())
    username = item.user.username
    removed_user_id = item.user_id
    log_project_action(db, project_id=item.project_id, actor=current_user, action="member.removed", entity_type="member", entity_id=str(item.id), summary=f"移除协作成员 {username}")
    notify(db, removed_user_id, f"你已退出项目：{project.name}", "项目所有者已移除你的协作权限。", notification_type="collaboration", entity_type="project", entity_id=str(project.id))
    db.delete(item); db.commit()
    return {"success": True, "message": "项目成员已移除"}


@router.get("/projects/{project_id}/audit-log")
def project_audit_log(
    project_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)], limit: int = Query(default=200, ge=1, le=1000),
):
    _project(db, current_user.id, project_id)
    items = db.scalars(select(ProjectAuditEvent).where(ProjectAuditEvent.project_id == project_id).order_by(ProjectAuditEvent.created_at.desc()).limit(limit)).all()
    return {"success": True, "items": [serialize_project_audit_event(item) for item in items]}


@router.get("/projects/{project_id}/calendar")
def project_governance_calendar(
    project_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)], days_ahead: int = Query(default=90, ge=7, le=366),
):
    """聚合案件、线索、专项、监测和证照期限，形成统一执行日历。"""
    _project(db, current_user.id, project_id)
    now = utc_now()
    horizon = now + timedelta(days=days_ahead)
    events: list[dict[str, Any]] = []

    def add_event(*, event_id, event_type: str, title: str, subtitle: str, due_at, severity: str, entity_type: str) -> None:
        if due_at is None:
            return
        due = due_at if due_at.tzinfo else due_at.replace(tzinfo=timezone.utc)
        if due > horizon:
            return
        overdue = due < now
        events.append({
            "id": f"{event_type}:{event_id}", "event_type": event_type,
            "entity_type": entity_type, "entity_id": str(event_id), "title": title,
            "subtitle": subtitle, "due_at": due, "severity": severity,
            "overdue": overdue, "days_until_due": (due.date() - now.date()).days,
        })

    cases = db.scalars(select(GovernanceCase).where(
        GovernanceCase.project_id == project_id, GovernanceCase.status != "closed",
        GovernanceCase.due_at.is_not(None),
    )).all()
    for item in cases:
        add_event(event_id=item.id, event_type="case_due", title=item.title,
                  subtitle=f"案件 {item.case_no} · {item.assignee_name or '待分派'}", due_at=item.due_at,
                  severity=item.priority, entity_type="case")
    reports = db.scalars(select(StakeholderReport).where(
        StakeholderReport.project_id == project_id,
        StakeholderReport.status.not_in({"converted", "merged", "rejected", "closed"}),
        StakeholderReport.due_at.is_not(None),
    )).all()
    for item in reports:
        add_event(event_id=item.id, event_type="stakeholder_due", title=item.title,
                  subtitle=f"社会线索 {item.report_no}", due_at=item.due_at,
                  severity=item.priority, entity_type="stakeholder_report")
    milestones = db.scalars(select(ProgramMilestone).join(RemediationProgram).where(
        RemediationProgram.project_id == project_id,
        RemediationProgram.status.not_in({"completed", "cancelled"}),
        ProgramMilestone.status != "completed", ProgramMilestone.due_at.is_not(None),
    )).all()
    for item in milestones:
        add_event(event_id=item.id, event_type="milestone_due", title=item.name,
                  subtitle=f"整改专项 {item.program.code} · {item.program.manager_name}", due_at=item.due_at,
                  severity="high" if item.status == "blocked" else "medium", entity_type="program_milestone")
    plans = db.scalars(select(MonitoringPlan).where(
        MonitoringPlan.project_id == project_id, MonitoringPlan.enabled.is_(True),
        MonitoringPlan.next_run_at.is_not(None),
    )).all()
    for item in plans:
        add_event(event_id=item.id, event_type="monitoring_due", title=item.name,
                  subtitle=f"周期监测 · 每 {item.cadence_days} 天", due_at=item.next_run_at,
                  severity="medium", entity_type="monitoring_plan")
    documents = db.scalars(select(RegulatoryDocument).join(LandAsset).where(
        LandAsset.project_id == project_id, RegulatoryDocument.expires_date.is_not(None),
    )).all()
    for item in documents:
        try:
            expires = datetime.fromisoformat(item.expires_date).replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        add_event(event_id=item.id, event_type="document_expiry", title=item.title,
                  subtitle=f"证照到期 · {item.asset.code}", due_at=expires,
                  severity="high" if expires < now else "medium", entity_type="regulatory_document")
    # 超期事项优先，但从最近刚超期的事项开始；未来事项按到期时间升序。
    # 避免长期历史积压在 1000 条上限内挤掉马上到期的新任务。
    events.sort(key=lambda value: (
        0 if value["overdue"] else 1,
        -value["due_at"].timestamp() if value["overdue"] else value["due_at"].timestamp(),
        value["title"],
    ))
    return {"success": True, "data": {
        "generated_at": now, "days_ahead": days_ahead,
        "summary": {
            "event_count": len(events), "overdue_count": sum(item["overdue"] for item in events),
            "due_within_7_days": sum(0 <= item["days_until_due"] <= 7 for item in events),
            "due_within_30_days": sum(0 <= item["days_until_due"] <= 30 for item in events),
        },
        "events": events[:1000],
    }}


@router.get("/projects/{project_id}/calendar.ics")
def export_project_governance_calendar(
    project_id: UUID, current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """导出标准 iCalendar，可订阅到 Outlook、Apple Calendar 等日历工具。"""
    data = project_governance_calendar(project_id, current_user, db, days_ahead=366)["data"]

    def escape(value: str) -> str:
        return str(value).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LandScope//Governance Calendar//ZH-CN",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "X-WR-CALNAME:LandScope 国土治理日历",
    ]
    priority_map = {"critical": 1, "high": 3, "medium": 5, "low": 7}
    generated = data["generated_at"].astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for event in data["events"]:
        due = event["due_at"].astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        lines.extend([
            "BEGIN:VEVENT", f"UID:{escape(event['id'])}@landscope",
            f"DTSTAMP:{generated}", f"DTSTART:{due}",
            f"SUMMARY:{escape(event['title'])}", f"DESCRIPTION:{escape(event['subtitle'])}",
            f"CATEGORIES:{escape(event['event_type'])}",
            f"PRIORITY:{priority_map.get(event['severity'], 5)}", "STATUS:CONFIRMED", "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    content = ("\r\n".join(lines) + "\r\n").encode("utf-8")
    return StreamingResponse(
        io.BytesIO(content), media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="landscope_calendar_{project_id}.ics"'},
    )


@router.get("/operations/health")
def governance_operations_health(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    project_id: UUID | None = Query(default=None),
    max_storage_checks: int = Query(default=500, ge=10, le=5000),
):
    if project_id:
        selected_project = _project(db, current_user.id, project_id)
        if max_storage_checks > 500:
            _require_role(db, selected_project, current_user.id, {"manager"})
        project_ids = [project_id]
    else:
        if max_storage_checks > 500:
            raise HTTPException(status_code=400, detail="深度存储检查必须指定单个项目")
        project_ids = _accessible_project_ids(db, current_user.id)
    cases = list(db.scalars(select(GovernanceCase).where(GovernanceCase.project_id.in_(project_ids))).all()) if project_ids else []
    assets = list(db.scalars(select(LandAsset).where(LandAsset.project_id.in_(project_ids))).all()) if project_ids else []
    analyses = list(db.scalars(select(ChangeAnalysis).where(ChangeAnalysis.project_id.in_(project_ids))).all()) if project_ids else []
    jobs = list(db.scalars(select(ChangeAnalysisJob).where(ChangeAnalysisJob.project_id.in_(project_ids))).all()) if project_ids else []
    storage = get_storage_client()
    missing_objects: list[dict[str, str]] = []
    storage_errors: list[dict[str, str]] = []
    referenced_keys: set[str] = set()
    checked_objects = 0

    def check_object(object_key: str | None, entity_type: str, entity_id: str) -> None:
        nonlocal checked_objects
        if not object_key or object_key in referenced_keys:
            return
        referenced_keys.add(object_key)
        if checked_objects >= max_storage_checks:
            return
        checked_objects += 1
        try:
            if not storage.exists(object_key):
                missing_objects.append({"type": entity_type, "entity_id": entity_id, "object_key": object_key})
        except Exception as exc:
            storage_errors.append({"type": entity_type, "entity_id": entity_id, "error": type(exc).__name__})

    for case in cases:
        for evidence in case.evidences:
            check_object(evidence.object_key, "case_evidence", str(evidence.id))
    for asset in assets:
        for document in asset.regulatory_documents:
            check_object(document.object_key, "regulatory_document", str(document.id))
    for analysis in analyses:
        check_object(analysis.before_image_key, "analysis_before_image", str(analysis.id))
        check_object(analysis.after_image_key, "analysis_after_image", str(analysis.id))
    for job in jobs:
        check_object(job.before_image_key, "analysis_job_before_image", str(job.id))
        check_object(job.after_image_key, "analysis_job_after_image", str(job.id))
    invalid_ledgers = [case for case in cases if not verify_ledger(case)]
    due_plans = list(db.scalars(select(MonitoringPlan).where(MonitoringPlan.project_id.in_(project_ids), MonitoringPlan.enabled.is_(True))).all()) if project_ids else []
    program_milestones = list(db.scalars(select(ProgramMilestone).join(RemediationProgram).where(
        RemediationProgram.project_id.in_(project_ids), RemediationProgram.status.not_in({"completed", "cancelled"}),
        ProgramMilestone.status != "completed", ProgramMilestone.due_at.is_not(None),
    )).all()) if project_ids else []
    now = utc_now()
    due_count = sum(bool(plan.next_run_at and (plan.next_run_at if plan.next_run_at.tzinfo else plan.next_run_at.replace(tzinfo=timezone.utc)) <= now) for plan in due_plans)
    overdue_milestone_count = sum(bool((item.due_at if item.due_at.tzinfo else item.due_at.replace(tzinfo=timezone.utc)) <= now) for item in program_milestones)
    open_reports = list(db.scalars(select(StakeholderReport).where(
        StakeholderReport.project_id.in_(project_ids),
        StakeholderReport.status.not_in({"converted", "merged", "rejected", "closed"}),
        StakeholderReport.due_at.is_not(None),
    )).all()) if project_ids else []
    overdue_report_count = sum(bool((item.due_at if item.due_at.tzinfo else item.due_at.replace(tzinfo=timezone.utc)) <= now) for item in open_reports)
    programs = list(db.scalars(select(RemediationProgram).where(RemediationProgram.project_id.in_(project_ids))).all()) if project_ids else []
    finance_issues = []
    valid_finance_types = {"budget_adjustment", "commitment", "payment", "refund"}
    for program in programs:
        finance = serialize_remediation_program(program)
        issue_reasons = []
        if finance["available_budget"] < 0:
            issue_reasons.append("可用预算为负数")
        if finance["actual_spend"] < 0:
            issue_reasons.append("退款累计超过实际支付")
        if max(finance["committed_amount"], finance["actual_spend"]) > finance["available_budget"]:
            issue_reasons.append("承诺或支出超过可用预算")
        if any(float(entry.amount) <= 0 or entry.entry_type not in valid_finance_types for entry in program.finance_entries):
            issue_reasons.append("资金流水含无效金额或类型")
        if issue_reasons:
            finance_issues.append({"program_id": str(program.id), "code": program.code, "reasons": issue_reasons})
    policies = list(db.scalars(select(ProjectRetentionPolicy).where(ProjectRetentionPolicy.project_id.in_(project_ids))).all()) if project_ids else []
    invalid_policies = [item for item in policies if item.legal_hold and not (item.legal_hold_reason or "").strip()]
    projects_without_policy = max(0, len(project_ids) - len(policies))
    stale_jobs = []
    for job in jobs:
        if job.status not in {"queued", "running", "cancelling"}:
            continue
        reference = job.started_at or job.updated_at or job.created_at
        reference = reference if reference.tzinfo else reference.replace(tzinfo=timezone.utc)
        threshold = timedelta(minutes=30 if job.status == "cancelling" else 60 if job.status == "queued" else 360)
        if now - reference > threshold:
            stale_jobs.append({"id": str(job.id), "project_id": str(job.project_id), "status": job.status, "stage": job.stage, "since": reference})
    healthy = not (missing_objects or storage_errors or invalid_ledgers or finance_issues or invalid_policies or stale_jobs)
    return {"success": True, "data": {
        "status": "healthy" if healthy else "degraded", "checked_at": now,
        "project_count": len(project_ids), "case_count": len(cases), "asset_count": len(assets), "analysis_count": len(analyses),
        "storage_reference_count": len(referenced_keys), "checked_storage_objects": checked_objects,
        "storage_checks_truncated": len(referenced_keys) > checked_objects,
        "missing_storage_object_count": len(missing_objects),
        "missing_storage_objects": missing_objects[:200], "invalid_ledger_count": len(invalid_ledgers),
        "storage_error_count": len(storage_errors), "storage_errors": storage_errors[:50],
        "invalid_ledger_cases": [{"id": str(item.id), "case_no": item.case_no} for item in invalid_ledgers[:100]],
        "due_monitoring_count": due_count,
        "overdue_program_milestone_count": overdue_milestone_count,
        "overdue_stakeholder_report_count": overdue_report_count,
        "finance_invariant_issue_count": len(finance_issues), "finance_invariant_issues": finance_issues[:100],
        "legal_hold_project_count": sum(item.legal_hold for item in policies),
        "invalid_retention_policy_count": len(invalid_policies),
        "projects_without_retention_policy_count": projects_without_policy,
        "stale_analysis_job_count": len(stale_jobs), "stale_analysis_jobs": stale_jobs[:100],
    }}


@router.post("/backups/validate")
async def validate_project_backup(
    current_user: Annotated[User, Depends(get_current_user)],
    file: UploadFile = File(...),
):
    max_archive_bytes = 2 * 1024 * 1024 * 1024
    archive_size = file.size
    if archive_size is None:
        file.file.seek(0, 2)
        archive_size = file.file.tell()
        file.file.seek(0)
    if archive_size > max_archive_bytes:
        raise HTTPException(status_code=413, detail="备份压缩文件不能超过 2GB")
    try:
        # UploadFile 已由 Starlette 使用内存/磁盘滚动临时文件托管，直接交给
        # ZipFile 随机读取，避免再次复制完整归档到进程内存。
        file.file.seek(0)
        archive = zipfile.ZipFile(file.file)
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="文件不是有效的 ZIP 备份") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > 20_000 or sum(info.file_size for info in infos) > 2 * 1024 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="备份解压规模超过安全限制")
        name_counts = Counter(info.filename.replace("\\", "/") for info in infos)
        if any(count > 1 for count in name_counts.values()):
            raise HTTPException(status_code=400, detail="备份包含重复或等价文件名，无法确定应校验的内容")
        if any(info.flag_bits & 0x1 for info in infos):
            raise HTTPException(status_code=400, detail="备份不能包含加密条目")
        if any(((info.external_attr >> 16) & 0o170000) == 0o120000 for info in infos):
            raise HTTPException(status_code=400, detail="备份不能包含符号链接")
        if any(info.file_size > 10 * 1024 * 1024 and info.file_size / max(1, info.compress_size) > 1000 for info in infos):
            raise HTTPException(status_code=413, detail="备份包含异常压缩比文件")
        unsafe_names = [info.filename for info in infos if unsafe_zip_name(info.filename)]
        if unsafe_names:
            raise HTTPException(status_code=400, detail="备份包含不安全的归档路径")
        names = set(archive.namelist())
        if "manifest.json" not in names:
            raise HTTPException(status_code=400, detail="备份缺少 manifest.json")
        if archive.getinfo("manifest.json").file_size > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="备份清单超过 10MB 安全限制")
        try:
            manifest = json.loads(archive.read("manifest.json"))
        except (json.JSONDecodeError, UnicodeDecodeError, zipfile.BadZipFile, RuntimeError, EOFError) as exc:
            raise HTTPException(status_code=400, detail="manifest.json 无法解析") from exc
        if not isinstance(manifest, dict):
            raise HTTPException(status_code=400, detail="manifest.json 根节点必须是对象")
        if manifest.get("format") != "landscope-project-backup-v1":
            raise HTTPException(status_code=400, detail="不支持的备份格式版本")
        issues: list[dict[str, Any]] = []
        checked = 0
        manifest_files = manifest.get("files", [])
        if not isinstance(manifest_files, list) or len(manifest_files) > 20_000:
            raise HTTPException(status_code=400, detail="备份文件清单格式无效或条目过多")
        declared_paths: set[str] = set()
        for entry in manifest_files:
            if not isinstance(entry, dict):
                issues.append({"path": None, "issue": "清单条目不是对象"})
                continue
            path = entry.get("path")
            if not isinstance(path, str) and path is not None:
                issues.append({"path": None, "issue": "清单路径必须是字符串"})
                continue
            if path and unsafe_zip_name(path):
                issues.append({"path": path, "issue": "清单包含不安全路径"})
                continue
            if path in declared_paths:
                issues.append({"path": path, "issue": "清单重复声明同一文件"})
                continue
            if path:
                declared_paths.add(path)
            if not path or entry.get("missing"):
                if entry.get("missing"):
                    issues.append({"path": path, "issue": "导出时源对象已缺失"})
                continue
            if path not in names:
                issues.append({"path": path, "issue": "备份内缺少清单文件"})
                continue
            checked += 1
            info = archive.getinfo(path)
            try:
                actual_hash, actual_size = sha256_zip_entry(archive, info)
            except (zipfile.BadZipFile, RuntimeError, EOFError) as exc:
                issues.append({"path": path, "issue": f"文件读取或 CRC 校验失败：{exc}"})
                continue
            if entry.get("sha256") != actual_hash:
                issues.append({"path": path, "issue": "SHA-256 不一致", "expected": entry.get("sha256"), "actual": actual_hash})
            if entry.get("size") is not None and entry.get("size") != actual_size:
                issues.append({"path": path, "issue": "文件大小与清单不一致", "expected": entry.get("size"), "actual": actual_size})
            if entry.get("hash_valid") is False:
                issues.append({"path": path, "issue": "归档对象与业务记录声明哈希不一致"})
        for unlisted in sorted(names - declared_paths - {"manifest.json", "README.txt"}):
            issues.append({"path": unlisted, "issue": "文件未登记在备份清单中"})
        required = {"project.json", "assets.json", "rules.json", "cases.json", "project_audit_log.json"}
        for missing in sorted(required - names):
            issues.append({"path": missing, "issue": "缺少必要项目数据"})
        return {"success": True, "data": {
            "valid": not issues, "format": manifest.get("format"), "project_id": manifest.get("project_id"),
            "generated_at": manifest.get("generated_at"), "checked_file_count": checked,
            "archive_file_count": len(infos), "issues": issues[:500],
            "validated_by": actor_name(current_user), "validated_at": utc_now(),
        }}


@router.get("/projects/{project_id}/backup.zip")
def download_project_backup(project_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    project = _project(db, current_user.id, project_id)
    _require_role(db, project, current_user.id, {"manager"})
    storage = get_storage_client()
    assets = list(db.scalars(select(LandAsset).where(LandAsset.project_id == project_id).order_by(LandAsset.code)).all())
    cases = list(db.scalars(select(GovernanceCase).where(GovernanceCase.project_id == project_id).order_by(GovernanceCase.created_at)).all())
    rules = list(db.scalars(select(PolicyRule).where(PolicyRule.project_id == project_id)).all())
    indicators = list(db.scalars(select(ComplianceIndicator).where(ComplianceIndicator.project_id == project_id)).all())
    plans = list(db.scalars(select(MonitoringPlan).where(MonitoringPlan.project_id == project_id)).all())
    audit_events = list(db.scalars(select(ProjectAuditEvent).where(ProjectAuditEvent.project_id == project_id).order_by(ProjectAuditEvent.created_at)).all())
    members = list(db.scalars(select(ProjectMember).where(ProjectMember.project_id == project_id)).all())
    programs = list(db.scalars(select(RemediationProgram).where(RemediationProgram.project_id == project_id)).unique().all())
    stakeholder_reports = list(db.scalars(select(StakeholderReport).where(StakeholderReport.project_id == project_id)).unique().all())
    temporary = tempfile.NamedTemporaryFile(prefix="landscope_backup_", suffix=".zip", delete=False)
    archive_path = Path(temporary.name)
    temporary.close()
    manifest: dict[str, Any] = {
        "format": "landscope-project-backup-v1", "project_id": str(project.id),
        "generated_at": utc_now().isoformat(), "scope": "business_records_and_evidence",
        "source_imagery_included": False, "files": [],
    }

    def write_json(archive, path: str, value: Any) -> None:
        content = json.dumps(value, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        archive.writestr(path, content)
        manifest["files"].append({"path": path, "sha256": hashlib.sha256(content).hexdigest(), "size": len(content)})

    def write_object(archive, path: str, object_key: str, declared_hash: str | None = None) -> None:
        if not storage.exists(object_key):
            manifest["files"].append({"path": path, "object_key": object_key, "missing": True, "declared_hash": declared_hash})
            return
        object_path = storage.download_to_temp(object_key, suffix=Path(path).suffix)
        try:
            actual_hash, size = sha256_file(object_path)
            archive.write(object_path, path)
            manifest["files"].append({"path": path, "object_key": object_key, "sha256": actual_hash, "declared_hash": declared_hash, "hash_valid": declared_hash is None or declared_hash == actual_hash, "size": size})
        finally:
            _remove_temporary_archive(object_path)

    try:
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
            write_json(archive, "project.json", {"id": str(project.id), "name": project.name, "description": project.description, "location": project.location, "boundary_geojson": project.boundary_geojson, "created_at": project.created_at})
            write_json(archive, "assets.json", [serialize_asset(item) for item in assets])
            write_json(archive, "rules.json", [serialize_rule(item) for item in rules])
            write_json(archive, "indicators.json", [serialize_indicator(item, details=True) for item in indicators])
            write_json(archive, "monitoring_plans.json", [serialize_monitoring_plan(item) for item in plans])
            write_json(archive, "remediation_programs.json", [serialize_remediation_program(item, details=True) for item in programs])
            write_json(archive, "stakeholder_reports.json", [serialize_stakeholder_report(item) for item in stakeholder_reports])
            write_json(archive, "cases.json", [serialize_case(item, details=True) for item in cases])
            write_json(archive, "project_audit_log.json", [serialize_project_audit_event(item) for item in audit_events])
            write_json(archive, "retention_policy.json", serialize_retention_policy(project.retention_policy) if project.retention_policy else None)
            write_json(archive, "members.json", [{"user_id": str(item.user_id), "username": item.user.username, "role": item.role, "status": item.status} for item in members])
            write_json(archive, "analyses.json", [{
            "id": str(item.id), "before_date": item.before_date, "after_date": item.after_date,
            "before_filename": item.before_filename, "after_filename": item.after_filename,
            "spatial_metadata": item.spatial_metadata, "summary": item.summary,
            "change_matrix": item.change_matrix, "detailed_change_matrix": item.detailed_change_matrix,
            "patches": item.patches, "patch_geojson": item.patch_geojson,
            "review_status": item.review_status, "review_comment": item.review_comment,
            "reviewed_by_name": item.reviewed_by_name, "reviewed_at": item.reviewed_at,
            "correction_history": [{
                "patch_id": value.patch_id, "version": value.version, "actor_name": value.actor_name,
                "original_values": value.original_values, "corrected_values": value.corrected_values,
                "note": value.note, "created_at": value.created_at,
            } for value in item.patch_corrections],
            "review_history": [{
                "actor_name": value.actor_name, "previous_status": value.previous_status,
                "new_status": value.new_status, "comment": value.comment, "created_at": value.created_at,
            } for value in item.review_events],
            "created_at": item.created_at,
            } for item in project.analyses])
            for case in cases:
                for evidence in case.evidences:
                    if evidence.object_key:
                        suffix = Path((evidence.metadata_json or {}).get("filename") or evidence.object_key).suffix
                        write_object(archive, f"objects/case_{case.case_no}/evidence_{evidence.id}{suffix}", evidence.object_key, evidence.content_hash)
            for asset in assets:
                safe_asset_code = "".join(character for character in asset.code if character.isalnum() or character in "._-")[:80] or str(asset.id)
                for document in asset.regulatory_documents:
                    if document.object_key:
                        write_object(archive, f"objects/asset_{safe_asset_code}/document_{document.id}{Path(document.object_key).suffix}", document.object_key, document.content_hash)
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
            archive.writestr("README.txt", "LandScope 项目业务归档（v1）。包含治理记录、分析数据、证据与证照；为控制归档规模，默认不重复打包遥感源影像。manifest.json 记录所有条目的 SHA-256、缺失状态和声明哈希一致性。备份不包含密码、联系方式明文、令牌或 API 密钥。")
        log_project_action(db, project_id=project_id, actor=current_user, action="project.backup_exported", entity_type="project", entity_id=str(project.id), summary="导出项目业务归档")
        db.commit()
    except Exception:
        db.rollback()
        _remove_temporary_archive(archive_path)
        raise
    return FileResponse(
        archive_path, media_type="application/zip", filename=f"landscope_backup_{project.id}.zip",
        background=BackgroundTask(_remove_temporary_archive, archive_path),
    )


@router.get("/notifications")
def list_notifications(current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)], unread_only: bool = False):
    query = select(GovernanceNotification).where(GovernanceNotification.user_id == current_user.id)
    if unread_only: query = query.where(GovernanceNotification.is_read.is_(False))
    items = db.scalars(query.order_by(GovernanceNotification.created_at.desc()).limit(100)).all()
    unread_count = db.scalar(select(func.count()).select_from(GovernanceNotification).where(
        GovernanceNotification.user_id == current_user.id, GovernanceNotification.is_read.is_(False),
    )) or 0
    return {"success": True, "items": [serialize_notification(item) for item in items], "unread_count": unread_count}


@router.put("/notifications/{notification_id}/read")
def read_notification(notification_id: UUID, current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    item = db.scalar(select(GovernanceNotification).where(GovernanceNotification.id == notification_id, GovernanceNotification.user_id == current_user.id))
    if item is None: raise HTTPException(status_code=404, detail="通知不存在")
    item.is_read = True; db.commit()
    return {"success": True, "message": "通知已读"}


@router.put("/notifications/read-all")
def read_all_notifications(current_user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    result = db.execute(update(GovernanceNotification).where(
        GovernanceNotification.user_id == current_user.id,
        GovernanceNotification.is_read.is_(False),
    ).values(is_read=True))
    db.commit()
    return {"success": True, "message": "全部通知已读", "updated_count": result.rowcount or 0}
