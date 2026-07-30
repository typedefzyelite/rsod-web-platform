#!/usr/bin/env bash
REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
set +e
bash "${REPO_ROOT}/scripts/docker-start.sh"
STATUS=$?
echo ""
if [[ ${STATUS} -ne 0 ]]; then
  echo "启动失败。请保留上面的完整错误信息。"
fi
read -r -p "按回车键关闭窗口……" _
exit ${STATUS}
