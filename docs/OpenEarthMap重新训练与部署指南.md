# OpenEarthMap 真语义分割重新训练与部署指南

本文档对应 V2 训练链路。它不会覆盖旧的 UCMerced 训练脚本，也不会改变前端上传、结果展示、历史记录或 `/api/detection/single` 的请求格式。

## 1. 为什么必须使用 V2

旧数据链路把 UCMerced 场景分类标签扩展为整图单类别伪 mask，无法学习真实建筑、道路和水域边界。V2 使用 OpenEarthMap 的人工像素标注，并保留官方 0～8 共九个训练类别：

| id | 类别 |
|---:|---|
| 0 | background |
| 1 | bareland |
| 2 | rangeland |
| 3 | developed_space |
| 4 | road |
| 5 | tree |
| 6 | water |
| 7 | agriculture |
| 8 | building |

推理结果会归并为“其他与裸地、人工建成区、交通路网、农业与耕地、自然植被、水域与滩涂”，前端仍接收原有 `class_stats`、结果图和 mask URL。

## 2. 数据集来源和许可

- 官方项目：https://github.com/bao18/open_earth_map
- 官方数据：https://zenodo.org/records/7223446
- 数据大小：压缩包约 9.1 GB
- MD5：`64155d1dc9d3b68536063f79878e1a67`

OpenEarthMap 的 RGB 来源许可因区域而异；部分未明确声明或公共领域区域的标签使用 CC BY-NC-SA 4.0。发布项目、论文或演示时应引用原论文，并在商业使用前逐区域核对 attribution。

## 3. RTX 3060 环境

推荐 Windows/Linux、Python 3.10、NVIDIA 驱动和 CUDA 版本 PyTorch。先根据 PyTorch 官网为本机 CUDA 安装 PyTorch，再安装项目依赖。若直接安装 requirements，pip 可能安装 CPU 版 PyTorch，因此务必执行：

```powershell
pip install -r backend/requirements-training.txt
```

```powershell
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.version.cuda)"
```

期望 `torch.cuda.is_available()` 输出 `True`。

建议：

- 桌面 RTX 3060 12GB：SegFormer-B2，batch 2，梯度累积 4。
- 笔记本 RTX 3060 6GB：SegFormer-B0/B1，batch 1～2，梯度累积 8。
- 显存不足时先降低 batch，不要优先降低图片尺寸。

## 4. 下载和准备数据

在仓库根目录执行：

```powershell
python backend/scripts/data_process/download_openearthmap.py --extract
python backend/scripts/data_process/prepare_openearthmap_v2.py --compute-class-stats
```

下载可断点续传。文件默认位于：

```text
backend/data/raw/openearthmap/
├── OpenEarthMap.zip
└── extracted/
```

准备脚本不会复制 9GB 数据，只会生成相对路径 manifest：

```text
backend/data/processed/openearthmap_v2/metadata/
├── train.csv
├── val.csv
├── test.csv
├── class_to_idx.json
├── idx_to_class.json
├── class_names_cn.json
├── class_colors.json
├── merged_classes.json
└── dataset_stats.json
```

训练、验证、测试按城市/区域划分，而不是随机切瓦片，从而避免相邻影像泄漏导致虚高指标。官方压缩包缺少的 xBD RGB 会被自动跳过，只收集真实存在的 image/label 配对。

## 5. 必须先跑冒烟测试

```powershell
python backend/scripts/train/train_segformer_openearthmap.py `
  --model nvidia/segformer-b0-finetuned-ade-512-512 `
  --epochs 2 `
  --batch-size 2 `
  --grad-accum-steps 2 `
  --max-train-samples 32 `
  --max-val-samples 16 `
  --skip-test `
  --run-name smoke_openearthmap_b0
```

这个阶段只验证读取、增强、前向传播、反向传播、保存模型和指标，不评价最终效果。

## 6. RTX 3060 12GB 正式训练

```powershell
python backend/scripts/train/train_segformer_openearthmap.py `
  --model nvidia/segformer-b2-finetuned-ade-512-512 `
  --image-size 512 `
  --batch-size 2 `
  --grad-accum-steps 4 `
  --epochs 100 `
  --lr 6e-5 `
  --patience 15 `
  --num-workers 4
```

主要功能：

