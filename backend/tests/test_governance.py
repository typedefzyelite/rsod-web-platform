import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.governance_service import (
    evaluate_condition,
    evaluate_rule,
    duplicate_stakeholder_reports,
    indicator_status,
    plan_inspection_route,
    program_finance_violation,
    remediation_completion_blockers,
    serialize_remediation_program,
    serialize_case,
    simulate_governance_capacity,
    stakeholder_privacy_violation,
    verify_ledger,
)


def test_rule_dsl_supports_nested_values_without_eval():
    payload = {"signal": {"area_m2": 1500}, "outside_boundary": True}
    assert evaluate_condition({"field": "signal.area_m2", "operator": "gte", "value": 1000}, payload)[0]
    assert evaluate_condition({"field": "outside_boundary", "operator": "eq", "value": True}, payload)[0]
    assert not evaluate_condition({"field": "__import__", "operator": "eq", "value": "os"}, payload)[0]


def test_rule_match_is_explainable():
    rule = SimpleNamespace(
        id="rule-1", name="红线外大面积扰动", match_mode="all", severity="critical",
        score=95, sla_hours=12,
        conditions=[
            {"field": "outside_boundary", "operator": "eq", "value": True},
            {"field": "area_m2", "operator": "gte", "value": 1000},
        ],
    )
    result = evaluate_rule(rule, {"outside_boundary": True, "area_m2": 1300})
    assert result["matched"] is True
    assert result["score"] == 95
    assert len(result["explanations"]) == 2


def test_case_serialization_marks_overdue_and_counts_work():
    case = SimpleNamespace(
        id="case-1", project_id="project-1", asset_id=None, asset=None, analysis_id=None,
        rule_id=None, case_no="LS-1", title="测试案件", description=None, source="manual",
        source_ref=None, category="other", priority="high", risk_score=80, risk_explanation=[],
        status="assigned", assignee_name="巡查员", reporter_name="管理员",
        due_at=datetime.now(timezone.utc) - timedelta(hours=1), location_text=None, geometry=None,
        resolution=None, closed_at=None, created_at=datetime.now(timezone.utc), updated_at=None,
        work_orders=[SimpleNamespace(status="pending")], evidences=[], events=[],
    )
    result = serialize_case(case)
    assert result["overdue"] is True
    assert result["pending_work_order_count"] == 1


def test_hash_ledger_detects_tampering():
    case_id = "case-hash"
    previous_hash = "0" * 64
    payload = {"status": "new"}
    canonical = json.dumps(
        {
            "case_id": case_id, "sequence": 1, "event_type": "case_created",
            "actor_name": "测试员", "summary": "案件创建", "payload": payload,
            "previous_hash": previous_hash,
        },
        ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str,
    )
    event = SimpleNamespace(
        sequence=1, event_type="case_created", actor_name="测试员", summary="案件创建",
        payload=payload, previous_hash=previous_hash,
        event_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    )
    case = SimpleNamespace(id=case_id, events=[event])
    assert verify_ledger(case) is True
    event.summary = "内容被修改"
    assert verify_ledger(case) is False


def test_compliance_indicator_direction_changes_status():
    maximum = SimpleNamespace(current_value=12, target_value=10, warning_value=8, direction="max")
    minimum = SimpleNamespace(current_value=95, target_value=100, warning_value=90, direction="min")
    assert indicator_status(maximum) == "exceeded"
    assert indicator_status(minimum) == "warning"


def test_route_planner_prioritizes_overdue_case():
    now = datetime.now(timezone.utc)

    def case(case_id, priority, due_at, coordinate):
        return SimpleNamespace(
            id=case_id, project_id="project-1", asset_id=None, asset=None, analysis_id=None,
            rule_id=None, case_no=case_id, title=case_id, description=None, source="manual",
            source_ref=None, category="other", priority=priority, risk_score=50,
            risk_explanation=[], status="assigned", assignee_name="巡查员", reporter_name="管理员",
            due_at=due_at, location_text=None, geometry={"type": "Point", "coordinates": coordinate},
            resolution=None, closed_at=None, created_at=now, updated_at=now,
            work_orders=[], evidences=[], events=[],
        )

    urgent = case("critical", "critical", now + timedelta(hours=5), [116.40, 39.90])
    overdue = case("overdue", "medium", now - timedelta(hours=1), [116.41, 39.91])
    route = plan_inspection_route([urgent, overdue], start=(116.39, 39.89))
    assert route["stops"][0]["case"]["case_no"] == "overdue"
    assert route["distance_unit"] == "kilometer"


