# Day3 数据处理（feature/data-process）

团队仓库：[Land_use_classification_system](https://github.com/HJH0331/Land_use_classification_system)

## 一键流程

```powershell
cd backend

# 1. 导入你已下载的数据（改成你的 zip 或解压目录）
python scripts/data_process/import_raw_dataset.py "D:\Downloads\UCMerced_LandUse.zip"

# 2. 处理 + 划分 + 元数据 + 检查
python scripts/data_process/run_pipeline.py
```

## 目录结构（教程规范）

```text
backend/data/
├── raw/UCMerced_LandUse/Images/     # 原始数据
├── staging/prepared/                # 中间产物
└── processed/ucmerced_seg/
    ├── train|val|test/images|masks/
    └── metadata/
        ├── class_to_idx.json
        ├── dataset_config.yaml
        └── ...
```

## Git 协作

```powershell
git checkout feature/data-process
git add backend/scripts/data_process backend/data/raw/README.md backend/Day3-数据处理说明.md
git commit -m "feat: 完成 UCMerced 数据处理与分割训练集准备"
git push -u origin feature/data-process
```

勿提交 `raw/`、`processed/` 下的大文件（已在 .gitignore）。

<!-- DOC_PROGRESS_SYNC_START -->
## 当前进度同步（2026-05-25）

### 当前数据处理现状
当前项目中，数据处理相关脚本主要位于：

- `backend/scripts/data_process/`
- `backend/scripts/train/`

当前已可见的数据目录包括：

- `backend/data/raw/`
- `backend/data/processed/ucmerced_seg/`
- `backend/data/processed/ucmerced_seg/metadata/`

### 当前已存在的元数据
目前仓库中已经存在以下元数据文件：

- `class_colors.json`
- `class_names_cn.json`
- `class_to_idx.json`
- `idx_to_class.json`
- `dataset_config.yaml`
- `dataset_stats.json`
- `split.csv`

### 当前链路状态
- 数据预处理链路已具备基础目录与脚本
- 训练脚本已存在，但仍以当前本地训练/本地路径模式为主
- 数据元信息已经具备继续支撑模型训练与推理适配的基础

### 与平台化改造的关系
后续如果接入平台化能力，数据工程部分将进一步扩展为：

- 数据集元数据统一入库
- 数据集版本管理
- 训练任务与数据集版本关联
- 训练结果与模型版本关联

当前阶段该文档对应的是“已有数据处理链路说明”，不是最终平台版数据资产管理说明。

<!-- DOC_PROGRESS_SYNC_END -->
