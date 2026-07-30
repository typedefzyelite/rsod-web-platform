"""LandScope 国土治理业务闭环冒烟测试。

不运行遥感模型，直接验证账户、项目、资产、规则、案件、协作权限、现场工单、
证据哈希链、周期监测、整改专项、资金流水、资源沙盘、备份与权限拒绝。测试项目最终自动删除。
"""

from __future__ import annotations

import io
import json
import os
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path


def configured_base_url() -> str:
    explicit = os.environ.get("LANDSCOPE_BACKEND_URL")
    if explicit:
        return explicit.rstrip("/")
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("BACKEND_PORT="):
                port = line.split("=", 1)[1].strip().strip('"\'')
                if port.isdigit():
                    return f"http://127.0.0.1:{port}"
    return "http://127.0.0.1:8000"


BASE_URL = configured_base_url()


def request_json(path: str, method: str = "GET", body=None, token: str | None = None):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} 返回 HTTP {exc.code}: {detail}") from exc


def multipart(path: str, fields: dict[str, str], files: dict[str, tuple[str, bytes, str]], token: str):
    boundary = "----landscope-governance-" + uuid.uuid4().hex
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.extend([
            f"--{boundary}\r\n".encode(), f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode("utf-8"), b"\r\n",
        ])
    for name, (filename, content, content_type) in files.items():
        parts.extend([
            f"--{boundary}\r\n".encode(), f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode(),
            f"Content-Type: {content_type}\r\n\r\n".encode(), content, b"\r\n",
        ])
    parts.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        BASE_URL + path, data=b"".join(parts), method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def download(path: str, token: str) -> bytes:
    request = urllib.request.Request(BASE_URL + path, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def main() -> None:
    print(f"[1/18] 检查后端与治理路由：{BASE_URL}")
    assert request_json("/health")["status"] == "healthy"
    paths = set(request_json("/openapi.json").get("paths", {}))
    required = {
        "/api/governance/dashboard", "/api/governance/projects", "/api/governance/projects/{project_id}/assets",
        "/api/governance/projects/{project_id}/rules/bootstrap", "/api/governance/projects/{project_id}/cases",
        "/api/governance/cases/{case_id}/work-orders", "/api/governance/cases/{case_id}/evidence",
        "/api/governance/cases/{case_id}/dossier.zip", "/api/governance/projects/{project_id}/members",
        "/api/governance/projects/{project_id}/remediation-programs",
        "/api/governance/projects/{project_id}/capacity-scenario",
        "/api/governance/projects/{project_id}/retention-policy",
        "/api/governance/projects/{project_id}/stakeholder-reports",
        "/api/governance/stakeholder-reports/{report_id}/convert-to-case",
        "/api/governance/projects/{project_id}/calendar",
        "/api/governance/projects/{project_id}/calendar.ics",
    }
    assert required <= paths, f"缺少治理路由：{sorted(required - paths)}"

    suffix = f"{int(time.time())}{uuid.uuid4().hex[:4]}"
    owner_name, member_name = f"govowner{suffix}", f"govreview{suffix}"
    password = "GovernanceTest123"
    print("[2/18] 注册所有者与复核员账户")
    for username in (owner_name, member_name):
        request_json("/api/auth/register", "POST", {"username": username, "email": f"{username}@landscope.cn", "password": password})
    owner_token = request_json("/api/auth/login", "POST", {"username": owner_name, "password": password})["token"]
    member_token = request_json("/api/auth/login", "POST", {"username": member_name, "password": password})["token"]

    project = None
    try:
        print("[3/18] 创建治理项目与空间资产")
        project = multipart("/api/change-audit/projects", {"name": "治理闭环自动验收", "location": "本地测试", "description": "自动清理", "boundary_geojson": ""}, {}, owner_token)["data"]
        asset = request_json(f"/api/governance/projects/{project['id']}/assets", "POST", {
            "code": "PARCEL-001", "name": "北区一号地块", "asset_type": "parcel", "current_use": "农业用地",
            "planned_use": "农业用地", "area_m2": 12500, "responsible_name": "张巡查", "status": "active",
        }, owner_token)["data"]
        assert asset["code"] == "PARCEL-001"

        print("[4/18] 初始化规则、监测、指标与证照")
        templates = request_json(f"/api/governance/projects/{project['id']}/rules/bootstrap", "POST", token=owner_token)
        assert len(templates["items"]) >= 4
        plan = request_json(f"/api/governance/projects/{project['id']}/monitoring-plans", "POST", {
            "name": "月度无人机巡航", "source_type": "drone", "cadence_days": 30,
            "enabled": True, "thresholds": {"changed_area_m2": 500}, "recipients": [owner_name],
        }, owner_token)["data"]
        request_json(f"/api/governance/monitoring-plans/{plan['id']}/complete-cycle", "POST", token=owner_token)
        indicator = request_json(f"/api/governance/projects/{project['id']}/indicators", "POST", {
            "code": "BUILD-SCALE", "name": "建设用地规模", "category": "land_control", "unit": "公顷",
            "direction": "max", "target_value": 10, "warning_value": 8, "period": "2026年度",
            "responsible_name": "规划组", "auto_create_case": True, "enabled": True,
        }, owner_token)["data"]
        observed = request_json(f"/api/governance/indicators/{indicator['id']}/observations", "POST", {
            "value": 12, "source": "statistics", "note": "自动验收越界值",
        }, owner_token)["data"]
        assert observed["indicator"]["status"] == "exceeded" and observed["created_case"] is not None
        document = multipart(f"/api/governance/assets/{asset['id']}/documents", {
            "document_type": "land_approval", "title": "测试用地批文", "document_no": "TEST-001",
            "issuer": "测试单位", "issued_date": "2019-01-01", "expires_date": "2020-01-01", "notes": "自动验收",
        }, {"file": ("approval.txt", b"test approval", "text/plain")}, owner_token)["data"]
        assert document["computed_status"] == "expired" and len(document["content_hash"]) == 64

        print("[5/18] 添加复核员并验证共享项目可见与越权拒绝")
        member = request_json(f"/api/governance/projects/{project['id']}/members", "POST", {"account": member_name, "role": "reviewer"}, owner_token)["data"]
        shared = request_json("/api/governance/projects", token=member_token)["items"]
        assert any(item["id"] == project["id"] and item["role"] == "reviewer" for item in shared)
        shared_audits = request_json("/api/change-audit/projects", token=member_token)["items"]
        assert any(item["id"] == project["id"] and item["collaboration_role"] == "reviewer" for item in shared_audits)
        try:
            request_json(f"/api/governance/projects/{project['id']}/assets", "POST", {
                "code": "FORBIDDEN", "name": "越权资产", "area_m2": 1,
            }, member_token)
            raise AssertionError("复核员不应有权创建资产")
        except RuntimeError as exc:
            assert "HTTP 403" in str(exc)

        print("[6/18] 登记社会线索，验证隐私同意与重复识别")
        report_body = {
            "channel": "hotline", "reporter_type": "citizen", "reporter_alias": "王先生",
            "contact": "13800138000", "privacy_consent": True, "title": "北区疑似新增违法堆土",
            "description": "热线反映北区一号地块出现大量堆土。", "category": "unauthorized_occupation",
            "priority": "high", "location_text": "北区一号地块",
        }
        report_response = request_json(f"/api/governance/projects/{project['id']}/stakeholder-reports", "POST", report_body, owner_token)
        report = report_response["data"]
        assert report["contact_masked"] == "***8000" and "contact" not in report
        duplicate_response = request_json(f"/api/governance/projects/{project['id']}/stakeholder-reports", "POST", {
            **report_body, "title": "再次反映北区违法堆土",
        }, owner_token)
        assert duplicate_response["possible_duplicates"]
        duplicate = duplicate_response["data"]
        request_json(f"/api/governance/stakeholder-reports/{duplicate['id']}/triage", "POST", {
            "status": "merged", "priority": "high", "triage_note": "同一联系人重复反映", "duplicate_of_id": report["id"],
        }, owner_token)
        try:
            request_json(f"/api/governance/projects/{project['id']}/stakeholder-reports", "POST", {
                **report_body, "contact": "13900139000", "privacy_consent": False,
            }, owner_token)
            raise AssertionError("未取得隐私同意时不应保存联系方式")
        except RuntimeError as exc:
            assert "HTTP 400" in str(exc)

        print("[7/18] 将社会线索转为正式案件并保留来源链")
        complaint_case = request_json(f"/api/governance/stakeholder-reports/{report['id']}/convert-to-case", "POST", token=owner_token)["data"]
        assert complaint_case["source"] == "complaint" and complaint_case["source_ref"].startswith("stakeholder_report:")

        print("[8/18] 登记人工线索案件并派发现场工单")
        case = request_json(f"/api/governance/projects/{project['id']}/cases", "POST", {
            "title": "疑似违规堆土现场核查", "description": "巡查上报北区地块存在新增堆土。", "asset_id": asset["id"],
            "source": "field_inspection", "category": "unauthorized_occupation", "priority": "high",
            "risk_score": 84, "risk_explanation": ["现场巡查发现", "涉及农业用地"], "assignee_name": "张巡查",
        }, owner_token)["data"]
        assert case["ledger_valid"] is True and case["status"] == "assigned"
        order = request_json(f"/api/governance/cases/{case['id']}/work-orders", "POST", {
            "title": "核实堆土范围及责任主体", "order_type": "inspection", "assignee_name": "张巡查", "checklist": [],
        }, owner_token)["data"]
        assert order["status"] == "pending"

        print("[9/18] 执行工单状态机并完成全部现场检查项")
        checklist = [{**item, "checked": True, "note": "自动验收完成"} for item in order["checklist"]]
        in_progress = request_json(f"/api/governance/work-orders/{order['id']}", "PUT", {
            "status": "in_progress", "findings": "现场核查中", "checklist": checklist,
            "longitude": 116.4, "latitude": 39.9, "accuracy_m": 3.5,
        }, owner_token)["data"]
        assert in_progress["status"] == "in_progress"
        completed_order = request_json(f"/api/governance/work-orders/{order['id']}", "PUT", {
            "status": "completed", "findings": "已核实堆土范围和责任主体。", "checklist": checklist,
            "longitude": 116.4, "latitude": 39.9, "accuracy_m": 3.5,
        }, owner_token)["data"]
        assert completed_order["status"] == "completed" and completed_order["checklist_progress"] == 1

        print("[10/18] 上传证据并校验哈希链")
        evidence_bytes = b"LandScope governance evidence test\n"
        evidence = multipart(f"/api/governance/cases/{case['id']}/evidence", {
            "evidence_type": "document", "title": "现场情况说明", "description": "自动测试证据", "metadata_json": "{}",
        }, {"file": ("evidence.txt", evidence_bytes, "text/plain")}, owner_token)["data"]
        assert len(evidence["content_hash"]) == 64
        ledger = request_json(f"/api/governance/cases/{case['id']}/ledger/verify", token=owner_token)["data"]
        assert ledger["valid"] is True and ledger["event_count"] >= 3

        print("[11/18] 由复核员完成案件多阶段闭环")
        for status, resolution in [("on_site", None), ("rectifying", None), ("review", None), ("closed", "责任主体已清运堆土并恢复农业用途。")]:
            result = request_json(f"/api/governance/cases/{case['id']}/transition", "POST", {
                "status": status, "comment": f"自动验收流转至 {status}", "assignee_name": "张巡查", "resolution": resolution,
            }, member_token)["data"]
        assert result["status"] == "closed" and result["ledger_valid"] is True

        print("[12/18] 创建整改专项、关联案件、里程碑和不可覆盖资金流水")
        program_body = {
            "code": "ZX-001", "name": "北区农业用地恢复专项", "program_type": "farmland_restoration",
            "status": "active", "manager_name": "张经理", "budget_amount": 100000,
            "target_area_m2": 12500, "objective": "完成堆土清运、地表整理与农业用途恢复。",
        }
        program = request_json(f"/api/governance/projects/{project['id']}/remediation-programs", "POST", program_body, owner_token)["data"]
        linked = request_json(f"/api/governance/remediation-programs/{program['id']}/cases", "POST", {"case_ids": [case["id"]]}, owner_token)["data"]
        assert linked["case_count"] == 1
        milestone = request_json(f"/api/governance/remediation-programs/{program['id']}/milestones", "POST", {
            "name": "现场恢复验收", "status": "completed", "weight": 100, "note": "自动验收节点", "sort_order": 1,
        }, owner_token)["data"]
        assert milestone["progress_ratio"] == 1
        request_json(f"/api/governance/remediation-programs/{program['id']}/finance-entries", "POST", {
            "entry_type": "commitment", "amount": 60000, "vendor_name": "测试施工单位", "description": "恢复工程合同",
        }, owner_token)
        financed = request_json(f"/api/governance/remediation-programs/{program['id']}/finance-entries", "POST", {
            "entry_type": "payment", "amount": 20000, "vendor_name": "测试施工单位", "description": "首期工程款",
        }, owner_token)["data"]
        assert financed["actual_spend"] == 20000
        program_body["status"] = "completed"
        finished_program = request_json(f"/api/governance/remediation-programs/{program['id']}", "PUT", program_body, owner_token)["data"]
        assert finished_program["status"] == "completed"

        print("[13/18] 运行治理资源调度沙盘并核对透明假设")
        scenario = request_json(f"/api/governance/projects/{project['id']}/capacity-scenario", "POST", {
            "horizon_weeks": 12, "available_staff": 2, "productive_hours_per_staff_week": 24,
            "average_effort_hours_per_case": 12, "incoming_cases_per_week": 3, "target_backlog": 0,
        }, owner_token)["data"]
        assert len(scenario["forecast"]) == 12 and scenario["assumptions"]["arrival_rate_source"] == "user_input"

        print("[14/18] 下载案件卷宗并校验证据文件")
        dossier = download(f"/api/governance/cases/{case['id']}/dossier.zip", owner_token)
        with zipfile.ZipFile(io.BytesIO(dossier)) as archive:
            names = set(archive.namelist())
            assert {"case.json", "ledger.json", "manifest.json", "work_orders.json", "README.txt"} <= names
            manifest = json.loads(archive.read("manifest.json"))
            assert manifest["ledger_valid"] is True
            assert manifest["files"][0]["valid"] is True

        print("[15/18] 验证驾驶舱、统一日历、洞察、保留策略与通知")
        dash = request_json(f"/api/governance/dashboard?project_id={project['id']}", token=owner_token)["data"]
        assert dash["kpis"]["asset_count"] == 1 and dash["kpis"]["case_count"] >= 2
        compliance = request_json(f"/api/governance/projects/{project['id']}/compliance", token=owner_token)["data"]
        assert compliance["summary"]["exceeded_indicator_count"] == 1 and compliance["summary"]["expired_document_count"] == 1
        audit = request_json(f"/api/governance/projects/{project['id']}/audit-log", token=owner_token)["items"]
        assert any(event["action"] == "member.added" for event in audit)
        notifications = request_json("/api/governance/notifications", token=member_token)
        assert notifications["unread_count"] >= 1
        insights = request_json(f"/api/governance/projects/{project['id']}/insights", token=owner_token)["data"]
        assert insights["project_id"] == project["id"] and "data_quality" in insights
        retention = request_json(f"/api/governance/projects/{project['id']}/retention-policy", token=owner_token)["data"]
        assert retention["policy"]["evidence_retention_days"] >= 30
        calendar = request_json(f"/api/governance/projects/{project['id']}/calendar", token=owner_token)["data"]
        assert "summary" in calendar and any(item["event_type"] == "document_expiry" for item in calendar["events"])
        calendar_ics = download(f"/api/governance/projects/{project['id']}/calendar.ics", owner_token)
        assert calendar_ics.startswith(b"BEGIN:VCALENDAR") and b"BEGIN:VEVENT" in calendar_ics

        print("[16/18] 验证清册、空间资产导出与项目业务归档")
        assert download(f"/api/governance/cases-export.csv?project_id={project['id']}", owner_token).startswith(b"\xef\xbb\xbf")
        exported = json.loads(download(f"/api/governance/projects/{project['id']}/assets/export.geojson", owner_token))
        assert exported["type"] == "FeatureCollection" and len(exported["features"]) == 1
        assert member["role"] == "reviewer"
        backup = download(f"/api/governance/projects/{project['id']}/backup.zip", owner_token)
        with zipfile.ZipFile(io.BytesIO(backup)) as archive:
            assert {"remediation_programs.json", "retention_policy.json", "analyses.json"} <= set(archive.namelist())
            assert json.loads(archive.read("manifest.json"))["scope"] == "business_records_and_evidence"
        validation = multipart("/api/governance/backups/validate", {}, {
            "file": ("project-backup.zip", backup, "application/zip"),
        }, owner_token)["data"]
        assert validation["valid"] is True
        print("[17/18] 所有治理域真实 API 场景通过")
    finally:
        if project is not None:
            print("[18/18] 删除自动测试项目")
            request_json(f"/api/change-audit/projects/{project['id']}", "DELETE", token=owner_token)
    print("国土治理业务闭环验收通过，测试项目已自动清理")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, AssertionError, urllib.error.URLError) as exc:
        print(f"验收失败：{exc}")
        raise SystemExit(1)
