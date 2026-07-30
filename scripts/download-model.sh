#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
MODEL_MANIFEST="${REPO_ROOT}/deploy/model-release.env"

if [[ ! -f "${MODEL_MANIFEST}" ]]; then
  echo "错误：缺少模型发布清单：${MODEL_MANIFEST}"
  exit 1
fi

# 此文件由仓库维护者提交，只包含固定的 KEY=VALUE 发布信息。
source "${MODEL_MANIFEST}"

MODEL_DIR="${REPO_ROOT}/backend/models/segformer/finetuned/${MODEL_RUN_ID}"
MODEL_FILE="${MODEL_DIR}/best_model/model.safetensors"

if [[ -f "${MODEL_FILE}" ]]; then
  echo "模型权重已存在，跳过下载。"
  exit 0
fi

for tool in curl unzip; do
  if ! command -v "${tool}" >/dev/null 2>&1; then
    echo "错误：缺少命令 ${tool}，无法自动准备模型。"
    exit 1
  fi
done

TEMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TEMP_DIR}"' EXIT
ARCHIVE_PATH="${TEMP_DIR}/${MODEL_ARCHIVE_NAME}"
EXTRACT_DIR="${TEMP_DIR}/extracted"

echo "本地没有模型权重，正在从 GitHub Release 下载……"
echo "${MODEL_RELEASE_URL}"
if ! curl -fL --retry 3 --retry-delay 3 --connect-timeout 20 \
  -o "${ARCHIVE_PATH}" "${MODEL_RELEASE_URL}"; then
  echo ""
  echo "模型下载失败。请确认仓库的最新 Release 已公开上传："
  echo "  ${MODEL_ARCHIVE_NAME}"
  echo "也可以手动下载并解压到："
  echo "  ${MODEL_DIR}"
  exit 1
fi

if command -v sha256sum >/dev/null 2>&1; then
  ACTUAL_SHA256="$(sha256sum "${ARCHIVE_PATH}" | awk '{print $1}')"
else
  ACTUAL_SHA256="$(shasum -a 256 "${ARCHIVE_PATH}" | awk '{print $1}')"
fi

if [[ "${ACTUAL_SHA256}" != "${MODEL_RELEASE_SHA256}" ]]; then
  echo "错误：模型压缩包 SHA256 校验失败。"
  echo "期望：${MODEL_RELEASE_SHA256}"
  echo "实际：${ACTUAL_SHA256}"
  exit 1
fi

mkdir -p "${EXTRACT_DIR}"
unzip -q "${ARCHIVE_PATH}" -d "${EXTRACT_DIR}"
EXTRACTED_RUN="${EXTRACT_DIR}/${MODEL_RUN_ID}"
EXTRACTED_MODEL="${EXTRACTED_RUN}/best_model/model.safetensors"
if [[ ! -f "${EXTRACTED_MODEL}" ]]; then
  echo "错误：模型压缩包结构不正确，未找到 best_model/model.safetensors。"
  exit 1
fi

mkdir -p "${MODEL_DIR}"
cp -R "${EXTRACTED_RUN}/." "${MODEL_DIR}/"
echo "模型下载、校验和解压完成。"

