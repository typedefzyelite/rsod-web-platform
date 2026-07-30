"""从宿主机对 Docker 中的 LandScope 执行端到端冒烟测试。

只使用 Python 标准库：生成两张临时 PNG、注册临时账号、创建项目、执行
双时相推理、读取持久化结果并下载证据包。不会访问外网。
"""

from __future__ import annotations

import json
import io
import os
import struct
import time
import urllib.error
import urllib.request
import uuid
import zipfile
import zlib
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


def png_bytes(width: int, height: int, changed: bool) -> bytes:
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            if changed and width // 3 < x < width * 2 // 3 and height // 3 < y < height * 2 // 3:
                rgb = (180, 175, 165)
            elif y < height // 2:
                rgb = (45 + x % 25, 105 + y % 35, 55)
            else:
                rgb = (75, 120, 150 + x % 30)
            row.extend(rgb)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        payload = kind + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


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


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes]], token: str, timeout: int = 1800):
    boundary = "----landscope-" + uuid.uuid4().hex
    path = fields.pop("_path")
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode("utf-8"), b"\r\n",
        ])
    for name, (filename, content) in files.items():
        parts.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode(),
            b"Content-Type: image/png\r\n\r\n", content, b"\r\n",
        ])
    parts.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        BASE_URL + path,
        data=b"".join(parts),
        headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> None:
    print(f"[1/10] 后端健康检查：{BASE_URL}")
    health = request_json("/health")
    assert health.get("status") == "healthy", health
    if health.get("edition") != "change-audit":
        print("当前运行的后端不包含变化审计功能，请先重新构建并替换容器。")
        print("  docker compose up -d --build --force-recreate backend frontend")
        raise SystemExit(2)

    openapi = request_json("/openapi.json")
    paths = set(openapi.get("paths", {}))
    required_paths = {
        "/api/auth/register",
        "/api/auth/login",
        "/api/change-audit/projects",
        "/api/change-audit/projects/{project_id}/analysis-jobs",
        "/api/change-audit/analysis-jobs/{job_id}",
        "/api/change-audit/analysis-jobs/{job_id}/retry",
        "/api/change-audit/analysis-jobs/{job_id}/cancel",
        "/api/change-audit/analyses/{analysis_id}/patches/{patch_id}/corrections",
        "/api/change-audit/analyses/{analysis_id}/review",
        "/api/change-audit/analyses/{analysis_id}/report.pdf",
    }
    missing_paths = sorted(required_paths - paths)
    if missing_paths:
        print("当前运行中的后端不是本地源码对应的镜像。")
        print("缺少路由：" + "、".join(missing_paths))
        print("当前后端标题/版本：", openapi.get("info", {}))
        print("请执行下面两条命令后重新运行本脚本：")
        print("  docker compose up -d --build --force-recreate backend frontend")
        print("  python3 backend/scripts/run_v3_smoke_test.py")
        raise SystemExit(2)

    suffix = str(int(time.time()))
    username = f"audittest{suffix}"
    password = "AuditTest123456"
    print("[2/10] 注册并登录临时测试账号")
    request_json("/api/auth/register", "POST", {"username": username, "email": f"{username}@landscope.cn", "password": password})
    login = request_json("/api/auth/login", "POST", {"username": username, "password": password})
    token = login["token"]

    project = None
    result_summary = None
    try:
        print("[3/10] 创建审计项目")
        project = multipart(
            {"_path": "/api/change-audit/projects", "name": "变化审计自动验收项目", "location": "本地测试", "description": "自动冒烟测试", "boundary_geojson": ""},
            {}, token,
        )["data"]

        print("[4/10] 提交后台分析任务，并验证进度查询和健康接口")
        submitted = multipart(
            {
                "_path": f"/api/change-audit/projects/{project['id']}/analysis-jobs",
                "before_date": "2025-01-01", "after_date": "2026-01-01",
                "pixel_size_m": "0.5", "min_patch_area_m2": "5",
            },
            {"before_file": ("before.png", png_bytes(128, 128, False)), "after_file": ("after.png", png_bytes(128, 128, True))},
            token,
        )["data"]
        assert submitted["status"] in {"queued", "running"}, submitted
        deadline = time.time() + 1800
        observed_progress = [submitted.get("progress", 0)]
        while True:
            health_during_inference = request_json("/health")
            assert health_during_inference.get("status") == "healthy", health_during_inference
            job = request_json(f"/api/change-audit/analysis-jobs/{submitted['id']}", token=token)["data"]
            observed_progress.append(job.get("progress", 0))
            if job["status"] == "completed":
                analysis = job["result"]
                break
            if job["status"] == "failed":
                raise RuntimeError(f"后台分析失败：{job.get('error_message')}")
            if time.time() >= deadline:
                raise RuntimeError("后台分析超过 30 分钟仍未完成")
            time.sleep(1)
        assert max(observed_progress) == 100 and len(set(observed_progress)) >= 2, observed_progress
        assert "change_matrix" in analysis and "patches" in analysis, analysis
        assert "detailed_change_matrix" in analysis and analysis.get("visual_change_url"), analysis
        assert analysis["summary"].get("visual_change_ratio", 0) > 0.01, analysis["summary"]

        print("[5/10] 验证数据库持久化回读")
        detail = request_json(f"/api/change-audit/projects/{project['id']}", token=token)["data"]
        assert any(item["id"] == analysis["id"] for item in detail.get("analyses", [])), detail

        print("[6/10] 提交人工复核意见")
        reviewed = request_json(
            f"/api/change-audit/analyses/{analysis['id']}/review",
            "PUT",
            {"status": "approved", "comment": "变化审计自动验收通过"},
            token,
        )["data"]
        assert reviewed["review_status"] == "approved", reviewed
        assert len(reviewed.get("review_history", [])) == 1, reviewed

        if reviewed.get("patches"):
            first_patch = reviewed["patches"][0]
            corrected = request_json(
                f"/api/change-audit/analyses/{analysis['id']}/patches/{first_patch['id']}/corrections",
                "POST",
                {
                    "from_id": first_patch["from_id"], "to_id": first_patch["to_id"],
                    "risk_level": "low", "note": "自动验收：记录一条可追溯斑块纠错",
                },
                token,
            )["data"]
            assert corrected["review_status"] == "pending", corrected
            assert corrected["summary"]["corrected_patch_count"] == 1, corrected
            reviewed = request_json(
                f"/api/change-audit/analyses/{analysis['id']}/review", "PUT",
                {"status": "approved", "comment": "纠错后重新确认"}, token,
            )["data"]

        print("[7/10] 下载并验证正式 PDF 报告")
        pdf_req = urllib.request.Request(BASE_URL + f"/api/change-audit/analyses/{analysis['id']}/report.pdf", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(pdf_req, timeout=120) as response:
            pdf = response.read()
        assert pdf.startswith(b"%PDF") and len(pdf) > 1000, "PDF 报告无效"

        print("[8/10] 下载并验证证据 ZIP")
        req = urllib.request.Request(BASE_URL + f"/api/change-audit/analyses/{analysis['id']}/evidence.zip", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=120) as response:
            evidence = response.read()
        assert evidence.startswith(b"PK") and len(evidence) > 100, "证据包无效"
        with zipfile.ZipFile(io.BytesIO(evidence)) as archive:
            assert "audit_report.pdf" in archive.namelist(), "证据包缺少 PDF 报告"
            assert "quality_metrics.json" in archive.namelist(), "证据包缺少双证据质量指标"
            assert "detailed_9class_change_matrix.csv" in archive.namelist(), "证据包缺少9类细分矩阵"
            assert "review_history.json" in archive.namelist(), "证据包缺少复核流水"
            assert "patch_correction_history.json" in archive.namelist(), "证据包缺少斑块纠错流水"

        print("[9/10] 验证项目级统计看板")
        overview = request_json("/api/change-audit/projects", token=token)["overview"]
        assert overview["analysis_count"] >= 1 and overview["pending_review_count"] == 0, overview
        summary = analysis["summary"]
        result_summary = {"analysis_id": analysis["id"], "semantic_change_ratio": summary.get("change_ratio"), "detailed_change_ratio": summary.get("detailed_change_ratio"), "visual_change_ratio": summary.get("visual_change_ratio"), "patch_count": summary.get("patch_count"), "review_status": reviewed["review_status"], "pdf_bytes": len(pdf), "evidence_bytes": len(evidence), "health_during_inference": "healthy"}
    finally:
        if project is not None:
            print("[10/10] 清理本次自动测试项目")
            request_json(f"/api/change-audit/projects/{project['id']}", "DELETE", token=token)

    print("变化审计验收通过，测试项目已自动清理")
    print(json.dumps(result_summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print(f"验收失败：{exc}")
        raise SystemExit(1)
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}")
        raise
