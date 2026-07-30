# LandScope：土地变化审计与国土治理平台

[![Repository](https://img.shields.io/badge/GitHub-rsod--web--platform-181717?logo=github)](https://github.com/typedefzyelite/rsod-web-platform)

当前维护仓库：[`typedefzyelite/rsod-web-platform`](https://github.com/typedefzyelite/rsod-web-platform)。
源码、部署配置和后续 Release 均以该仓库为准；模型权重和训练数据不会写入普通 Git 历史。

LandScope 是一个面向工程项目、工业园区、矿区和基层治理部门的土地变化审计与闭环治理平台。
遥感变化只是信号来源之一；平台还覆盖空间资产、社会线索、可解释政策规则、治理案件、现场工单、
整改专项、资金流水、合规指标、证照、协同权限、证据固化、数据保留和运行健康。项目使用
**SegFormer-B1 + OpenEarthMap** 完成 9 类像素级分割，并将单图分析扩展为带确定性质量门禁和
景观空间结构指标的“单期影像体检”。

当前正式模型已经在 NVIDIA RTX 3060 Laptop GPU 6GB 上完成重新训练、测试集评估
和前后端端到端验证。

## 当前状态

- 正式模型：`nvidia/segformer-b1-finetuned-ade-512-512`
- 数据集：OpenEarthMap（区域互斥划分）
- 类别数量：9
- 输入尺寸：512×512
- 最佳验证 mIoU：**0.4962**
- 测试集 mIoU：**0.5028**
- 测试集 mean Dice：**0.6546**
- 测试集像素准确率：**0.6653**
- Windows CUDA 推理、Docker CPU 推理配置、TIFF 浏览器预览链路均已接入

### 测试集每类 IoU

| 类别 | IoU |
|---|---:|
| background | 0.8152 |
| bareland | 0.2696 |
| rangeland | 0.4508 |
| developed_space | 0.3181 |
| road | 0.4551 |
| tree | 0.5861 |
| water | 0.5484 |
| agriculture | 0.4339 |
| building | 0.6481 |

## 主要功能

### 治理闭环

- 空间资产台账与 GeoJSON 批量导入导出，关联责任人、合同、证照和历史案件
- 受限 DSL 可解释政策规则，规则版本、命中条件、风险分值和 SLA 全部可追溯
- 多来源案件：遥感斑块、人工巡查、社会投诉、指标越界和部门转办统一进入状态机
- 现场工单、检查清单、经纬度与定位精度、整改结论、证据文件和 SHA-256 哈希链
- 原子批量分派、风险调整、时限调整和状态流转，支持只预检不修改
- 周期监测、证照到期、案件超期、整改节点超期和社会线索响应超期提醒
- 统一治理日历汇总五类期限，并可导出标准 iCalendar 到常用日历工具
- 整改专项将多个案件组织为经理、期限、治理面积、加权里程碑和结项门槛
- 专项资金采用不可覆盖流水，支持预算调整、承诺、支付和退款并阻止超预算事务
- 合规指标历史观测、自动判定、越界自动立案及完整观测来源
- 社会线索多渠道受理；联系方式只保存脱敏值和 HMAC 指纹，重复候选由人工确认
- 项目角色权限、参与者通知、项目级追加审计、数据保留策略和法律保全
- 透明的人员产能沙盘、资产风险画像、规则效能、长期变化和治理建议
- 项目业务归档、逐文件哈希校验、案件卷宗及对象存储一致性健康检查

### 遥感变化审计

- 审计项目管理：名称、地点、说明和 GeoJSON 项目红线
- 同一区域前后两期影像语义分割与变化矩阵
- GeoTIFF 自动读取 CRS、仿射变换、边界和像元面积，并自动对齐后期影像网格
- PNG/JPG 手动填写空间分辨率后计算平方米、亩和公顷
- 连通变化斑块提取、最小面积过滤和风险分级
- 生态/农业用地转为裸地、建设或交通用地的扰动预警
- 项目红线外变化面积核验
- 人工复核通过/退回、复核人和复核意见留痕
- 中文 PDF 审计报告
- JSON 汇总、CSV 变化矩阵、GeoJSON 斑块和 PDF 证据 ZIP
- 推理任务在线程池执行，分析期间健康检查和其他轻量 API 仍可响应
- 单模型并发保护和同项目重复提交拦截，降低 Mac 内存峰值
- 200MB 单文件限制、扩展名与超大像素校验
- 项目级项目数、分析数、待复核、高风险和累计变化统计看板
- 分析失败自动清理上传文件；删除项目同步清理原图和结果文件
- 双证据变化判断：6类工程审计矩阵 + 原始9类细分矩阵
- 对全局亮度偏移进行校正后生成局部视觉差异热力图
- 每个语义变化斑块附带视觉证据支持率，辅助人工排查伪变化
- 证据包包含前后期分割图、语义变化斑块图和视觉差异热力图
- 单期影像体检：语义分割、完整影像对照、透明叠加与纯掩膜视图
- 确定性影像质量门禁：亮度、暗部/过曝、动态范围和边缘能量
- 景观空间结构诊断：地类多样性、连通斑块、最大斑块占比、边界密度和破碎度
- TIFF/TIF 上传、推理和 PNG 浏览器预览
- 原图、结果图和 mask 对比展示
- 土地类别面积占比统计
- 用户注册、登录和个人信息管理
- SQLite/PostgreSQL 历史记录
- 历史结果查看、下载和删除
- 本地文件存储或 MinIO 对象存储
- Windows、macOS、Linux Docker 部署
- OpenEarthMap 数据准备、训练、断点续训和测试集评估
- 模型 GitHub Release 打包与 SHA256 校验

## 技术栈

| 模块 | 技术 |
|---|---|
| 前端 | Vue 3、Vite、Element Plus、Pinia、Axios |
| 后端 | FastAPI、Pydantic、SQLAlchemy、Uvicorn |
| AI | PyTorch、Transformers、SegFormer、Pillow、OpenCV |
| 地理空间 | Rasterio、Shapely、PyProj、GeoJSON |
| 数据 | OpenEarthMap、区域互斥 train/val/test 划分 |
| 存储 | SQLite、PostgreSQL、MinIO、本地静态文件 |
| 部署 | Docker Compose、Nginx |

## 快速开始：Docker

Docker 是跨平台体验已经训练好模型的推荐方式，支持 Windows、macOS 和 Linux。

### 一键启动

前提：安装并启动 Docker Desktop。模型训练数据集不是运行依赖，无需下载。

- macOS：双击项目根目录的 `一键启动.command`；停止时双击 `一键停止.command`。
- Windows：双击项目根目录的 `start-docker.bat`；停止时双击 `stop-docker.bat`。
  中文文件名 `一键启动.bat` / `一键停止.bat` 也保留可用。
- Linux/macOS 终端：运行 `bash scripts/docker-start.sh`。

启动脚本会自动完成以下工作：

1. 检查 Docker Desktop；
2. 本地存在模型权重时直接复用，不重复下载；
3. 缺少权重时从本仓库最新 GitHub Release 下载模型包并校验 SHA256；
4. 检测到本地源码修改或非 Git 下载包时，自动构建并运行当前代码；
5. 干净的 Git 克隆优先使用预构建镜像，不可用时回退到本地构建；
6. 启动服务并等待 `/health` 通过，然后显示访问地址。

可用 `LANDSCOPE_DEPLOY_MODE=local` 强制构建当前源码，或用
`LANDSCOPE_DEPLOY_MODE=prebuilt` 强制使用预构建镜像；默认 `auto` 通常无需设置。

如果网络无法连接 `auth.docker.io`，可在根目录 `.env` 设置基础镜像代理，例如：

```env
DOCKER_REGISTRY=docker.m.daocloud.io
```

该配置只改变 Python、Node、Nginx 等基础镜像的拉取地址，不会改变项目代码或模型权重。

### 1. 准备模型

普通 Git 仓库不包含 `model.safetensors`。一键脚本会从项目的 GitHub Release 自动准备；
也可以手动下载模型压缩包，解压后确保存在：

```text
backend/models/segformer/finetuned/
└── segformer-b1_openearthmap_20260729_095812/
    ├── best_model/
    │   ├── config.json
    │   └── model.safetensors
    ├── metadata/
    └── experiment_record.json
```

### 2. 启动前后端

```bash
docker compose up -d --build backend frontend
```

访问地址：

- 前端：http://localhost:5173
- 后端健康检查：http://localhost:8001/health（以 `.env` 的 `BACKEND_PORT` 为准）
- API 文档：http://localhost:8001/docs

查看日志：

```bash
docker compose logs -f backend frontend
```

停止服务：

```bash
docker compose down
```

默认使用 SQLite 和本地文件存储。如果需要 PostgreSQL、Redis、MinIO：

```bash
docker compose --profile platform up -d postgres redis minio
```

### Docker GPU 说明

- macOS Docker 无法使用 Apple MPS，默认 CPU 推理。
- Windows/Linux Docker 当前配置默认 CPU 推理。
- Windows RTX 3060 推荐直接使用本机 Python + CUDA。
- Linux NVIDIA Docker 需要额外配置 NVIDIA Container Toolkit 和 CUDA 版 PyTorch 镜像。
- 不建议在普通 Docker Desktop 容器中重新训练模型。

macOS 详细步骤见 [macOS Docker 运行指南](docs/macOS-Docker运行指南.md)。

## Windows 本机 CUDA 运行

推荐 Python 3.10。

```powershell
py -3.10 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
pip install -r backend\requirements.txt
```

复制配置：

```powershell
Copy-Item .env.example .env
```

启动后端：

```powershell
python backend\main.py
```

启动前端：

```powershell
cd frontend
npm install
npm run dev
```

PyTorch 必须满足：

```powershell
python -c "import torch; print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NONE')"
```

RTX 3060 环境中应输出 `True` 和正确的显卡名称。

## OpenEarthMap 数据集

数据集不随 Git 仓库或模型 Release 发布。训练时解压目录应为：

```text
backend/data/raw/openearthmap/extracted/OpenEarthMap_wo_xBD
```

当前元数据统计：

| 划分 | 数量 |
|---|---:|
| train | 1797 |
| val | 441 |
| test | 449 |
| 总计 | 2687 |

划分按地区隔离，降低同一地区影像同时进入训练集和测试集造成的数据泄漏风险。

OpenEarthMap 各区域可能有不同的数据许可。发布和使用原始影像前，请检查数据集官方
说明及对应区域许可。本仓库只发布代码、小型 metadata 和实验指标。

## 重新训练

禁止使用旧脚本 `backend/scripts/train/train_segformer.py`。正式训练入口是：

```text
backend/scripts/train/train_segformer_openearthmap.py
```

RTX 3060 6GB 推荐命令：

```powershell
python backend\scripts\train\train_segformer_openearthmap.py `
  --model nvidia/segformer-b1-finetuned-ade-512-512 `
  --image-size 512 `
  --batch-size 1 `
  --grad-accum-steps 8 `
  --epochs 100 `
  --lr 6e-5 `
  --patience 15 `
  --num-workers 4
```

如果 Windows DataLoader 卡住，将 `--num-workers` 改成 `0`。中断后使用
`last_checkpoint.pt` 断点续训，不要从头开始。

完整流程见 [OpenEarthMap 重新训练与部署指南](docs/OpenEarthMap重新训练与部署指南.md)。

## 模型评估

```powershell
python backend\scripts\train\evaluate_segformer_openearthmap.py `
  --run-dir backend\models\segformer\finetuned\segformer-b1_openearthmap_20260729_095812 `
  --split test `
  --visual-samples 30
```

评估输出包括：

- `evaluation_test/metrics.json`
- 30 张原图、真实 mask、预测结果对比图
- 每类 IoU、Dice、像素准确率和混淆矩阵数据

## API

主要接口：

| 方法 | 地址 | 说明 |
|---|---|---|
| GET | `/health` | 后端和数据库健康检查 |
| GET | `/docs` | Swagger API 文档 |
| POST | `/api/auth/register` | 注册 |
| POST | `/api/auth/login` | 登录 |
| POST | `/api/detection/single` | 单图语义分割 |
| GET/POST | `/api/change-audit/projects` | 查询/创建审计项目 |
| PUT/DELETE | `/api/change-audit/projects/{id}` | 编辑/删除审计项目 |
| POST | `/api/change-audit/projects/{id}/analyses` | 执行双时相变化审计 |
| GET | `/api/change-audit/analyses/{id}` | 获取审计详情 |
| PUT | `/api/change-audit/analyses/{id}/review` | 保存人工复核意见 |
| GET | `/api/change-audit/analyses/{id}/report.pdf` | 下载正式 PDF 报告 |
| GET | `/api/change-audit/analyses/{id}/evidence.zip` | 下载证据包 |
| GET | `/api/governance/dashboard` | 治理驾驶舱 |
| GET/POST | `/api/governance/projects/{id}/assets` | 空间资产台账 |
| GET/POST | `/api/governance/projects/{id}/stakeholder-reports` | 社会线索受理 |
| GET/POST | `/api/governance/projects/{id}/remediation-programs` | 整改专项 |
| POST | `/api/governance/cases/bulk-actions` | 案件原子批处理 |
| GET | `/api/governance/projects/{id}/insights` | 治理研判与风险画像 |
| GET | `/api/governance/projects/{id}/calendar` | 统一治理日历 |
| GET | `/api/governance/projects/{id}/calendar.ics` | 导出标准日历文件 |
| POST | `/api/governance/projects/{id}/capacity-scenario` | 人员产能沙盘 |
| GET | `/api/governance/operations/health` | 数据与运行健康 |
| GET | `/api/governance/projects/{id}/backup.zip` | 项目业务归档 |

## 变化审计使用方法

1. 登录后进入“变化审计”。
2. 新建审计项目；如需判断越界，可附加与影像坐标系一致的 GeoJSON 红线。
3. 上传覆盖同一区域的前后两期影像，并填写日期。
4. GeoTIFF 会自动读取空间信息并把后期影像重投影到前期网格；PNG/JPG 需尺寸一致并填写“米/像元”。
5. 启动审计，查看变化面积、风险斑块、土地转移表和红线外扰动。
6. 人工确认或退回结果，并填写复核意见。
7. 下载 PDF 或完整证据 ZIP，交付 `summary.json`、`change_matrix.csv`、`change_patches.geojson` 和 `audit_report.pdf`。

运行平台使用随项目发布的权重，不需要准备训练数据集。Mac 可完成部署和小规模 CPU 推理，
两期大图会比单图耗时更长。
| GET | `/api/detection/history` | 查询历史记录 |
| GET | `/api/detection/detail/{id}` | 查询分析详情 |
| GET | `/api/detection/models/list` | 查询模型列表 |

现有前端请求格式和 API 响应结构保持兼容。

## TIFF 兼容

浏览器通常不能原生渲染 TIFF。本项目采用以下方式兼容：

1. 原始 TIFF 文件完整保留，用于推理和下载。
2. 后端自动生成确定性的 `_preview.png`。
3. 前端使用 PNG 预览展示原始影像。
4. 结果图和 mask 始终使用真实 `.png` 扩展名和 `image/png` 类型。
5. 旧历史记录在读取时自动补生成预览图。

## 项目结构

```text
├── backend/                  # FastAPI、AI 推理、训练和数据脚本
├── frontend/                 # Vue 3 前端和 Nginx 配置
├── docs/                     # 开发、训练、部署和发布文档
├── scripts/                  # Windows/Linux 辅助脚本
├── storage/                  # 可选平台服务初始化文件
├── docker-compose.yml        # 跨平台容器编排
├── .env.example              # 环境变量模板
└── README.md
```

## 模型发布

模型发布包通过以下命令生成：

```powershell
python backend\scripts\package_model_release.py `
  --run-dir backend\models\segformer\finetuned\segformer-b1_openearthmap_20260729_095812
```

当前模型包 SHA256：

```text
67e994a605a61b31ea18f55d13c49bc7f6ee705958255e7313884e461bf4355d
```

模型权重、数据集、虚拟环境、运行数据库和缓存禁止提交到普通 Git 历史。模型 ZIP
应作为 GitHub Release Asset 发布。

发布流程见 [GitHub 发布说明](docs/GitHub发布说明.md)。

## 文档索引

- [OpenEarthMap 重新训练与部署指南](docs/OpenEarthMap重新训练与部署指南.md)
- [macOS Docker 运行指南](docs/macOS-Docker运行指南.md)
- [GitHub 克隆后本地运行说明](docs/GitHub克隆后本地运行说明.md)
- [GitHub 发布说明](docs/GitHub发布说明.md)
- [平台接口调用说明](docs/平台接口调用说明.md)
- [项目整体目录功能说明](docs/项目整体目录功能说明.md)
- [代码运行逻辑说明](docs/代码运行逻辑说明.md)
- [国土治理域架构](docs/GOVERNANCE_ARCHITECTURE.md)

## 安全与隐私

- 不要提交 `.env`、JWT 密钥或数据库密码。
- 不要提交 OpenEarthMap 原始数据和 ZIP。
- 不要提交 `model.safetensors`、checkpoint 或大模型权重。
- 发布前请修改默认 JWT、PostgreSQL 和 MinIO 密码。
- 本项目当前未声明开源许可证；公开使用、分发或二次授权前请由仓库所有者补充合适的 LICENSE。