def test_capacity_sandbox_exposes_staff_gap_and_backlog_forecast():
    now = datetime.now(timezone.utc)
    cases = []
    for index in range(20):
        cases.append(SimpleNamespace(
            status="assigned", priority="critical" if index < 2 else "medium",
            created_at=now - timedelta(days=index),
            due_at=now - timedelta(hours=1) if index < 4 else now + timedelta(days=5),
        ))
    result = simulate_governance_capacity(
        cases, horizon_weeks=12, available_staff=2,
        productive_hours_per_staff_week=24, average_effort_hours_per_case=12,
        incoming_cases_per_week=4, target_backlog=0,
    )
    assert result["capacity"]["weekly_case_capacity"] == 4
    assert result["capacity"]["required_staff"] == 3
    assert result["capacity"]["forecast_closing_backlog"] == 20
    assert result["risk_level"] == "high"
    assert len(result["forecast"]) == 12


def test_remediation_program_cannot_complete_with_open_work():
    program = SimpleNamespace(
        milestones=[SimpleNamespace(status="completed"), SimpleNamespace(status="blocked")],
        case_links=[SimpleNamespace(case=SimpleNamespace(status="closed")), SimpleNamespace(case=SimpleNamespace(status="assigned"))],
    )
    assert remediation_completion_blockers(program) == {"incomplete_milestones": 1, "open_cases": 1}


def test_program_finance_rejects_over_budget_payment_and_refund():
    now = datetime.now(timezone.utc)
    program = SimpleNamespace(
        id="p", project_id="project", code="P-1", name="整改", program_type="remediation",
        status="active", manager_name="负责人", budget_amount=100, target_area_m2=0,
        start_at=None, due_at=None, completed_at=None, objective=None, created_by_name="创建人",
        created_at=now, updated_at=now, milestones=[], case_links=[],
        finance_entries=[
            SimpleNamespace(entry_type="payment", amount=80, occurred_at=now, created_at=now),
        ],
    )
    assert "超过" in program_finance_violation(program, "payment", 30)
    assert "退款" in program_finance_violation(program, "refund", 90)
    assert program_finance_violation(program, "refund", 20) is None


def test_program_finance_summary_is_append_only_ledger_derived():
    now = datetime.now(timezone.utc)
    program = SimpleNamespace(
        id="p", project_id="project", code="P-1", name="整改", program_type="remediation",
        status="active", manager_name="负责人", budget_amount=100, target_area_m2=0,
        start_at=None, due_at=None, completed_at=None, objective=None, created_by_name="创建人",
        created_at=now, updated_at=now, milestones=[], case_links=[],
        finance_entries=[
            SimpleNamespace(entry_type="budget_adjustment", amount=50, occurred_at=now, created_at=now),
            SimpleNamespace(entry_type="commitment", amount=60, occurred_at=now, created_at=now),
            SimpleNamespace(entry_type="payment", amount=40, occurred_at=now, created_at=now),
            SimpleNamespace(entry_type="refund", amount=10, occurred_at=now, created_at=now),
        ],
    )
    summary = serialize_remediation_program(program)
    assert summary["available_budget"] == 150
    assert summary["committed_amount"] == 60
    assert summary["actual_spend"] == 30


def test_stakeholder_contact_requires_explicit_privacy_consent():
    assert "隐私" in stakeholder_privacy_violation("13800138000", False)
    assert stakeholder_privacy_violation("13800138000", True) is None
    assert stakeholder_privacy_violation("", False) is None


def test_stakeholder_duplicate_candidates_use_fingerprint_or_normalized_title():
    reports = [
        SimpleNamespace(contact_fingerprint="fingerprint-a", title="河道旁堆土！", category="environment"),
        SimpleNamespace(contact_fingerprint="fingerprint-b", title="其他问题", category="other"),
    ]
    by_contact = duplicate_stakeholder_reports(
        reports, contact_fingerprint="fingerprint-a", title="无关标题", category="other",
    )
    by_title = duplicate_stakeholder_reports(
        reports, contact_fingerprint=None, title="河道旁堆土", category="environment",
    )
    assert by_contact == [reports[0]]
    assert by_title == [reports[0]]