- ADE20K 预训练 SegFormer-B2；
- image/mask 同步随机裁剪、翻转、旋转；
- mask 使用最近邻插值；
- CrossEntropy + Dice Loss；
- 自动类别权重（需要准备数据时加 `--compute-class-stats`）；
- FP16 混合精度；
- 梯度累积和梯度裁剪；
- polynomial 学习率和 warmup；
- 按验证集 mIoU 保存最佳模型；
- early stopping；
- 每类 IoU、Dice、支持像素数和混淆矩阵；
- 最后在未参与调参的 test manifest 上评估。

## 7. 断点续训

每轮保存：

```text
<run_dir>/last_checkpoint.pt
```

继续训练：

```powershell
python backend/scripts/train/train_segformer_openearthmap.py `
  --resume backend/models/segformer/finetuned/<run_id>/last_checkpoint.pt `
  --run-name <run_id>
```

恢复时应保持模型、图片尺寸、batch、梯度累积和基础学习率与原实验一致。

如果 12GB 3060 希望尝试更大的 B3，可在 B2 基线稳定后运行：

```powershell
python backend/scripts/train/train_segformer_openearthmap.py `
  --model nvidia/segformer-b3-finetuned-ade-512-512 `
  --image-size 512 `
  --batch-size 1 `
  --grad-accum-steps 8 `
  --gradient-checkpointing `
  --epochs 100 `
  --patience 15
```

B3 不保证一定优于 B2；以相同 test manifest 的 mIoU 和实际边界效果决定最终模型。

## 8. 输出目录

```text
backend/models/segformer/finetuned/<run_id>/
├── best_model/
│   ├── config.json
│   └── model.safetensors
├── metadata/
├── experiment_record.json
├── history.json
├── best_metrics.json
├── test_metrics.json
└── last_checkpoint.pt
```

训练结束后可以重新评估并导出“原图 / 真值 / 预测”对比图：

```powershell
python backend/scripts/train/evaluate_segformer_openearthmap.py `
  --run-dir backend/models/segformer/finetuned/<run_id> `
  --split test `
  --visual-samples 30
```

输出写入 `<run_id>/evaluation_test/`。

模型注册服务同时兼容旧 `best_model.pth` 和新的 `best_model/` 目录。

## 9. 在后端激活新模型

方式一：修改根目录 `.env`：

```env
SEGFORMER_MODEL_PATH=backend/models/segformer/finetuned/<run_id>/best_model
SEGFORMER_EXPERIMENT_RECORD_PATH=backend/models/segformer/finetuned/<run_id>/experiment_record.json
# 可选：水平翻转测试时增强，精度通常略升但推理耗时接近翻倍
SEGFORMER_TTA=true
```

重启后端即可。metadata 和 image size 会从实验记录自动解析。

方式二：后端运行后调用模型注册接口：

```text
POST /api/platform/models/activate
```

激活后检测服务会在下一次推理时加载新模型。

## 10. 常见问题

### CUDA 为 False

安装的是 CPU 版 PyTorch。根据 PyTorch 官网选择与驱动匹配的 CUDA wheel 后重新安装。

### CUDA out of memory

依次尝试：batch 2→1、grad accumulation 4→8、B2→B1/B0。保持 512 尺寸通常比直接缩到 256 更有利于道路和建筑边界。

### Windows DataLoader 卡住

将 `--num-workers 4` 改为 `--num-workers 0`。

### Hugging Face 下载失败

先在可联网机器下载基础模型，将本地模型目录传给 `--model`。正式训练完成后的 `best_model/` 完全支持离线推理。

## 11. GitHub 发布

代码、metadata、实验 JSON 和少量结果图可以提交。数据集、`last_checkpoint.pt` 和 `model.safetensors` 已被 `.gitignore` 排除。正式权重建议放到 GitHub Release，并附：

- 模型文件；
- SHA256；
- `experiment_record.json`；
- `test_metrics.json`；
- 数据集与预训练模型引用；
- 许可证说明。

训练完成后可以自动生成 Release 压缩包和 SHA256：

```powershell
python backend/scripts/package_model_release.py `
  --run-dir backend/models/segformer/finetuned/<run_id>
```

输出位于 `dist/model_releases/`。在 GitHub 仓库的 Releases 页面创建新版本，将 ZIP 和 `SHA256SUMS.txt` 作为附件上传；不要使用 `git add -f` 强行把权重提交进普通 Git 历史。
