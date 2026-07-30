from __future__ import annotations

import hashlib
import json
import operator
import uuid
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    AuditProject,
    CaseEvidence,
    CaseLedgerEvent,
    ChangeAnalysis,
    ComplianceIndicator,
    FieldWorkOrder,
    GovernanceCase,
    GovernanceNotification,
    IndicatorObservation,
    LandAsset,
    MaintenanceLease,
    MonitoringPlan,
    PolicyRule,
    ProjectAuditEvent,
    ProjectMember,
    ProjectRetentionPolicy,
    ProgramFinanceEntry,
    ProgramMilestone,
    RemediationProgram,
    RegulatoryDocument,
    StakeholderReport,
    User,
)


CASE_STATUS_FLOW = {
    "new": {"triaged", "assigned", "closed"},
    "triaged": {"assigned", "closed"},
    "assigned": {"on_site", "rectifying", "closed"},
    "on_site": {"rectifying", "review", "closed"},
    "rectifying": {"review", "closed"},
    "review": {"rectifying", "closed"},
    "closed": {"reopened"},
    "reopened": {"assigned", "on_site", "rectifying", "closed"},
}

PRIORITY_SCORE = {"low": 25, "medium": 50, "high": 75, "critical": 95}
PRIORITY_SLA_HOURS = {"low": 240, "medium": 120, "high": 48, "critical": 12}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def actor_name(user) -> str:
    return user.nickname or user.username


