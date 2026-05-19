# rsod-web-platform

遥感目标智能检测平台

## Day 2 单图检测 + 前端模板

### 快速启动

**后端（端口 8000）**

```bash
cd backend
# Windows: .venv\Scripts\activate
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

**前端（端口 5173）**

```bash
cd frontend
npm install
npm run dev
```

浏览器访问 http://localhost:5173 ，登录后进入「智能检测」上传图片即可调用 YOLO11 推理。

### 主要 API

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/detection/single` | POST | 单图检测（multipart: file, model_name） |
| `/api/detection/history` | GET | 检测历史 |
| `/api/detection/detail/{id}` | GET | 检测详情 |
| `/api/targets/list` | GET | 目标类别列表 |
| `/health` | GET | 健康检查 |

### 项目结构

```
rsod-web-platform/
├── docker-compose.yml
├── backend/
│   ├── app/
│   │   ├── api/          # detection, targets
│   │   ├── models/       # Pydantic schemas
│   │   ├── services/     # YOLO detection_service
│   │   └── utils/
│   ├── static/
│   │   ├── uploads/
│   │   └── results/
│   └── main.py
└── frontend/             # Vue3 + Element Plus + Vite
    └── src/
        ├── views/        # 5 个业务页面
        ├── api/
        └── router/
```

## Day 1 环境搭建

详见 `docker-compose.yml` 与 `backend/.env.example`（PostgreSQL / Redis / MinIO）。
