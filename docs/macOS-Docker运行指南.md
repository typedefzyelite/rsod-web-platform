# macOS Docker 运行指南

## 适用范围

该配置用于在 Intel Mac 或 Apple Silicon Mac 上运行已经训练好的
OpenEarthMap SegFormer-B1 模型，包括前端、后端 API、SQLite、本地文件存储和历史记录。

Docker Desktop 的 Linux 容器无法使用 Apple MPS，也不能使用 NVIDIA CUDA。因此：

- 模型推理使用 CPU；
- 已关闭 TTA，避免推理时间翻倍；
- 不建议在 Mac Docker 中重新训练模型；
- 正式训练继续使用 Windows RTX 3060 CUDA 环境。

## 准备文件

确认项目中存在：

```text
backend/models/segformer/finetuned/segformer-b1_openearthmap_20260729_095812/best_model/model.safetensors
backend/models/segformer/finetuned/segformer-b1_openearthmap_20260729_095812/experiment_record.json
backend/models/segformer/finetuned/segformer-b1_openearthmap_20260729_095812/metadata
```

不需要复制 OpenEarthMap 数据集。推理只需要模型目录。

## 安装和启动

1. 安装并启动 Docker Desktop。
2. 在终端进入项目根目录。
3. 首次构建并启动：

```bash
docker compose up -d --build backend frontend
```

第一次构建需要下载 Python、Node、PyTorch 等依赖，耗时和镜像体积都比较大。

启动后访问：

- 前端：http://localhost:5173
- 后端健康检查：http://localhost:8000/health
- API 文档：http://localhost:8000/docs

查看日志：

```bash
docker compose logs -f backend frontend
```

停止服务：

```bash
docker compose down
```

停止并删除 SQLite、上传图片和历史记录卷：

```bash
docker compose down -v
```

`-v` 会删除运行数据，普通停止时不要使用。

## 可选平台服务

如果还需要 PostgreSQL、Redis 和 MinIO：

```bash
docker compose --profile platform up -d postgres redis minio
```

默认的前后端验收仍使用 SQLite 和本地文件存储，不依赖这些服务。

## Apple Silicon 说明

Compose 没有强制 `linux/amd64`，Docker 会优先使用 arm64 镜像。PostgreSQL、Redis、
MinIO、Python、Node 和 Nginx 均选择了多架构镜像。

如果某个 Python 依赖在旧版 Docker Desktop 上没有 arm64 wheel，请先升级 Docker
Desktop，再重新执行：

```bash
docker compose build --no-cache backend
```

不要为了绕过依赖问题长期强制 `platform: linux/amd64`，该模式需要模拟运行，推理会明显更慢。

## 性能预期

Mac Docker 内是 CPU 推理，首次请求需要加载模型，可能需要几十秒甚至数分钟。前端单图
接口超时已放宽到 10 分钟，Nginx 代理超时也已放宽到 10 分钟。
