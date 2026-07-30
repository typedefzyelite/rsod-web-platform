# GitHub 克隆后本地运行说明

本文档用于指导团队成员在克隆 `Land_use_classification_system` 仓库后，快速完成本地环境准备、依赖安装、模型补齐与前后端启动。

本文档基于当前仓库的实际结构与当前已完成功能编写，重点解决以下问题：

- 新成员拉取仓库后如何快速运行项目；
- 哪些资源会进入 Git，哪些资源需要仓库外补齐；
- 本地运行前后端时需要关注哪些关键文件与配置；
- 当前项目运行时与 SegFormer 推理主链路强相关的前提条件是什么。

---

## 1. 当前项目运行定位

当前项目不是单纯的页面原型仓库，而是已经具备以下核心能力的前后端分离系统：

- Vue 3 前端页面与路由结构
- FastAPI 后端服务
- SegFormer 单图土地利用语义分割推理
- 静态资源访问链路
- 历史记录、用户认证、个人中心等基础业务接口
- 平台健康、数据集、训练任务、模型注册、推理历史等平台接口骨架

但在本地运行时，真正影响“能不能跑起来”的关键仍然是以下几项：

1. Python / Node 依赖是否安装完整
2. 模型权重与实验记录文件是否存在
3. metadata 元数据目录是否完整
4. `.env` 配置是否与本地实际资源一致

---

## 2. 克隆前建议准备的环境

### 2.1 操作系统

当前项目优先适配以下环境：

- Windows 10 / 11
- Linux（如 Ubuntu）
- macOS（前后端基础运行通常可行，但 AI 环境请按本机情况单独验证）

### 2.2 基础软件

建议提前安装：

- Git
- Python 3.10 或 3.11
- Node.js 18+
- npm 9+
- 可选：CUDA 与对应显卡驱动
- 可选：Docker / Docker Compose
- 任意代码编辑器（Cursor / VS Code / PyCharm 等）

### 2.3 推荐统一版本

为了降低团队依赖差异，建议优先统一为：

- Python：`3.10.x`
- Node.js：`18.x`

---

## 3. 克隆项目

在本地执行：

```bash
git clone git@github.com:HJH0331/Land_use_classification_system.git
cd Land_use_classification_system
```

克隆完成后，建议首先确认根目录中至少存在以下内容：

```text
backend/
frontend/
docs/
storage/
.env.example
docker-compose.yml
README.md
```

---

## 4. 哪些内容通常会进入 Git

建议保留在 Git 仓库中的内容包括：

- 源代码
- `README.md`
- `docs/` 文档
- `.env.example`
- `backend/requirements.txt`
- `frontend/package.json`
- `frontend/package-lock.json`
- 轻量级 metadata 配置文件
- 目录结构占位文件

---

## 5. 哪些内容通常不会进入 Git

以下内容通常不建议直接提交到 Git 仓库，而应通过共享目录、网盘、对象存储或 Release 附件方式分发：

- 大体积模型权重文件
- 大体积训练中间产物
- 原始遥感数据集
- 大规模训练 / 验证 / 测试图像
- 本地运行生成的上传图、结果图
- 本地虚拟环境目录

典型包括：

- `backend/models/segformer/finetuned/.../best_model.pth`
- `backend/models/segformer/finetuned/.../checkpoint.pth`
- 原始数据图片
- 本地运行时生成的结果文件

---

## 6. 克隆后必须补齐的关键资源

## 6.1 模型权重与实验记录

当前项目依赖 SegFormer 本地离线推理，至少需要保证模型目录中存在：

```text
backend/models/segformer/finetuned/segformer_ucmerced_20260522_142858/
├── best_model.pth
├── experiment_record.json
└── history.json
```

其中最关键的是：

- `best_model.pth`
- `experiment_record.json`

如果模型权重文件不存在，后端即使启动成功，实际执行推理时也会失败。

---

## 6.2 metadata 元数据目录

当前推理依赖以下目录：

```text
backend/data/processed/ucmerced_seg/metadata/
```

其中建议至少包含：

- `idx_to_class.json`
- `class_names_cn.json`
- `class_colors.json`
- `class_to_idx.json`
- `dataset_config.yaml`
- `dataset_stats.json`
- `split.csv`

metadata 体积较小，建议直接纳入 Git；  
如果团队未将其纳入 Git，则必须提供独立共享包。

---

## 6.3 可选测试图片

为方便新成员完成首次联调，建议团队额外提供一张轻量测试图，供以下场景使用：

- 单图分析接口快速验证
- 前端分析页面功能演示
- 训练 / 推理资源未完全准备时的最小回归测试

---

## 7. 环境变量配置

项目根目录已提供：

```text
.env.example
```

建议每位开发者在本地复制一份：

### Windows
```bash
copy .env.example .env
```

### Linux / macOS
```bash
cp .env.example .env
```

---

## 8. 建议重点检查的环境变量

当前本地运行时，建议至少检查以下配置是否正确：

```env
SEGFORMER_MODEL_PATH=backend/models/segformer/finetuned/segformer_ucmerced_20260522_142858/best_model.pth
SEGFORMER_METADATA_DIR=backend/data/processed/ucmerced_seg/metadata
SEGFORMER_EXPERIMENT_RECORD_PATH=backend/models/segformer/finetuned/segformer_ucmerced_20260522_142858/experiment_record.json
SEGFORMER_DEVICE=auto
SEGFORMER_IMAGE_SIZE=256
SEGFORMER_OVERLAY_ALPHA=0.45
SEGFORMER_USE_TRANSFORMERS=true
```

