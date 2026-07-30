# GitHub 发布说明

## 普通 Git 仓库内容

适合提交：

- 前后端源代码
- Dockerfile、Compose、Nginx 配置
- 数据准备、训练、评估和打包脚本
- Markdown 文档
- 小型 metadata 和实验指标 JSON
- 必要的数据库初始化 SQL

禁止提交：

- `backend/data/raw/`
- OpenEarthMap ZIP 和解压目录
- `.venv/`、`node_modules/`
- `.env`
- SQLite 运行数据库
- `last_checkpoint.pt`
- `model.safetensors`、`.pth`、`.onnx` 等权重
- Hugging Face、PyTorch、npm 和 Python 缓存
- 上传文件、推理结果和本地日志
- 完整项目备份 ZIP

## 发布前检查

```bash
git status --short
git ls-files | grep -E 'model\.safetensors|last_checkpoint\.pt|OpenEarthMap_wo_xBD|OpenEarthMap\.zip'
```

第二条命令正常情况下不应输出任何内容。

检查 Git 中的大文件：

```bash
git ls-files -z | xargs -0 du -h | sort -h | tail -30
```

## 模型 Release

模型 ZIP 不进入普通 Git 历史。先生成发布包：

```bash
python backend/scripts/package_model_release.py \
  --run-dir backend/models/segformer/finetuned/segformer-b1_openearthmap_20260729_095812
```

应得到：

```text
dist/model_releases/segformer-b1_openearthmap_20260729_095812.zip
dist/model_releases/SHA256SUMS.txt
```

当前模型 SHA256：

```text
67e994a605a61b31ea18f55d13c49bc7f6ee705958255e7313884e461bf4355d
```

GitHub Release 应上传：

- 模型 ZIP
- `SHA256SUMS.txt`
- 版本说明

一键部署脚本固定通过以下地址获取最新模型：

```text
https://github.com/typedefzyelite/rsod-web-platform/releases/latest/download/segformer-b1_openearthmap_20260729_095812.zip
```

因此 Release 必须满足：

- 不是草稿；
- 不是仅供内部访问的私有资产；
- 附件名必须保持为 `segformer-b1_openearthmap_20260729_095812.zip`；
- 附件 SHA256 必须与 `deploy/model-release.env` 一致。

`.github/workflows/docker-images.yml` 会在 `main` 分支更新时构建 amd64/arm64
前后端镜像并发布到 GHCR。首次发布后，请在仓库 Packages 页面把两个容器包的
可见性设置为 Public，否则未登录 GitHub 的用户无法一键拉取；脚本仍会回退到本地构建。

## 使用 GitHub CLI

安装并登录：

```bash
gh auth login
```

确认仓库和版本号后可执行：

```bash
gh release create <版本号> \
  dist/model_releases/segformer-b1_openearthmap_20260729_095812.zip \
  dist/model_releases/SHA256SUMS.txt \
  --title "LandScope OpenEarthMap SegFormer-B1" \
  --notes-file RELEASE_NOTES.md
```

不要在未确认仓库地址、分支和版本号前创建 Release。

## 数据许可

OpenEarthMap 原始影像和标签不随仓库发布。各区域数据可能有不同许可，使用者应阅读
OpenEarthMap 官方数据说明并遵守对应许可。效果图如包含原始影像，也应在发布前确认
相应区域是否允许公开展示。
