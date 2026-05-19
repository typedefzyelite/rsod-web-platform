# rsod-web-platform

遥感目标智能检测平台

## Day 1 环境搭建

### 前置要求

- Git
- Docker Desktop
- Python 3.10+

### 快速启动

```bash
# 1. 启动基础设施（PostgreSQL / Redis / MinIO）
docker compose up -d

# 2. 后端虚拟环境与依赖
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. 启动 API 服务
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 服务地址

| 服务 | 地址 |
|------|------|
| API 文档 | http://localhost:8000/docs |
| 健康检查 | http://localhost:8000/health |
| MinIO 控制台 | http://localhost:9001（minioadmin / minioadmin） |

### MinIO 存储桶

在 MinIO 控制台创建名为 `rsod-bucket` 的存储桶。

### 项目结构

```
rsod-web-platform/
├── docker-compose.yml
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── models/
│   │   ├── services/
│   │   ├── utils/
│   │   └── config.py
│   ├── models/
│   ├── data/
│   ├── main.py
│   ├── requirements.txt
│   ├── .env
│   └── .env.example
└── storage/
    ├── postgres/
    ├── redis/
    └── minio/
```
