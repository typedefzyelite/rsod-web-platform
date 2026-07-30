#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPOSITORY="typedefzyelite/rsod-web-platform"
BRANCH="main"

FILES=(
  ".dockerignore"
  ".gitattributes"
  ".env.example"
  "README.md"
  "backend/Dockerfile"
  "backend/requirements-docker.txt"
  "frontend/Dockerfile"
  "docker-compose.yml"
  "docs/GitHub发布说明.md"
  "deploy/model-release.env"
  ".github/workflows/docker-images.yml"
  "scripts/download-model.sh"
  "scripts/download-model.ps1"
  "scripts/docker-start.sh"
  "scripts/docker-start.ps1"
  "一键启动.command"
  "一键停止.command"
  "一键启动.bat"
  "一键停止.bat"
  "start-docker.bat"
  "stop-docker.bat"
)

for tool in gh git; do
  if ! command -v "${tool}" >/dev/null 2>&1; then
    echo "错误：缺少命令 ${tool}。"
    exit 1
  fi
done

if ! gh auth status -h github.com >/dev/null 2>&1; then
  echo "错误：GitHub CLI 尚未登录，请先运行 gh auth login -h github.com。"
  exit 1
fi

for relative_path in "${FILES[@]}"; do
  if [[ ! -f "${SOURCE_ROOT}/${relative_path}" ]]; then
    echo "错误：缺少待发布文件 ${relative_path}"
    exit 1
  fi
done

PUBLISH_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/landscope-publish.XXXXXX")"
CLONE_DIR="${PUBLISH_ROOT}/repository"
cleanup() {
  rm -rf "${PUBLISH_ROOT}"
}
trap cleanup EXIT

echo "正在克隆公开仓库的 ${BRANCH} 分支……"
gh repo clone "${REPOSITORY}" "${CLONE_DIR}" -- --branch "${BRANCH}" --single-branch

for relative_path in "${FILES[@]}"; do
  mkdir -p "$(dirname "${CLONE_DIR}/${relative_path}")"
  cp "${SOURCE_ROOT}/${relative_path}" "${CLONE_DIR}/${relative_path}"
done

cd "${CLONE_DIR}"
git add -- "${FILES[@]}"

if git diff --cached --quiet; then
  echo "远程仓库已经包含这些改动，无需再次发布。"
  exit 0
fi

echo ""
echo "即将提交的文件（仅限下列清单）："
git diff --cached --name-status
echo ""
echo "明确不会提交：.env、.venv、model.safetensors、*.pt、数据集、数据库。"
echo ""
read -r -p "确认提交并推送到 ${REPOSITORY}/${BRANCH}？输入 yes 继续：" ANSWER
if [[ "${ANSWER}" != "yes" ]]; then
  echo "已取消，远程仓库没有变化。"
  exit 1
fi

git commit -m "feat: add one-click Docker deployment"
git push origin "${BRANCH}"

echo ""
echo "推送成功。GitHub Actions 将开始构建 amd64/arm64 前后端镜像："
echo "https://github.com/${REPOSITORY}/actions"
echo ""
echo "构建完成后，请将仓库 Packages 中的两个容器包设置为 Public。"