def acquire_maintenance_lease(
    db: Session, *, name: str, holder_id: str, ttl_seconds: int = 240,
) -> bool:
    """通过条件更新或唯一主键插入原子取得跨进程租约。"""
    now = utc_now()
    expires_at = now + timedelta(seconds=max(30, ttl_seconds))
    claimed = db.execute(
        update(MaintenanceLease)
        .where(MaintenanceLease.name == name, MaintenanceLease.expires_at <= now)
        .values(holder_id=holder_id, acquired_at=now, expires_at=expires_at)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount == 1:
        db.commit()
        return True
    db.add(MaintenanceLease(
        name=name, holder_id=holder_id, acquired_at=now, expires_at=expires_at,
    ))
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def release_maintenance_lease(db: Session, *, name: str, holder_id: str) -> None:
    """只允许当前持有者释放租约，过期后不会误删新持有者的租约。"""
    db.execute(delete(MaintenanceLease).where(
        MaintenanceLease.name == name, MaintenanceLease.holder_id == holder_id,
    ))
    db.commit()


def _get_path(payload: dict[str, Any], path: str) -> Any:
    value: Any = payload
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def evaluate_condition(condition: dict[str, Any], payload: dict[str, Any]) -> tuple[bool, str]:
    """执行受限条件 DSL，不使用 eval，并返回可读解释。"""
    field = str(condition.get("field", "")).strip()
    op = str(condition.get("operator", "eq")).strip()
    expected = condition.get("value")
    actual = _get_path(payload, field)
    comparators = {
        "eq": operator.eq,
        "neq": operator.ne,
        "gt": operator.gt,
        "gte": operator.ge,
        "lt": operator.lt,
        "lte": operator.le,
    }
    try:
        if op in comparators:
            matched = comparators[op](actual, expected)
        elif op == "in":
            matched = actual in (expected or [])
        elif op == "not_in":
            matched = actual not in (expected or [])
        elif op == "contains":
            matched = expected in (actual or [])
        elif op == "between":
            low, high = expected
            matched = low <= actual <= high
        elif op == "exists":
            matched = (actual is not None) is bool(expected)
        else:
            matched = False
    except (TypeError, ValueError):
        matched = False
    return bool(matched), f"{field} {op} {expected!r}（实际 {actual!r}）"


def evaluate_rule(rule: PolicyRule, payload: dict[str, Any]) -> dict[str, Any]:
    evaluations = [evaluate_condition(condition, payload) for condition in (rule.conditions or [])]
    booleans = [value[0] for value in evaluations]
    matched = (all(booleans) if rule.match_mode == "all" else any(booleans)) if booleans else False
    return {
        "rule_id": str(rule.id),
        "rule_name": rule.name,
        "matched": matched,
        "severity": rule.severity,
        "score": rule.score,
        "sla_hours": rule.sla_hours,
        "explanations": [text for ok, text in evaluations if ok],
        "condition_results": [
            {"matched": ok, "explanation": text} for ok, text in evaluations
        ],
    }


def serialize_asset(item: LandAsset) -> dict[str, Any]:
    return {
        "id": str(item.id), "project_id": str(item.project_id), "code": item.code,
        "name": item.name, "asset_type": item.asset_type, "current_use": item.current_use,
        "planned_use": item.planned_use, "area_m2": item.area_m2, "geometry": item.geometry,
        "owner_name": item.owner_name, "responsible_name": item.responsible_name,
        "responsible_phone": item.responsible_phone, "contract_start": item.contract_start,
        "contract_end": item.contract_end, "status": item.status, "tags": item.tags or [],
        "attributes": item.attributes or {}, "case_count": len(item.cases),
        "open_case_count": sum(case.status != "closed" for case in item.cases),
        "created_at": item.created_at, "updated_at": item.updated_at,
    }


def serialize_rule(item: PolicyRule) -> dict[str, Any]:
    return {
        "id": str(item.id), "project_id": str(item.project_id), "name": item.name,
        "description": item.description, "category": item.category,
        "conditions": item.conditions or [], "match_mode": item.match_mode,
        "severity": item.severity, "score": item.score, "sla_hours": item.sla_hours,
        "auto_create_case": item.auto_create_case, "enabled": item.enabled,
        "version": item.version, "created_by_name": item.created_by_name,
        "created_at": item.created_at, "updated_at": item.updated_at,
    }


def serialize_work_order(item: FieldWorkOrder) -> dict[str, Any]:
    completed = sum(bool(check.get("checked")) for check in (item.checklist or []))
    total = len(item.checklist or [])
    return {
        "id": str(item.id), "case_id": str(item.case_id), "order_no": item.order_no,
        "title": item.title, "order_type": item.order_type, "status": item.status,
        "assignee_name": item.assignee_name, "scheduled_at": item.scheduled_at,
        "completed_at": item.completed_at, "checklist": item.checklist or [],
        "checklist_progress": round(completed / total, 4) if total else 0,
        "findings": item.findings, "longitude": item.longitude, "latitude": item.latitude,
        "accuracy_m": item.accuracy_m, "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_evidence(item: CaseEvidence) -> dict[str, Any]:
    return {
        "id": str(item.id), "case_id": str(item.case_id), "evidence_type": item.evidence_type,
        "title": item.title, "description": item.description, "object_key": item.object_key,
        "external_url": item.external_url, "content_hash": item.content_hash,
        "captured_at": item.captured_at, "captured_by_name": item.captured_by_name,
        "metadata": item.metadata_json or {}, "created_at": item.created_at,
    }


def serialize_ledger_event(item: CaseLedgerEvent) -> dict[str, Any]:
    return {
        "id": str(item.id), "sequence": item.sequence, "event_type": item.event_type,
        "actor_name": item.actor_name, "summary": item.summary, "payload": item.payload or {},
        "previous_hash": item.previous_hash, "event_hash": item.event_hash,
        "created_at": item.created_at,
    }


def serialize_case(item: GovernanceCase, details: bool = False) -> dict[str, Any]:
    now = utc_now()
    due_at = aware(item.due_at)
    overdue = bool(due_at and item.status != "closed" and due_at < now)
    data = {
        "id": str(item.id), "project_id": str(item.project_id),
        "asset_id": str(item.asset_id) if item.asset_id else None,
        "asset_code": item.asset.code if item.asset else None,
        "asset_name": item.asset.name if item.asset else None,
        "analysis_id": str(item.analysis_id) if item.analysis_id else None,
        "rule_id": str(item.rule_id) if item.rule_id else None, "case_no": item.case_no,
        "title": item.title, "description": item.description, "source": item.source,
        "source_ref": item.source_ref, "category": item.category, "priority": item.priority,
        "risk_score": item.risk_score, "risk_explanation": item.risk_explanation or [],
        "status": item.status, "assignee_name": item.assignee_name,
        "reporter_name": item.reporter_name, "due_at": item.due_at, "overdue": overdue,
        "location_text": item.location_text, "geometry": item.geometry,
        "resolution": item.resolution, "closed_at": item.closed_at,
        "work_order_count": len(item.work_orders),
        "pending_work_order_count": sum(order.status != "completed" for order in item.work_orders),
        "evidence_count": len(item.evidences), "created_at": item.created_at,
        "updated_at": item.updated_at,
    }
    if details:
        data.update(
            work_orders=[serialize_work_order(value) for value in sorted(item.work_orders, key=lambda x: x.created_at, reverse=True)],
            evidences=[serialize_evidence(value) for value in sorted(item.evidences, key=lambda x: x.created_at, reverse=True)],
            ledger=[serialize_ledger_event(value) for value in sorted(item.events, key=lambda x: x.sequence)],
            ledger_valid=verify_ledger(item),
        )
    return data


def serialize_monitoring_plan(item: MonitoringPlan) -> dict[str, Any]:
    next_run = aware(item.next_run_at)
    return {
        "id": str(item.id), "project_id": str(item.project_id), "name": item.name,
        "source_type": item.source_type, "cadence_days": item.cadence_days,
        "enabled": item.enabled, "next_run_at": item.next_run_at,
        "last_run_at": item.last_run_at, "thresholds": item.thresholds or {},
        "recipients": item.recipients or [], "created_by_name": item.created_by_name,
        "due": bool(item.enabled and next_run and next_run <= utc_now()),
        "created_at": item.created_at, "updated_at": item.updated_at,
    }


def serialize_notification(item: GovernanceNotification) -> dict[str, Any]:
    return {
        "id": str(item.id), "notification_type": item.notification_type, "title": item.title,
        "content": item.content, "entity_type": item.entity_type, "entity_id": item.entity_id,
        "severity": item.severity, "is_read": item.is_read, "created_at": item.created_at,
    }


def indicator_status(item: ComplianceIndicator) -> str:
    if item.current_value is None:
        return "unreported"
    current = float(item.current_value)
    target = float(item.target_value)
    warning = float(item.warning_value) if item.warning_value is not None else None
    if item.direction == "min":
        if current >= target:
            return "normal"
        boundary = warning if warning is not None else target * 0.9
        return "warning" if current >= boundary else "exceeded"
    if item.direction == "exact":
        tolerance = abs(float(item.warning_value or 0))
        delta = abs(current - target)
        return "normal" if delta <= tolerance else "exceeded"
    if current <= target:
        boundary = warning if warning is not None else target * 0.85
        return "warning" if current >= boundary else "normal"
    return "exceeded"


def serialize_observation(item: IndicatorObservation) -> dict[str, Any]:
    return {
        "id": str(item.id), "value": item.value, "observed_at": item.observed_at,
        "source": item.source, "note": item.note, "actor_name": item.actor_name,
        "created_at": item.created_at,
    }


def serialize_indicator(item: ComplianceIndicator, details: bool = False) -> dict[str, Any]:
    ordered = sorted(item.observations, key=lambda value: value.observed_at, reverse=True)
    trend = None
    if len(ordered) >= 2:
        trend = round(float(ordered[0].value) - float(ordered[1].value), 6)
    status = indicator_status(item)
    target = float(item.target_value)
    current = float(item.current_value) if item.current_value is not None else None
    attainment = None
    if current is not None and target != 0:
        attainment = current / target if item.direction == "min" else target / max(current, 1e-12)
    data = {
        "id": str(item.id), "project_id": str(item.project_id), "code": item.code,
        "name": item.name, "category": item.category, "unit": item.unit,
        "direction": item.direction, "target_value": item.target_value,
        "warning_value": item.warning_value, "current_value": item.current_value,
        "period": item.period, "responsible_name": item.responsible_name,
        "description": item.description, "auto_create_case": item.auto_create_case,
        "enabled": item.enabled, "status": status,
        "attainment_ratio": round(max(0.0, min(float(attainment), 10.0)), 6) if attainment is not None else None,
        "trend": trend, "observation_count": len(ordered),
        "last_observed_at": ordered[0].observed_at if ordered else None,
        "created_at": item.created_at, "updated_at": item.updated_at,
    }
    if details:
        data["observations"] = [serialize_observation(value) for value in ordered]
    return data


def serialize_regulatory_document(item: RegulatoryDocument) -> dict[str, Any]:
    today = utc_now().date()
    days_to_expiry = None
    computed_status = item.status
    if item.expires_date:
        try:
            expires = datetime.fromisoformat(item.expires_date).date()
            days_to_expiry = (expires - today).days
            computed_status = "expired" if days_to_expiry < 0 else ("expiring" if days_to_expiry <= 30 else "valid")
        except ValueError:
            computed_status = "date_invalid"
    elif item.status == "valid":
        computed_status = "perpetual"
    return {
        "id": str(item.id), "asset_id": str(item.asset_id), "asset_code": item.asset.code,
        "asset_name": item.asset.name, "project_id": str(item.asset.project_id),
        "document_type": item.document_type, "document_no": item.document_no,
        "title": item.title, "issuer": item.issuer, "issued_date": item.issued_date,
        "expires_date": item.expires_date, "status": item.status,
        "computed_status": computed_status, "days_to_expiry": days_to_expiry,
        "file_url": item.file_url, "content_hash": item.content_hash, "notes": item.notes,
        "created_by_name": item.created_by_name, "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_member(item: ProjectMember) -> dict[str, Any]:
    return {
        "id": str(item.id), "project_id": str(item.project_id), "user_id": str(item.user_id),
        "username": item.user.username, "nickname": item.user.nickname,
        "email": item.user.email, "role": item.role, "status": item.status,
        "invited_by_name": item.invited_by_name, "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_project_audit_event(item: ProjectAuditEvent) -> dict[str, Any]:
    return {
        "id": str(item.id), "project_id": str(item.project_id), "actor_name": item.actor_name,
        "action": item.action, "entity_type": item.entity_type, "entity_id": item.entity_id,
        "summary": item.summary, "payload": item.payload or {}, "created_at": item.created_at,
    }


def serialize_retention_policy(item: ProjectRetentionPolicy) -> dict[str, Any]:
    return {
        "id": str(item.id), "project_id": str(item.project_id),
        "evidence_retention_days": item.evidence_retention_days,
        "source_imagery_retention_days": item.source_imagery_retention_days,
        "closed_case_archive_days": item.closed_case_archive_days,
        "retain_audit_log_forever": item.retain_audit_log_forever,
        "legal_hold": item.legal_hold, "legal_hold_reason": item.legal_hold_reason,
        "updated_by_name": item.updated_by_name, "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_program_milestone(item: ProgramMilestone) -> dict[str, Any]:
    due_at = aware(item.due_at)
    return {
        "id": str(item.id), "program_id": str(item.program_id), "name": item.name,
        "status": item.status, "weight": item.weight, "due_at": item.due_at,
        "completed_at": item.completed_at, "note": item.note,
        "sort_order": item.sort_order,
        "overdue": bool(item.status != "completed" and due_at and due_at < utc_now()),
        "created_at": item.created_at, "updated_at": item.updated_at,
    }


def serialize_program_finance_entry(item: ProgramFinanceEntry) -> dict[str, Any]:
    return {
        "id": str(item.id), "program_id": str(item.program_id),
        "entry_type": item.entry_type, "amount": float(item.amount),
        "occurred_at": item.occurred_at, "vendor_name": item.vendor_name,
        "reference_no": item.reference_no, "description": item.description,
        "actor_name": item.actor_name, "created_at": item.created_at,
    }


def serialize_remediation_program(item: RemediationProgram, details: bool = False) -> dict[str, Any]:
    milestones = sorted(item.milestones, key=lambda value: (value.sort_order, value.created_at))
    total_weight = sum(max(0, value.weight) for value in milestones)
    completed_weight = sum(max(0, value.weight) for value in milestones if value.status == "completed")
    linked_cases = [value.case for value in item.case_links]
    closed_cases = sum(value.status == "closed" for value in linked_cases)
    progress = (
        completed_weight / total_weight if total_weight
        else closed_cases / len(linked_cases) if linked_cases else (1.0 if item.status == "completed" else 0.0)
    )
    entries = sorted(item.finance_entries, key=lambda value: (value.occurred_at, value.created_at))
    adjustments = sum(float(value.amount) for value in entries if value.entry_type == "budget_adjustment")
    commitments = sum(float(value.amount) for value in entries if value.entry_type == "commitment")
    payments = sum(float(value.amount) for value in entries if value.entry_type == "payment")
    refunds = sum(float(value.amount) for value in entries if value.entry_type == "refund")
    available_budget = float(item.budget_amount) + adjustments
    actual_spend = payments - refunds
    due_at = aware(item.due_at)
    overdue_milestones = sum(bool(value.status != "completed" and aware(value.due_at) and aware(value.due_at) < utc_now()) for value in milestones)
    budget_usage = actual_spend / available_budget if available_budget > 0 else 0.0
    schedule_overdue = bool(item.status not in {"completed", "cancelled"} and due_at and due_at < utc_now())
    risk_reasons = []
    if schedule_overdue:
        risk_reasons.append("专项已超过计划完成时间")
    if overdue_milestones:
        risk_reasons.append(f"{overdue_milestones} 个里程碑超期")
    if budget_usage > 1:
        risk_reasons.append("实际支出已超过可用预算")
    if max(commitments, actual_spend) > available_budget and available_budget > 0:
        risk_reasons.append("资金承诺或实际支出可能突破预算")
    risk_level = "critical" if budget_usage > 1 or schedule_overdue else "high" if overdue_milestones else "medium" if risk_reasons else "low"
    data = {
        "id": str(item.id), "project_id": str(item.project_id), "code": item.code,
        "name": item.name, "program_type": item.program_type, "status": item.status,
        "manager_name": item.manager_name, "budget_amount": float(item.budget_amount),
        "available_budget": round(available_budget, 2), "committed_amount": round(commitments, 2),
        "actual_spend": round(actual_spend, 2), "remaining_budget": round(available_budget - actual_spend, 2),
        "budget_usage_ratio": round(budget_usage, 6), "target_area_m2": item.target_area_m2,
        "start_at": item.start_at, "due_at": item.due_at, "completed_at": item.completed_at,
        "objective": item.objective, "progress_ratio": round(progress, 6),
        "case_count": len(linked_cases), "closed_case_count": closed_cases,
        "open_case_count": len(linked_cases) - closed_cases,
        "milestone_count": len(milestones), "overdue_milestone_count": overdue_milestones,
        "schedule_overdue": schedule_overdue, "risk_level": risk_level, "risk_reasons": risk_reasons,
        "created_by_name": item.created_by_name, "created_at": item.created_at,
        "updated_at": item.updated_at,
    }
    if details:
        data.update(
            milestones=[serialize_program_milestone(value) for value in milestones],
            finance_entries=[serialize_program_finance_entry(value) for value in reversed(entries)],
            cases=[serialize_case(value) for value in sorted(linked_cases, key=lambda case: case.created_at, reverse=True)],
        )
    return data


def remediation_portfolio(items: list[RemediationProgram]) -> dict[str, Any]:
    programs = [serialize_remediation_program(item, details=True) for item in items]
    active = [item for item in programs if item["status"] not in {"completed", "cancelled"}]
    total_budget = sum(item["available_budget"] for item in programs)
    total_spend = sum(item["actual_spend"] for item in programs)
    return {
        "summary": {
            "program_count": len(programs), "active_program_count": len(active),
            "at_risk_program_count": sum(item["risk_level"] in {"high", "critical"} for item in active),
            "total_budget": round(total_budget, 2), "total_spend": round(total_spend, 2),
            "budget_usage_ratio": round(total_spend / total_budget, 6) if total_budget else 0,
            "linked_case_count": sum(item["case_count"] for item in programs),
            "overdue_milestone_count": sum(item["overdue_milestone_count"] for item in active),
        },
        "items": programs,
    }


def remediation_completion_blockers(item: RemediationProgram) -> dict[str, int]:
    """返回专项结项前仍未闭环的业务数量，供接口、批处理和测试复用。"""
    return {
        "incomplete_milestones": sum(value.status != "completed" for value in item.milestones),
        "open_cases": sum(value.case.status != "closed" for value in item.case_links),
    }


def program_finance_violation(item: RemediationProgram, entry_type: str, amount: float) -> str | None:
    """校验追加式资金流水，不依赖前端，防止超预算和过度退款。"""
    if entry_type not in {"budget_adjustment", "commitment", "payment", "refund"}:
        return "资金流水类型无效"
    if amount <= 0:
        return "资金流水金额必须大于 0"
    current = serialize_remediation_program(item)
    if entry_type == "refund" and amount > current["actual_spend"]:
        return "退款金额不能超过当前累计实际支出"
    if entry_type == "payment" and current["actual_spend"] + amount > current["available_budget"]:
        return "本次支付将超过专项可用预算，请先追加预算调整流水"
    if entry_type == "commitment" and current["committed_amount"] + amount > current["available_budget"]:
        return "本次资金承诺将超过专项可用预算"
    return None


def serialize_stakeholder_report(item: StakeholderReport) -> dict[str, Any]:
    due_at = aware(item.due_at)
    return {
        "id": str(item.id), "project_id": str(item.project_id), "report_no": item.report_no,
        "channel": item.channel, "reporter_type": item.reporter_type,
        "reporter_alias": item.reporter_alias, "contact_masked": item.contact_masked,
        "privacy_consent": item.privacy_consent, "title": item.title,
        "description": item.description, "category": item.category, "priority": item.priority,
        "status": item.status, "location_text": item.location_text, "geometry": item.geometry,
        "due_at": item.due_at,
        "overdue": bool(item.status not in {"converted", "merged", "closed", "rejected"} and due_at and due_at < utc_now()),
        "duplicate_of_id": str(item.duplicate_of_id) if item.duplicate_of_id else None,
        "duplicate_of_report_no": item.duplicate_of.report_no if item.duplicate_of else None,
        "converted_case_id": str(item.converted_case_id) if item.converted_case_id else None,
        "converted_case_no": item.converted_case.case_no if item.converted_case else None,
        "triage_note": item.triage_note, "submitted_at": item.submitted_at,
        "created_by_name": item.created_by_name, "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def log_project_action(
    db: Session, *, project_id, actor, action: str, entity_type: str,
    summary: str, entity_id: str | None = None, payload: dict[str, Any] | None = None,
) -> ProjectAuditEvent:
    item = ProjectAuditEvent(
        project_id=project_id,
        actor_id=actor.id if actor is not None else None,
        actor_name=actor_name(actor) if actor is not None else "系统",
        action=action, entity_type=entity_type, entity_id=entity_id,
        summary=summary, payload=payload or {},
    )
    db.add(item)
    return item


def append_ledger_event(
    db: Session, case: GovernanceCase, event_type: str, actor: str,
    summary: str, payload: dict[str, Any] | None = None,
) -> CaseLedgerEvent:
    previous = max(case.events, key=lambda value: value.sequence, default=None)
    sequence = (previous.sequence + 1) if previous else 1
    previous_hash = previous.event_hash if previous else "0" * 64
    canonical = json.dumps(
        {
            "case_id": str(case.id), "sequence": sequence, "event_type": event_type,
            "actor_name": actor, "summary": summary, "payload": payload or {},
            "previous_hash": previous_hash,
        },
        ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str,
    )
    event = CaseLedgerEvent(
        case=case, sequence=sequence, event_type=event_type, actor_name=actor,
        summary=summary, payload=payload or {}, previous_hash=previous_hash,
        event_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    )
    db.add(event)
    return event


def verify_ledger(case: GovernanceCase) -> bool:
    previous_hash = "0" * 64
    for event in sorted(case.events, key=lambda value: value.sequence):
        canonical = json.dumps(
            {
                "case_id": str(case.id), "sequence": event.sequence,
                "event_type": event.event_type, "actor_name": event.actor_name,
                "summary": event.summary, "payload": event.payload or {},
                "previous_hash": previous_hash,
            },
            ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str,
        )
        expected = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        if event.previous_hash != previous_hash or event.event_hash != expected:
            return False
        previous_hash = event.event_hash
    return True


def make_case_number() -> str:
    return f"LS-{utc_now():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def make_work_order_number() -> str:
    return f"WO-{utc_now():%Y%m%d}-{uuid.uuid4().hex[:7].upper()}"


def make_stakeholder_report_number() -> str:
    return f"SR-{utc_now():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def mask_contact(value: str | None) -> str | None:
    normalized = (value or "").strip()
    if not normalized:
        return None
    if "@" in normalized:
        local, domain = normalized.rsplit("@", 1)
        return f"{local[:1]}***@{domain}" if domain else "***"
    digits = "".join(character for character in normalized if character.isdigit())
    if len(digits) >= 7:
        return f"***{digits[-4:]}"
    return f"{normalized[:1]}***{normalized[-1:]}" if len(normalized) > 1 else "***"


def stakeholder_privacy_violation(contact: str | None, privacy_consent: bool) -> str | None:
    if (contact or "").strip() and not privacy_consent:
        return "录入联系方式前必须确认已取得隐私处理同意"
    return None


def normalized_report_title(value: str) -> str:
    return "".join(character.lower() for character in value if character.isalnum())


def duplicate_stakeholder_reports(
    reports: list[StakeholderReport], *, contact_fingerprint: str | None,
    title: str, category: str,
) -> list[StakeholderReport]:
    normalized_title = normalized_report_title(title)
    return [value for value in reports if (
        (contact_fingerprint and value.contact_fingerprint == contact_fingerprint)
        or (normalized_report_title(value.title) == normalized_title and value.category == category)
    )]


def notify(
    db: Session, user_id, title: str, content: str, severity: str = "info",
    notification_type: str = "case", entity_type: str | None = None,
    entity_id: str | None = None,
) -> GovernanceNotification:
    item = GovernanceNotification(
        user_id=user_id, notification_type=notification_type, title=title, content=content,
        entity_type=entity_type, entity_id=entity_id, severity=severity,
    )
    db.add(item)
    return item


def notify_project_participants(
    db: Session, project: AuditProject, title: str, content: str, *,
    severity: str = "info", notification_type: str = "case",
    entity_type: str | None = None, entity_id: str | None = None,
    roles: set[str] | None = None, identifiers: set[str] | None = None,
    include_owner: bool = True,
) -> int:
    """按项目角色或用户名/昵称/邮箱投递，并对同一用户去重。"""
    normalized_identifiers = {value.strip().lower() for value in (identifiers or set()) if value and value.strip()}
    recipient_ids = {project.owner_id} if include_owner else set()
    memberships = db.scalars(select(ProjectMember).where(
        ProjectMember.project_id == project.id, ProjectMember.status == "active",
    )).all()
    for membership in memberships:
        user = membership.user
        identity_values = {
            str(user.username or "").strip().lower(), str(user.email or "").strip().lower(),
            str(user.nickname or "").strip().lower(),
        }
        if (roles and membership.role in roles) or (normalized_identifiers and normalized_identifiers & identity_values):
            recipient_ids.add(membership.user_id)
    # 项目所有者也可能由用户名出现在计划收件人中；上方集合天然去重。
    owner = db.get(User, project.owner_id)
    if owner and normalized_identifiers & {
        str(owner.username or "").strip().lower(), str(owner.email or "").strip().lower(),
        str(owner.nickname or "").strip().lower(),
    }:
        recipient_ids.add(owner.id)
    for user_id in recipient_ids:
        notify(
            db, user_id, title, content, severity=severity,
            notification_type=notification_type, entity_type=entity_type, entity_id=entity_id,
        )
    return len(recipient_ids)


def create_case(
    db: Session, *, project_id, reporter: str, title: str, description: str | None,
    source: str, category: str, priority: str, owner_id, asset_id=None,
    analysis_id=None, rule_id=None, source_ref: str | None = None,
    risk_score: int | None = None, explanations: list[str] | None = None,
    due_at: datetime | None = None, assignee_name: str | None = None,
    location_text: str | None = None, geometry: dict | None = None,
) -> GovernanceCase:
    normalized_priority = priority if priority in PRIORITY_SCORE else "medium"
    due = due_at or (utc_now() + timedelta(hours=PRIORITY_SLA_HOURS[normalized_priority]))
    item = GovernanceCase(
        project_id=project_id, asset_id=asset_id, analysis_id=analysis_id, rule_id=rule_id,
        case_no=make_case_number(), title=title.strip(), description=description,
        source=source, source_ref=source_ref, category=category, priority=normalized_priority,
        risk_score=max(0, min(100, risk_score if risk_score is not None else PRIORITY_SCORE[normalized_priority])),
        risk_explanation=explanations or [], status="assigned" if assignee_name else "new",
        assignee_name=assignee_name, reporter_name=reporter, due_at=due,
        location_text=location_text, geometry=geometry,
    )
    db.add(item)
    db.flush()
    append_ledger_event(
        db, item, "case_created", reporter, "案件创建",
        {"source": source, "priority": normalized_priority, "risk_score": item.risk_score},
    )
    notify(
        db, owner_id, f"新案件 {item.case_no}", item.title,
        severity=normalized_priority, entity_type="case", entity_id=str(item.id),
    )
    return item


def create_case_idempotently(db: Session, **values) -> tuple[GovernanceCase, bool]:
    """Create one source-linked case, returning the winner of a concurrent insert."""
    project_id = values.get("project_id")
    source_ref = values.get("source_ref")
    if not source_ref:
        return create_case(db, **values), True
    existing = db.scalar(select(GovernanceCase).where(
        GovernanceCase.project_id == project_id, GovernanceCase.source_ref == source_ref,
    ))
    if existing is not None:
        return existing, False
    try:
        with db.begin_nested():
            item = create_case(db, **values)
        return item, True
    except IntegrityError:
        existing = db.scalar(select(GovernanceCase).where(
            GovernanceCase.project_id == project_id, GovernanceCase.source_ref == source_ref,
        ))
        if existing is None:
            raise
        return existing, False


def transition_case(
    db: Session, item: GovernanceCase, new_status: str, actor: str,
    comment: str | None = None, assignee_name: str | None = None,
    resolution: str | None = None,
) -> None:
    if new_status == item.status:
        return
    allowed = CASE_STATUS_FLOW.get(item.status, set())
    if new_status not in allowed:
        raise ValueError(f"案件不能从 {item.status} 直接流转到 {new_status}")
    previous = item.status
    item.status = new_status
    if assignee_name is not None:
        item.assignee_name = assignee_name.strip() or None
    if resolution is not None:
        item.resolution = resolution.strip() or None
    if new_status == "closed":
        if not (item.resolution or resolution):
            raise ValueError("关闭案件前必须填写处置结论")
        item.closed_at = utc_now()
    elif previous == "closed":
        item.closed_at = None
    append_ledger_event(
        db, item, "status_changed", actor, f"案件从 {previous} 流转到 {new_status}",
        {"from": previous, "to": new_status, "comment": comment, "assignee_name": item.assignee_name, "resolution": item.resolution},
    )


def _analysis_signal(patch: dict[str, Any], analysis: ChangeAnalysis) -> dict[str, Any]:
    return {
        "source": "remote_sensing", "analysis_id": str(analysis.id),
        "patch_id": patch.get("id"), "area_m2": patch.get("area_m2", 0),
        "outside_boundary": bool(patch.get("outside_boundary")),
        "outside_area_m2": patch.get("outside_area_m2", 0),
        "from_id": patch.get("from_id"), "to_id": patch.get("to_id"),
        "from_name_cn": patch.get("from_name_cn"), "to_name_cn": patch.get("to_name_cn"),
        "risk_level": patch.get("risk_level"),
        "visual_support_ratio": patch.get("visual_support_ratio", 0),
        "evidence_level": patch.get("evidence_level"),
        "dismissed": bool(patch.get("dismissed")),
    }


def best_asset_match(db: Session, project_id, geometry: dict | None) -> tuple[LandAsset | None, float]:
    if not geometry:
        return None, 0.0
    try:
        from shapely.geometry import shape

        patch_shape = shape(geometry)
        if patch_shape.is_empty or patch_shape.area <= 0:
            return None, 0.0
        best, best_ratio = None, 0.0
        assets = db.scalars(select(LandAsset).where(LandAsset.project_id == project_id, LandAsset.status == "active")).all()
        for asset in assets:
            if not asset.geometry:
                continue
            asset_shape = shape(asset.geometry)
            if asset_shape.is_empty or not patch_shape.intersects(asset_shape):
                continue
            ratio = float(patch_shape.intersection(asset_shape).area / patch_shape.area)
            if ratio > best_ratio:
                best, best_ratio = asset, ratio
        return best, best_ratio
    except Exception:
        return None, 0.0


def geometry_centroid(geometry: dict | None) -> tuple[float, float] | None:
    if not geometry:
        return None
    try:
        from shapely.geometry import shape

        centroid = shape(geometry).centroid
        return float(centroid.x), float(centroid.y)
    except Exception:
        try:
            if geometry.get("type") == "Point":
                x, y = geometry["coordinates"][:2]
                return float(x), float(y)
        except (KeyError, TypeError, ValueError):
            pass
    return None


def _distance_between(left: tuple[float, float], right: tuple[float, float]) -> tuple[float, str]:
    lon1, lat1 = left
    lon2, lat2 = right
    if all((-180 <= value <= 180) for value in (lon1, lon2)) and all((-90 <= value <= 90) for value in (lat1, lat2)):
        radius_km = 6371.0088
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlambda = math.radians(lon2 - lon1)
        a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
        return radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0, 1 - a))), "kilometer"
    return math.dist(left, right), "map_unit"


def plan_inspection_route(
    cases: list[GovernanceCase], start: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """先考虑业务紧迫度，再用最近邻生成透明、确定性的巡查顺序。"""
    located: list[tuple[GovernanceCase, tuple[float, float]]] = []
    unlocated = []
    for item in cases:
        point = geometry_centroid(item.geometry or (item.asset.geometry if item.asset else None))
        if point is None:
            unlocated.append(item)
        else:
            located.append((item, point))
    if not located:
        return {"stops": [], "unlocated_cases": [serialize_case(item) for item in unlocated], "total_distance": 0, "distance_unit": "kilometer"}
    current = start or located[0][1]
    remaining = located[:]
    stops = []
    total_distance = 0.0
    distance_unit = "kilometer"
    now = utc_now()
    while remaining:
        ranked = []
        for item, point in remaining:
            distance, unit = _distance_between(current, point)
            due = aware(item.due_at)
            overdue = bool(due and due < now)
            urgency = {"critical": 4, "high": 3, "medium": 2, "low": 1}.get(item.priority, 1)
            # 超期与紧急案件优先；同一优先层内再走最近的点。
            priority_band = int(overdue) * 10 + urgency
            ranked.append((-priority_band, distance, item.created_at, item, point, unit))
        _, distance, _, item, point, unit = min(ranked, key=lambda value: value[:3])
        total_distance += distance
        distance_unit = unit
        stops.append({
            "sequence": len(stops) + 1, "case": serialize_case(item),
            "coordinate": [round(point[0], 8), round(point[1], 8)],
            "distance_from_previous": round(distance, 3), "distance_unit": unit,
            "reason": "超期优先" if serialize_case(item)["overdue"] else f"{item.priority} 风险优先",
        })
        current = point
        remaining = [(candidate, candidate_point) for candidate, candidate_point in remaining if candidate.id != item.id]
    return {
        "stops": stops, "unlocated_cases": [serialize_case(item) for item in unlocated],
        "total_distance": round(total_distance, 3), "distance_unit": distance_unit,
        "algorithm": "urgency_banded_nearest_neighbor",
    }


def ingest_analysis_signals(
    db: Session, *, analysis: ChangeAnalysis, rules: list[PolicyRule],
    reporter: str, owner_id,
) -> dict[str, Any]:
    # 局部导入规避服务模块顶层循环依赖。
    from app.services.change_audit_service import ChangeAuditService

    evaluated = 0
    matches: list[dict[str, Any]] = []
    created: list[GovernanceCase] = []
    feature_geometry = {
        int((feature.get("properties") or {}).get("id", -1)): feature.get("geometry")
        for feature in (analysis.patch_geojson or {}).get("features", [])
    }
    for patch in ChangeAuditService.effective_patches(analysis):
        if patch.get("dismissed"):
            continue
        signal = _analysis_signal(patch, analysis)
        geometry = feature_geometry.get(int(patch.get("id", -1)))
        matched_asset, overlap_ratio = best_asset_match(db, analysis.project_id, geometry)
        for rule in rules:
            evaluated += 1
            result = evaluate_rule(rule, signal)
            if not result["matched"]:
                continue
            result["patch_id"] = patch.get("id")
            result["asset_id"] = str(matched_asset.id) if matched_asset else None
            result["asset_overlap_ratio"] = round(overlap_ratio, 6)
            matches.append(result)
            source_ref = f"analysis:{analysis.id}:patch:{patch.get('id')}:rule:{rule.id}:v{rule.version}"
            existing = db.scalar(select(GovernanceCase).where(
                GovernanceCase.project_id == analysis.project_id,
                GovernanceCase.source_ref == source_ref,
            ))
            if existing is not None or not rule.auto_create_case:
                continue
            priority = rule.severity if rule.severity in PRIORITY_SCORE else "medium"
            item, was_created = create_case_idempotently(
                db, project_id=analysis.project_id, reporter=reporter,
                title=f"{rule.name}：斑块 #{patch.get('id')}",
                description=f"{patch.get('from_name_cn')} → {patch.get('to_name_cn')}，面积 {patch.get('area_m2', 0):,.2f} m²",
                source="remote_sensing", source_ref=source_ref, category=rule.category,
                priority=priority, owner_id=owner_id, analysis_id=analysis.id, rule_id=rule.id,
                asset_id=matched_asset.id if matched_asset else None,
                risk_score=rule.score, explanations=result["explanations"],
                due_at=utc_now() + timedelta(hours=rule.sla_hours), geometry=geometry,
                location_text=f"自动匹配 {matched_asset.code} · {matched_asset.name}（覆盖 {overlap_ratio:.1%}）" if matched_asset else None,
            )
            if was_created:
                created.append(item)
    return {"evaluated": evaluated, "matches": matches, "created_cases": created}


def dashboard(projects: list, cases: list[GovernanceCase], assets: list[LandAsset], plans: list[MonitoringPlan]) -> dict[str, Any]:
    now = utc_now()
    open_cases = [item for item in cases if item.status != "closed"]
    overdue = [item for item in open_cases if aware(item.due_at) and aware(item.due_at) < now]
    status_counts = Counter(item.status for item in cases)
    priority_counts = Counter(item.priority for item in open_cases)
    source_counts = Counter(item.source for item in cases)
    assignee_workload = defaultdict(lambda: {"open": 0, "overdue": 0, "critical": 0})
    for item in open_cases:
        name = item.assignee_name or "未分派"
        assignee_workload[name]["open"] += 1
        assignee_workload[name]["overdue"] += int(item in overdue)
        assignee_workload[name]["critical"] += int(item.priority == "critical")
    closed = [item for item in cases if item.status == "closed" and item.closed_at and item.created_at]
    cycle_hours = [
        max(0.0, (aware(item.closed_at) - aware(item.created_at)).total_seconds() / 3600)
        for item in closed
    ]
    sla_closed = [item for item in closed if not item.due_at or aware(item.closed_at) <= aware(item.due_at)]
    total_asset_area = sum(item.area_m2 or 0 for item in assets)
    week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    weekly = []
    for offset in range(11, -1, -1):
        start = week_start - timedelta(weeks=offset)
        end = start + timedelta(weeks=1)
        weekly.append({
            "week": start.date().isoformat(),
            "opened": sum(bool(aware(item.created_at) and start <= aware(item.created_at) < end) for item in cases),
            "closed": sum(bool(aware(item.closed_at) and start <= aware(item.closed_at) < end) for item in cases),
        })
    aging = {"within_24h": 0, "one_to_three_days": 0, "three_to_seven_days": 0, "over_seven_days": 0}
    for item in open_cases:
        hours = max(0.0, (now - aware(item.created_at)).total_seconds() / 3600)
        if hours <= 24:
            aging["within_24h"] += 1
        elif hours <= 72:
            aging["one_to_three_days"] += 1
        elif hours <= 168:
            aging["three_to_seven_days"] += 1
        else:
            aging["over_seven_days"] += 1
    asset_case_counts = Counter(item.asset_id for item in open_cases if item.asset_id)
    asset_by_id = {item.id: item for item in assets}
    recurring_assets = [
        {"asset_id": str(asset_id), "code": asset_by_id[asset_id].code, "name": asset_by_id[asset_id].name, "open_case_count": count}
        for asset_id, count in asset_case_counts.most_common(10) if asset_id in asset_by_id
    ]
    return {
        "generated_at": now,
        "kpis": {
            "project_count": len(projects), "asset_count": len(assets),
            "managed_area_m2": round(total_asset_area, 2), "case_count": len(cases),
            "open_case_count": len(open_cases), "overdue_case_count": len(overdue),
            "critical_case_count": sum(item.priority == "critical" for item in open_cases),
            "unassigned_case_count": sum(not item.assignee_name for item in open_cases),
            "sla_compliance_ratio": round(len(sla_closed) / len(closed), 4) if closed else 1.0,
            "average_resolution_hours": round(sum(cycle_hours) / len(cycle_hours), 2) if cycle_hours else 0,
            "due_monitoring_count": sum(bool(plan.enabled and aware(plan.next_run_at) and aware(plan.next_run_at) <= now) for plan in plans),
            "open_risk_exposure": sum(item.risk_score for item in open_cases),
        },
        "case_status": dict(status_counts), "open_priority": dict(priority_counts),
        "case_source": dict(source_counts),
        "weekly_flow": weekly, "case_aging": aging, "recurring_assets": recurring_assets,
        "assignee_workload": [
            {"assignee_name": name, **values}
            for name, values in sorted(assignee_workload.items(), key=lambda pair: (-pair[1]["overdue"], -pair[1]["open"]))
        ],
        "urgent_cases": [serialize_case(item) for item in sorted(
            open_cases,
            key=lambda value: (not (aware(value.due_at) and aware(value.due_at) < now), -value.risk_score, aware(value.due_at) or now + timedelta(days=999)),
        )[:10]],
    }


def project_insights(
    project, analyses: list[ChangeAnalysis], cases: list[GovernanceCase],
    assets: list[LandAsset], rules: list[PolicyRule], indicators: list[ComplianceIndicator],
) -> dict[str, Any]:
    """生成可解释的长期治理洞察，不依赖外部模型或不可复核的黑盒评分。"""
    from app.services.change_audit_service import ChangeAuditService

    now = utc_now()
    open_cases = [item for item in cases if item.status != "closed"]
    closed_cases = [item for item in cases if item.status == "closed"]
    overdue_ids = {
        item.id for item in open_cases if aware(item.due_at) and aware(item.due_at) < now
    }
    cases_by_asset: dict[Any, list[GovernanceCase]] = defaultdict(list)
    cases_by_rule: dict[Any, list[GovernanceCase]] = defaultdict(list)
    for item in cases:
        if item.asset_id:
            cases_by_asset[item.asset_id].append(item)
        if item.rule_id:
            cases_by_rule[item.rule_id].append(item)

    analysis_timeline = []
    for item in sorted(analyses, key=lambda value: (value.after_date, value.created_at)):
        summary = ChangeAuditService.serialize_analysis(item, details=False)["summary"]
        analysis_timeline.append({
            "analysis_id": str(item.id), "before_date": item.before_date,
            "after_date": item.after_date,
            "changed_area_m2": summary.get("effective_matrix_changed_area_m2", summary.get("changed_area_m2", 0)),
            "change_ratio": summary.get("effective_matrix_change_ratio", summary.get("change_ratio", 0)),
            "high_risk_area_m2": summary.get("effective_high_risk_area_m2", summary.get("high_risk_area_m2", 0)),
            "patch_count": summary.get("effective_patch_count", summary.get("patch_count", 0)),
            "statistics_basis": summary.get("statistics_basis", "automatic"),
            "review_status": item.review_status,
        })

    asset_profiles = []
    for asset in assets:
        asset_cases = cases_by_asset.get(asset.id, [])
        asset_open = [item for item in asset_cases if item.status != "closed"]
        asset_overdue = [item for item in asset_open if item.id in overdue_ids]
        expired_documents = 0
        expiring_documents = 0
        for document in asset.regulatory_documents:
            document_status = serialize_regulatory_document(document)["computed_status"]
            expired_documents += int(document_status == "expired")
            expiring_documents += int(document_status == "expiring")
        missing_fields = [
            label for present, label in (
                (asset.geometry, "空间边界"), (asset.responsible_name, "责任人"),
                (asset.planned_use, "规划用途"), (asset.area_m2 > 0, "面积"),
            ) if not present
        ]
        exposure = sum(item.risk_score for item in asset_open)
        score = min(100, round(
            exposure * 0.35 + len(asset_overdue) * 18 + expired_documents * 12
            + expiring_documents * 5 + max(0, len(asset_cases) - 1) * 4 + len(missing_fields) * 3
        ))
        asset_profiles.append({
            "asset_id": str(asset.id), "code": asset.code, "name": asset.name,
            "area_m2": asset.area_m2, "risk_score": score,
            "risk_level": "critical" if score >= 80 else "high" if score >= 60 else "medium" if score >= 30 else "low",
            "case_count": len(asset_cases), "open_case_count": len(asset_open),
            "overdue_case_count": len(asset_overdue), "risk_exposure": exposure,
            "expired_document_count": expired_documents,
            "expiring_document_count": expiring_documents,
            "recurrence_count": max(0, len(asset_cases) - 1),
            "missing_fields": missing_fields,
        })
    asset_profiles.sort(key=lambda value: (-value["risk_score"], -value["open_case_count"], value["code"]))

    rule_effectiveness = []
    for rule in rules:
        matched_cases = cases_by_rule.get(rule.id, [])
        matched_closed = [item for item in matched_cases if item.status == "closed"]
        cycle_hours = [
            max(0.0, (aware(item.closed_at) - aware(item.created_at)).total_seconds() / 3600)
            for item in matched_closed if item.closed_at and item.created_at
        ]
        overdue_open = sum(item.id in overdue_ids for item in matched_cases)
        rule_effectiveness.append({
            "rule_id": str(rule.id), "name": rule.name, "version": rule.version,
            "enabled": rule.enabled, "severity": rule.severity,
            "case_count": len(matched_cases), "open_case_count": len(matched_cases) - len(matched_closed),
            "closed_case_count": len(matched_closed), "overdue_open_count": overdue_open,
            "closure_ratio": round(len(matched_closed) / len(matched_cases), 4) if matched_cases else None,
            "average_resolution_hours": round(sum(cycle_hours) / len(cycle_hours), 2) if cycle_hours else None,
            "needs_tuning": bool(len(matched_cases) >= 5 and (not matched_closed or overdue_open / len(matched_cases) >= 0.4)),
        })
    rule_effectiveness.sort(key=lambda value: (-value["case_count"], value["name"]))

    asset_fields_total = max(1, len(assets) * 4)
    asset_fields_complete = sum(
        bool(item.geometry) + bool(item.responsible_name) + bool(item.planned_use) + bool(item.area_m2 > 0)
        for item in assets
    )
    case_fields_total = max(1, len(open_cases) * 4)
    case_fields_complete = sum(
        bool(item.asset_id) + bool(item.assignee_name) + bool(item.geometry or (item.asset and item.asset.geometry)) + bool(item.evidences)
        for item in open_cases
    )
    reviewed_analyses = sum(item.review_status in {"approved", "rejected"} for item in analyses)
    data_quality = {
        "asset_completeness": round(asset_fields_complete / asset_fields_total, 4) if assets else 1.0,
        "case_completeness": round(case_fields_complete / case_fields_total, 4) if open_cases else 1.0,
        "analysis_review_coverage": round(reviewed_analyses / len(analyses), 4) if analyses else 1.0,
        "unlocated_open_cases": sum(not (item.geometry or (item.asset and item.asset.geometry)) for item in open_cases),
        "unassigned_open_cases": sum(not item.assignee_name for item in open_cases),
        "open_cases_without_evidence": sum(not item.evidences for item in open_cases),
        "assets_without_geometry": sum(not item.geometry for item in assets),
    }
    quality_score = round(100 * (
        data_quality["asset_completeness"] * 0.35
        + data_quality["case_completeness"] * 0.4
        + data_quality["analysis_review_coverage"] * 0.25
    ))
    data_quality["score"] = quality_score

    flow = dashboard([project], cases, assets, project.monitoring_plans).get("weekly_flow", [])
    recent = flow[-4:]
    opened_recent = sum(item["opened"] for item in recent)
    closed_recent = sum(item["closed"] for item in recent)
    indicator_states = Counter(indicator_status(item) for item in indicators if item.enabled)
    recommendations = []
    if overdue_ids:
        recommendations.append(f"优先处置 {len(overdue_ids)} 个超期案件，并重新校准责任人负荷。")
    if opened_recent > closed_recent:
        recommendations.append(f"近四周新增 {opened_recent} 件、闭环 {closed_recent} 件，积压仍在扩大。")
    if data_quality["unlocated_open_cases"]:
        recommendations.append(f"补齐 {data_quality['unlocated_open_cases']} 个未定位案件，避免巡查排线出现盲点。")
    if indicator_states.get("exceeded", 0):
        recommendations.append(f"有 {indicator_states['exceeded']} 项管控指标越界，应与整改案件联动复查。")
    if not recommendations:
        recommendations.append("当前未发现显著治理积压，建议维持周期监测并持续提高台账完整度。")

    return {
        "generated_at": now, "project_id": str(project.id),
        "analysis_timeline": analysis_timeline,
        "asset_risk_profiles": asset_profiles,
        "rule_effectiveness": rule_effectiveness,
        "data_quality": data_quality,
        "portfolio": {
            "open_case_count": len(open_cases), "closed_case_count": len(closed_cases),
            "overdue_case_count": len(overdue_ids),
            "four_week_opened": opened_recent, "four_week_closed": closed_recent,
            "backlog_delta": opened_recent - closed_recent,
            "recurring_asset_count": sum(item["recurrence_count"] > 0 for item in asset_profiles),
            "indicator_status": dict(indicator_states),
        },
        "recommendations": recommendations,
    }


def simulate_governance_capacity(
    cases: list[GovernanceCase], *, horizon_weeks: int, available_staff: float,
    productive_hours_per_staff_week: float, average_effort_hours_per_case: float,
    incoming_cases_per_week: float | None = None, target_backlog: int = 0,
) -> dict[str, Any]:
    """透明的治理产能沙盘，所有假设均返回前端供业务人员调整。"""
    now = utc_now()
    open_cases = [item for item in cases if item.status != "closed"]
    observation_start = now - timedelta(weeks=8)
    observed_arrivals = sum(bool(aware(item.created_at) and aware(item.created_at) >= observation_start) for item in cases)
    derived_arrival_rate = observed_arrivals / 8
    arrival_rate = derived_arrival_rate if incoming_cases_per_week is None else max(0.0, incoming_cases_per_week)
    weekly_hours = max(0.0, available_staff) * productive_hours_per_staff_week
    weekly_capacity = weekly_hours / average_effort_hours_per_case if average_effort_hours_per_case else 0.0
    backlog = float(len(open_cases))
    forecast = []
    total_completed = 0.0
    for week in range(1, horizon_weeks + 1):
        opening = backlog
        arrivals = arrival_rate
        completed = min(opening + arrivals, weekly_capacity)
        backlog = max(0.0, opening + arrivals - completed)
        total_completed += completed
        forecast.append({
            "week": week, "opening_backlog": round(opening, 2),
            "expected_arrivals": round(arrivals, 2), "capacity": round(weekly_capacity, 2),
            "expected_completed": round(completed, 2), "closing_backlog": round(backlog, 2),
        })
    required_weekly_throughput = arrival_rate + max(0, len(open_cases) - target_backlog) / horizon_weeks
    required_staff = math.ceil(
        required_weekly_throughput * average_effort_hours_per_case / productive_hours_per_staff_week
    ) if productive_hours_per_staff_week else 0
    net_burn = weekly_capacity - arrival_rate
    weeks_to_target = None
    if len(open_cases) <= target_backlog:
        weeks_to_target = 0
    elif net_burn > 0:
        weeks_to_target = math.ceil((len(open_cases) - target_backlog) / net_burn)
    critical_open = sum(item.priority == "critical" for item in open_cases)
    overdue_open = sum(bool(aware(item.due_at) and aware(item.due_at) < now) for item in open_cases)
    risk = "critical" if weekly_capacity < arrival_rate and open_cases else "high" if weekly_capacity <= arrival_rate and open_cases else "medium" if overdue_open else "low"
    recommendations = []
    if required_staff > available_staff:
        recommendations.append(f"为在 {horizon_weeks} 周内将积压降至 {target_backlog} 件，建议至少配置 {required_staff} 名等效全职人员。")
    if weekly_capacity < arrival_rate:
        recommendations.append(f"当前周产能 {weekly_capacity:.1f} 件低于预计新增 {arrival_rate:.1f} 件，积压会持续扩大。")
    if overdue_open:
        recommendations.append(f"现有积压含 {overdue_open} 个超期案件，应从常规产能中预留紧急处置时段。")
    if not recommendations:
        recommendations.append("现有人员配置可覆盖预计新增量，并能在目标周期内逐步消化积压。")
    return {
        "generated_at": now, "risk_level": risk,
        "current": {"open_backlog": len(open_cases), "critical_open": critical_open, "overdue_open": overdue_open},
        "assumptions": {
            "horizon_weeks": horizon_weeks, "available_staff": available_staff,
            "productive_hours_per_staff_week": productive_hours_per_staff_week,
            "average_effort_hours_per_case": average_effort_hours_per_case,
            "incoming_cases_per_week": round(arrival_rate, 3),
            "arrival_rate_source": "eight_week_history" if incoming_cases_per_week is None else "user_input",
            "target_backlog": target_backlog,
        },
        "capacity": {
            "weekly_case_capacity": round(weekly_capacity, 3),
            "required_staff": required_staff, "staff_gap": max(0, required_staff - available_staff),
            "weeks_to_target": weeks_to_target, "forecast_completed": round(total_completed, 2),
            "forecast_closing_backlog": round(backlog, 2),
        },
        "forecast": forecast, "recommendations": recommendations,
    }


def process_governance_maintenance(db: Session) -> dict[str, int]:
    """幂等处理 SLA 越界、证照到期和监测到期提醒。"""
    now = utc_now()
    stats = {"sla_breaches": 0, "document_alerts": 0, "monitoring_alerts": 0, "program_milestone_alerts": 0, "stakeholder_report_alerts": 0}
    cases = db.scalars(
        select(GovernanceCase)
        .where(GovernanceCase.status != "closed", GovernanceCase.due_at.is_not(None))
        .order_by(GovernanceCase.id).with_for_update()
    ).all()
    escalation = {"low": "medium", "medium": "high", "high": "critical", "critical": "critical"}
    for item in cases:
        if aware(item.due_at) >= now or any(event.event_type == "sla_breached" for event in item.events):
            continue
        previous = item.priority
        item.priority = escalation.get(item.priority, item.priority)
        item.risk_score = max(item.risk_score, PRIORITY_SCORE.get(item.priority, item.risk_score))
        append_ledger_event(
            db, item, "sla_breached", "系统", "案件超过处置时限，风险自动升级",
            {"previous_priority": previous, "new_priority": item.priority, "due_at": aware(item.due_at).isoformat()},
        )
        notify_project_participants(
            db, item.project, f"案件已超期：{item.case_no}",
            f"{item.title}，风险由 {previous} 升级为 {item.priority}", severity="critical",
            notification_type="sla", entity_type="case", entity_id=str(item.id),
            roles={"manager", "reviewer"}, identifiers={item.assignee_name or ""},
        )
        stats["sla_breaches"] += 1

    documents = db.scalars(select(RegulatoryDocument).where(RegulatoryDocument.expires_date.is_not(None))).all()
    for item in documents:
        serialized = serialize_regulatory_document(item)
        if serialized["computed_status"] not in {"expired", "expiring"}:
            continue
        marker = f"{item.expires_date}:{serialized['computed_status']}"
        previous_event = db.scalar(select(ProjectAuditEvent).where(
            ProjectAuditEvent.project_id == item.asset.project_id,
            ProjectAuditEvent.action == "document.expiry_alerted",
            ProjectAuditEvent.entity_id == str(item.id),
        ).order_by(ProjectAuditEvent.created_at.desc()).limit(1))
        if previous_event and (previous_event.payload or {}).get("marker") == marker:
            continue
        db.add(ProjectAuditEvent(
            project_id=item.asset.project_id, actor_id=None, actor_name="系统",
            action="document.expiry_alerted", entity_type="regulatory_document", entity_id=str(item.id),
            summary=f"证照到期提醒：{item.title}", payload={"marker": marker, "expires_date": item.expires_date},
        ))
        notify_project_participants(
            db, item.asset.project, f"证照到期提醒：{item.title}",
            f"资产 {item.asset.code}，到期日 {item.expires_date}",
            severity="high" if serialized["computed_status"] == "expired" else "medium",
            notification_type="document", entity_type="asset", entity_id=str(item.asset_id),
            roles={"manager"}, identifiers={item.asset.responsible_name or ""},
        )
        stats["document_alerts"] += 1

    plans = db.scalars(select(MonitoringPlan).where(MonitoringPlan.enabled.is_(True), MonitoringPlan.next_run_at.is_not(None))).all()
    for item in plans:
        if aware(item.next_run_at) > now:
            continue
        marker = aware(item.next_run_at).isoformat()
        previous_event = db.scalar(select(ProjectAuditEvent).where(
            ProjectAuditEvent.project_id == item.project_id,
            ProjectAuditEvent.action == "monitoring.due_alerted",
            ProjectAuditEvent.entity_id == str(item.id),
        ).order_by(ProjectAuditEvent.created_at.desc()).limit(1))
        if previous_event and (previous_event.payload or {}).get("marker") == marker:
            continue
        db.add(ProjectAuditEvent(
            project_id=item.project_id, actor_id=None, actor_name="系统", action="monitoring.due_alerted",
            entity_type="monitoring_plan", entity_id=str(item.id), summary=f"监测计划到期：{item.name}",
            payload={"marker": marker},
        ))
        notify_project_participants(
            db, item.project, f"监测计划已到期：{item.name}",
            "请安排数据采集或现场巡查，并在完成后归档本周期。", severity="medium",
            notification_type="monitoring", entity_type="monitoring_plan", entity_id=str(item.id),
            roles={"manager", "analyst"}, identifiers=set(item.recipients or []),
        )
        stats["monitoring_alerts"] += 1

    milestones = db.scalars(select(ProgramMilestone).where(
        ProgramMilestone.status != "completed", ProgramMilestone.due_at.is_not(None)
    )).all()
    for item in milestones:
        if aware(item.due_at) >= now or item.program.status in {"completed", "cancelled"}:
            continue
        marker = aware(item.due_at).isoformat()
        previous_event = db.scalar(select(ProjectAuditEvent).where(
            ProjectAuditEvent.project_id == item.program.project_id,
            ProjectAuditEvent.action == "program.milestone_overdue_alerted",
            ProjectAuditEvent.entity_id == str(item.id),
        ).order_by(ProjectAuditEvent.created_at.desc()).limit(1))
        if previous_event and (previous_event.payload or {}).get("marker") == marker:
            continue
        db.add(ProjectAuditEvent(
            project_id=item.program.project_id, actor_id=None, actor_name="系统",
            action="program.milestone_overdue_alerted", entity_type="program_milestone", entity_id=str(item.id),
            summary=f"整改专项里程碑超期：{item.program.code} · {item.name}", payload={"marker": marker},
        ))
        notify_project_participants(
            db, item.program.project, f"专项里程碑超期：{item.name}",
            f"{item.program.code} · {item.program.name}，负责人 {item.program.manager_name}",
            severity="high", notification_type="program", entity_type="remediation_program", entity_id=str(item.program_id),
            roles={"manager"}, identifiers={item.program.manager_name},
        )
        stats["program_milestone_alerts"] += 1

    reports = db.scalars(select(StakeholderReport).where(
        StakeholderReport.status.not_in({"converted", "merged", "rejected", "closed"}),
        StakeholderReport.due_at.is_not(None),
    )).all()
    for item in reports:
        if aware(item.due_at) >= now:
            continue
        marker = aware(item.due_at).isoformat()
        previous_event = db.scalar(select(ProjectAuditEvent).where(
            ProjectAuditEvent.project_id == item.project_id,
            ProjectAuditEvent.action == "stakeholder_report.overdue_alerted",
            ProjectAuditEvent.entity_id == str(item.id),
        ).order_by(ProjectAuditEvent.created_at.desc()).limit(1))
        if previous_event and (previous_event.payload or {}).get("marker") == marker:
            continue
        db.add(ProjectAuditEvent(
            project_id=item.project_id, actor_id=None, actor_name="系统",
            action="stakeholder_report.overdue_alerted", entity_type="stakeholder_report", entity_id=str(item.id),
            summary=f"社会线索响应超期：{item.report_no}", payload={"marker": marker},
        ))
        notify_project_participants(
            db, item.project, f"社会线索响应超期：{item.report_no}", item.title,
            severity="high", notification_type="stakeholder_report", entity_type="stakeholder_report", entity_id=str(item.id),
            roles={"manager", "reviewer"},
        )
        stats["stakeholder_report_alerts"] += 1
    db.commit()
    return stats