此外，也建议确认以下配置：

- `BACKEND_HOST`
- `BACKEND_PORT`
- `FRONTEND_PORT`
- `VITE_API_BASE_URL`
- `DATABASE_URL`
- `STATIC_DIR`

如果团队切换了模型版本、metadata 目录或端口配置，应同步更新：

- `.env.example`
- `README.md`
- 相关文档说明
- 共享模型资源说明

---

## 9. 后端运行步骤

## 9.1 创建虚拟环境

建议在项目根目录执行：

### Windows
```bash
python -m venv .venv
.venv\Scripts\activate
```

### Linux / macOS
```bash
python3 -m venv .venv
source .venv/bin/activate
```

---

## 9.2 安装依赖

```bash
pip install -r backend/requirements.txt
```

如果安装较慢，可按团队统一方案使用镜像源。

---

## 9.3 启动后端

建议在项目根目录执行：

```bash
python backend/main.py
```

后端启动成功后，通常可访问：

- `http://127.0.0.1:8000/`
- `http://127.0.0.1:8000/health`
- `http://127.0.0.1:8000/docs`

---

## 9.4 启动后建议检查的事项

至少确认以下几点：

1. 没有出现 `transformers` 缺失报错
2. 没有出现模型文件不存在报错
3. 没有出现 metadata 缺失报错
4. 没有出现数据库初始化失败或连接错误
5. Swagger 文档页可正常打开

---

## 10. 前端运行步骤

进入前端目录：

```bash
cd frontend
```

安装依赖：

```bash
npm install
```

如需严格对齐锁文件版本，也可以使用：

```bash
npm ci
```

启动前端：

```bash
npm run dev
```

默认访问地址通常为：

- `http://127.0.0.1:5173`

---

## 11. 推荐的首次验证流程

建议新成员按以下顺序验证项目。

### 第一步：验证后端
- 能正常启动 FastAPI
- 能访问 `/docs`
- 能访问 `/health`

### 第二步：验证前端
- 能打开前端首页
- 路由跳转正常
- 页面基础资源能加载

### 第三步：验证单图分析主链路
- 打开土地利用分析页
- 上传一张测试图
- 成功调用分析接口
- 页面能够展示原图、结果图与类别统计

### 第四步：验证接口体系
可进一步检查：

- 认证接口是否可访问
- 历史记录接口是否可访问
- 平台接口是否已挂载到 `/api/platform`

---

## 12. 常见问题与排查建议

## 12.1 模型文件不存在

常见表现：

```text
FileNotFoundError: ... best_model.pth
```

处理方式：

- 检查模型目录是否已从共享位置复制到本地
- 检查 `.env` 中模型路径是否正确
- 检查目录命名是否与当前文档一致

---

## 12.2 metadata 缺失

常见表现：

```text
FileNotFoundError: idx_to_class.json
```

处理方式：

- 检查 `backend/data/processed/ucmerced_seg/metadata/` 是否完整
- 检查 metadata 是否被误删或未同步
- 确认路径是否仍基于项目相对路径

---

## 12.3 缺少 transformers

常见表现：

```text
No module named 'transformers'
```

处理方式：

```bash
pip install transformers safetensors
```

更推荐的方式仍是：

```bash
pip install -r backend/requirements.txt
```

---

## 12.4 PyTorch 安装失败或 GPU 不可用

处理建议：

- 优先保证 CPU 版本能跑通
- GPU 环境由有需要的成员单独适配
- 团队统一默认“本地开发可先基于 CPU 推理验证”

---

## 12.5 前端请求失败

处理建议：

- 检查后端是否已启动
- 检查 `VITE_API_BASE_URL` 或代理配置
- 打开浏览器控制台与 Network 面板查看报错
- 查看后端终端日志定位接口错误

---

## 12.6 Windows 路径问题

处理建议：

- 优先使用项目相对路径
- 不要将本机绝对路径硬编码进代码
- 尽量通过 `.env` 管理路径配置
- 按文档中推荐命令启动项目

---

## 13. 团队推荐的最小可运行包

建议团队长期维护一份“最小可运行资源包”，至少包含以下内容。

### 13.1 仓库中必须存在
- 全部源代码
- `docs/`
- `.env.example`
- `backend/requirements.txt`
- `frontend/package.json`
- `frontend/package-lock.json`
- metadata 目录或其同步说明

### 13.2 仓库外共享资源建议包含
- `best_model.pth`
- `experiment_record.json`
- 可选测试图
- 可选 demo 数据

### 13.3 团队共享说明建议包含
- 模型下载地址
- 数据下载地址
- 推荐模型版本
- 推荐 Python / Node 版本
- 常见问题排查清单

---

## 14. 相关文档建议阅读顺序

建议新成员优先阅读以下文档：

1. `README.md`
   - 了解项目整体定位与当前能力边界

2. `docs/项目整体目录功能说明.md`
   - 了解后端、前端、模型、数据、部署目录职责

3. `docs/平台接口调用说明.md`
   - 了解基础业务接口与平台接口的边界

4. `docs/GitHub克隆后本地运行说明.md`
   - 按本文档完成本地运行

---

## 15. 总结

当前项目已经具备较明确的本地运行基础，能够支持：

- 后端服务启动
- 前端页面启动
- SegFormer 单图语义分割推理
- 前后端联调验证
- 平台接口结构级联调

只要团队后续持续维护好以下四类内容：

1. 仓库代码
2. 模型共享资源
3. `.env.example`
4. 文档说明

那么新成员在 GitHub 克隆项目后，就可以较稳定地完成本地启动、联调和继续开发。
