#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

HOST_BACKEND_PORT="${BACKEND_PORT:-}"
if [[ -z "${HOST_BACKEND_PORT}" && -f "${REPO_ROOT}/.env" ]]; then
  HOST_BACKEND_PORT="$(sed -n 's/^[[:space:]]*BACKEND_PORT[[:space:]]*=[[:space:]]*//p' "${REPO_ROOT}/.env" | tail -n 1 | tr -d '\r\"')"
fi
HOST_BACKEND_PORT="${HOST_BACKEND_PORT:-8000}"

if ! command -v docker >/dev/null 2>&1; then
  echo "错误：没有找到 Docker。请先安装并启动 Docker Desktop。"
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "错误：Docker Desktop 尚未启动，或当前用户无法访问 Docker。"
  echo "请启动 Docker Desktop，等待状态显示 Running 后再试。"
  exit 1
fi

bash "${SCRIPT_DIR}/download-model.sh"

DEPLOY_MODE="${LANDSCOPE_DEPLOY_MODE:-auto}"
if [[ "${DEPLOY_MODE}" == "auto" ]]; then
  if ! command -v git >/dev/null 2>&1 || ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    DEPLOY_MODE="local"
  elif [[ -n "$(git status --porcelain -- backend frontend docker-compose.yml 2>/dev/null)" ]]; then
    DEPLOY_MODE="local"
  else
    DEPLOY_MODE="prebuilt"
  fi
fi

echo "准备启动前后端……"
if [[ "${DEPLOY_MODE}" == "local" ]]; then
  echo "检测到本地源码版本，构建并启动当前代码（已有缓存时会明显加快）。"
  docker compose up -d --build backend frontend
elif [[ "${DEPLOY_MODE}" == "prebuilt" ]]; then
  echo "使用 GitHub 预构建镜像；拉取失败时自动回退到本地构建。"
  if docker compose pull backend frontend; then
    docker compose up -d --no-build backend frontend
  else
    echo "预构建镜像暂不可用，开始在本机构建……"
    docker compose up -d --build backend frontend
  fi
else
  echo "错误：LANDSCOPE_DEPLOY_MODE 只能是 auto、local 或 prebuilt。"
  exit 1
fi

echo "等待后端健康检查……"
for attempt in $(seq 1 60); do
  if curl -fsS --max-time 5 "http://127.0.0.1:${HOST_BACKEND_PORT}/health" >/dev/null 2>&1; then
    echo ""
    echo "部署成功。"
    echo "前端：     http://127.0.0.1:5173"
    echo "后端健康： http://127.0.0.1:${HOST_BACKEND_PORT}/health"
    echo "API 文档： http://127.0.0.1:${HOST_BACKEND_PORT}/docs"
    exit 0
  fi
  sleep 5
done

echo "后端未在预期时间内通过健康检查，下面是容器状态和最近日志："
docker compose ps
docker compose logs --tail=120 backend frontend
exit 1
