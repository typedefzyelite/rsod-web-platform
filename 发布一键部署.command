#!/usr/bin/env bash
REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
set +e
bash "${REPO_ROOT}/scripts/publish-one-click-deployment.sh"
STATUS=$?
echo ""
read -r -p "按回车键关闭窗口……" _
exit ${STATUS}
