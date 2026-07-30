"""后端冒烟测试（阶段 0–5）。"""
import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
results: list[tuple[str, bool, str]] = []


def req(method: str, path: str, body=None, token=None):
    url = f"{BASE}{path}"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"message": raw}
        return e.code, payload


def check(name: str, ok: bool, detail: str = ""):
    results.append((name, ok, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))


def main():
    code, data = req("GET", "/health")
    check("健康检查", code == 200 and data.get("database") == "connected", str(data))

    code, data = req("GET", "/api/detection/targets/list")
    check("类别列表", code == 200 and data.get("success"), f"{len(data.get('data', []))} 类")

    user = f"autotest_{__import__('time').time_ns() % 100000}"
    code, data = req(
        "POST",
        "/api/auth/register",
        {"username": user, "email": f"{user}@test.com", "password": "abc12345"},
    )
    check("注册", code == 200 and data.get("success"), data.get("message", ""))

    code, data = req(
        "POST",
        "/api/auth/login",
        {"username": user, "password": "abc12345"},
    )
    token = data.get("token")
    check("登录", code == 200 and bool(token), "")

    code, data = req("GET", "/api/auth/me", token=token)
    check("当前用户 /me", code == 200 and data.get("user", {}).get("username") == user, "")

    code, data = req("GET", "/api/history?page=1&page_size=10", token=token)
    check("历史列表(空)", code == 200 and "items" in data, f"total={data.get('total')}")

    code, _ = req("GET", "/api/history?page=1&page_size=10")
    check("历史未登录 401", code == 401, "")

    code, prof = req("GET", "/api/profile", token=token)
    check("个人资料", code == 200 and prof.get("username") == user, "")

    code, data = req(
        "PUT",
        "/api/profile",
        {"username": user, "bio": "auto test bio"},
        token=token,
    )
    check("更新资料", code == 200 and data.get("success"), "")

    code, data = req("GET", "/api/profile/api-keys", token=token)
    check("API密钥列表", code == 200 and "keys" in data, "")

    code, data = req(
        "POST", "/api/profile/api-keys", {"name": "test-key"}, token=token
    )
    check("创建API密钥", code == 200 and data.get("success"), "")

    code, data = req("POST", "/api/profile/export", token=token)
    check(
        "导出数据",
        code == 200 and str(data.get("download_url", "")).startswith("/static/"),
        "",
    )

    code, models = req("GET", "/api/detection/models/list")
    check("模型列表", code == 200 and len(models.get("data", [])) >= 1, "")

    code, targets = req("GET", "/api/detection/targets/list")
    check("类别列表(复测)", code == 200 and len(targets.get("data", [])) == 21, "")

    code, plat = req("GET", "/api/platform/health")
    check(
        "平台健康",
        code == 200 and plat.get("database") == "connected",
        f"dataset_ready={plat.get('dataset_ready')}",
    )

    code, ds = req("GET", "/api/platform/datasets")
    check("平台数据集", code == 200 and len(ds.get("items", [])) >= 1, "")

    code, tasks = req("GET", "/api/platform/training-tasks")
    check("训练任务列表", code == 200 and "items" in tasks, "")

    code, models = req("GET", "/api/platform/models")
    check("模型仓库列表", code == 200 and "items" in models, "")

    code, active = req("GET", "/api/platform/models/active")
    check("当前激活模型", code == 200 and active.get("success"), "")

    code, inf = req("GET", "/api/platform/inference-history?page=1&page_size=5")
    check("平台推理历史", code == 200 and "items" in inf, "")

    code, det_hist = req(
        "GET", "/api/detection/history?page=1&page_size=5", token=token
    )
    check("检测历史兼容", code == 200 and det_hist.get("success"), "")

    failed = [r for r in results if not r[1]]
    print("\n---")
    print(f"合计 {len(results)} 项，通过 {len(results) - len(failed)}，失败 {len(failed)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
