"""SegFormer 训练脚本 - UCMerced 土地利用语义分割

用法:
    # 测试训练 (3 epochs, 小 batch)
    python scripts/train/train_segformer.py --epochs 3 --batch-size 2 --test-mode

    # 正式训练
    python scripts/train/train_segformer.py --epochs 50 --batch-size 8 --lr 2e-5

    # 从检查点继续训练
    python scripts/train/train_segformer.py --resume models/segformer/finetuned/latest/checkpoint.pth
"""

import os
import sys
import json
import time
import argparse
import logging
from pathlib import Path
from datetime import datetime

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms
from PIL import Image

# 添加项目根目录到路径（仅用于脚本导入引导）
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.ai.segformer_model import SimpleSegFormer
from app.utils.paths import Paths
from scripts.data_process.paths import PROCESSED_ROOT, UCMERCED_CLASSES, CLASS_TO_ID

# 配置日志
train_log_dir = Paths.ensure_dir(Paths.segformer_finetuned())

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(
            train_log_dir / "train.log",
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger(__name__)


class UCMercedSegDataset(Dataset):
    """UCMerced 语义分割数据集"""

    def __init__(self, root_dir: str, split: str = "train", transform=None):
        self.root_dir = Path(root_dir)
        self.split = split
        self.transform = transform

        self.image_dir = self.root_dir / split / "images"
        self.mask_dir = self.root_dir / split / "masks"

        # 收集所有图像-掩膜对 (图像是 .tif，掩膜是 .png)
        self.samples = []
        import os
        for img_filename in sorted(os.listdir(self.image_dir)):
            img_path = self.image_dir / img_filename
            if not img_path.is_file():
                continue
            # 将 .tif 扩展名替换为 .png 来找掩膜
            mask_filename = Path(img_filename).stem + ".png"
            mask_path = self.mask_dir / mask_filename
            if mask_path.exists():
                self.samples.append((img_path, mask_path))

        logger.info(f"Loaded {len(self.samples)} samples for {split}")

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        img_path, mask_path = self.samples[idx]

        # 读取图像
        image = Image.open(img_path).convert("RGB")
        mask = Image.open(mask_path).convert("L")  # 灰度掩膜

        # 应用变换
        if self.transform:
            image = self.transform(image)
            # mask = self.transform(mask)

        # 将掩膜转换为类别索引
        # 伪 mask 是整图单类别，需要从文件名提取类别
        class_name = mask_path.stem.split("_")[0]
        class_idx = CLASS_TO_ID.get(class_name, 0)

        # 创建全图掩膜
        mask_tensor = torch.full(
            (image.shape[1], image.shape[2]), class_idx, dtype=torch.long
        )

        return image, mask_tensor


def get_transforms(image_size: int = 256):
    """获取数据增强和标准化变换"""
    train_transform = transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.RandomHorizontalFlip(),
        transforms.RandomVerticalFlip(),
        transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.2),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    val_transform = transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    return train_transform, val_transform


def compute_iou(pred, target, num_classes):
    """计算 IoU"""
    iou = 0.0
    for cls in range(num_classes):
        pred_cls = (pred == cls)
        target_cls = (target == cls)
        intersection = (pred_cls & target_cls).sum().float()
        union = (pred_cls | target_cls).sum().float()
        if union > 0:
            iou += intersection / union
    return (iou / num_classes).item()


def compute_accuracy(pred, target):
    """计算像素级准确率"""
    correct = (pred == target).sum().float()
    total = target.numel()
    return (correct / total).item()


def train_one_epoch(model, train_loader, criterion, optimizer, device, epoch):
    """训练一个 epoch"""
    model.train()
    total_loss = 0.0
    total_iou = 0.0
    total_acc = 0.0
    num_batches = 0

    for batch_idx, (images, masks) in enumerate(train_loader):
        images = images.to(device)
        masks = masks.to(device)

        optimizer.zero_grad()
        outputs = model(images)

        # 调整输出尺寸以匹配掩膜
        if outputs.shape[2:] != masks.shape[1:]:
            outputs = nn.functional.interpolate(
                outputs, size=masks.shape[1:], mode="bilinear", align_corners=True
            )

        loss = criterion(outputs, masks)
        loss.backward()
        optimizer.step()

        total_loss += loss.item()

        # 计算指标
        preds = outputs.argmax(dim=1).detach().cpu()
        masks_cpu = masks.detach().cpu()
        total_iou += compute_iou(preds, masks_cpu, model.num_classes)
        total_acc += compute_accuracy(preds, masks_cpu)
        num_batches += 1

        if batch_idx % 10 == 0:
            logger.info(
                f"Epoch {epoch} [{batch_idx}/{len(train_loader)}] "
                f"Loss: {loss.item():.4f}"
            )

    avg_loss = total_loss / num_batches
    avg_iou = total_iou / num_batches
    avg_acc = total_acc / num_batches

    return avg_loss, avg_iou, avg_acc


@torch.no_grad()
def validate(model, val_loader, criterion, device):
    """验证"""
    model.eval()
    total_loss = 0.0
    total_iou = 0.0
    total_acc = 0.0
    num_batches = 0

    for images, masks in val_loader:
        images = images.to(device)
        masks = masks.to(device)

        outputs = model(images)

        if outputs.shape[2:] != masks.shape[1:]:
            outputs = nn.functional.interpolate(
                outputs, size=masks.shape[1:], mode="bilinear", align_corners=True
            )

        loss = criterion(outputs, masks)
        total_loss += loss.item()

        preds = outputs.argmax(dim=1).detach().cpu()
        masks_cpu = masks.detach().cpu()
        total_iou += compute_iou(preds, masks_cpu, model.num_classes)
        total_acc += compute_accuracy(preds, masks_cpu)
        num_batches += 1

    avg_loss = total_loss / num_batches
    avg_iou = total_iou / num_batches
    avg_acc = total_acc / num_batches

    return avg_loss, avg_iou, avg_acc


def save_checkpoint(model, optimizer, epoch, metrics, save_dir, is_best=False):
    """保存检查点"""
    save_dir = Path(save_dir)
    save_dir.mkdir(parents=True, exist_ok=True)

    # 保存最新检查点
    checkpoint = {
        "epoch": epoch,
        "model_state_dict": model.state_dict(),
        "optimizer_state_dict": optimizer.state_dict(),
        "metrics": metrics,
    }
    torch.save(checkpoint, save_dir / "checkpoint.pth")

    if is_best:
        torch.save(model.state_dict(), save_dir / "best_model.pth")
        logger.info(f"Saved best model at epoch {epoch}")


def main():
    parser = argparse.ArgumentParser(description="SegFormer Training Script")
    parser.add_argument("--epochs", type=int, default=50, help="训练轮数")
    parser.add_argument("--batch-size", type=int, default=8, help="批次大小")
    parser.add_argument("--lr", type=float, default=2e-5, help="学习率")
    parser.add_argument("--image-size", type=int, default=256, help="图像尺寸")
    parser.add_argument("--num-workers", type=int, default=4, help="数据加载线程数")
    parser.add_argument("--test-mode", action="store_true", help="测试模式 (仅 3 epochs)")
    parser.add_argument("--resume", type=str, default=None, help="从检查点继续训练")
    parser.add_argument("--no-transformers", action="store_true", help="不使用 transformers 库")
    parser.add_argument(
        "--output-dir",
        type=str,
        default=str(Paths.segformer_finetuned()),
        help="输出目录",
    )

    args = parser.parse_args()

    if args.test_mode:
        args.epochs = 3
        args.batch_size = 2
        logger.info("Running in TEST mode (3 epochs, batch_size=2)")

    # 配置
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info(f"Using device: {device}")

    num_classes = len(UCMERCED_CLASSES)
    logger.info(f"Number of classes: {num_classes}")

    # 数据
    data_root = PROCESSED_ROOT
    train_transform, val_transform = get_transforms(args.image_size)

    train_dataset = UCMercedSegDataset(data_root, "train", train_transform)
    val_dataset = UCMercedSegDataset(data_root, "val", val_transform)

    train_loader = DataLoader(
        train_dataset, batch_size=args.batch_size, shuffle=True, num_workers=args.num_workers
    )
    val_loader = DataLoader(
        val_dataset, batch_size=args.batch_size, shuffle=False, num_workers=args.num_workers
    )

    # 模型
    model = SimpleSegFormer(num_classes, use_transformers=not args.no_transformers)
    model = model.to(device)

    # 损失和优化器
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    scheduler = optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)

    # 恢复训练
    start_epoch = 0
    if args.resume:
        resume_path = Paths.resolve_under_root(args.resume)
        checkpoint = torch.load(resume_path, map_location=device)
        logger.info(f"Loading checkpoint from: {resume_path}")
        model.load_state_dict(checkpoint["model_state_dict"])
        optimizer.load_state_dict(checkpoint["optimizer_state_dict"])
        start_epoch = checkpoint["epoch"] + 1
        logger.info(f"Resumed from epoch {start_epoch}")

    # 训练循环
    best_iou = 0.0
    output_base_dir = Paths.resolve_under_root(args.output_dir)
    output_dir = output_base_dir / f"segformer_ucmerced_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.info(f"Output directory: {output_dir}")
    logger.info(f"Starting training for {args.epochs} epochs")

    history = {"train_loss": [], "train_iou": [], "train_acc": [],
               "val_loss": [], "val_iou": [], "val_acc": []}

    for epoch in range(start_epoch, args.epochs):
        start_time = time.time()

        # 训练
        train_loss, train_iou, train_acc = train_one_epoch(
            model, train_loader, criterion, optimizer, device, epoch
        )
        scheduler.step()

        # 验证
        val_loss, val_iou, val_acc = validate(model, val_loader, criterion, device)

        epoch_time = time.time() - start_time

        logger.info(
            f"Epoch {epoch+1}/{args.epochs} | "
            f"Train Loss: {train_loss:.4f} | Train IoU: {train_iou:.4f} | Train Acc: {train_acc:.4f} | "
            f"Val Loss: {val_loss:.4f} | Val IoU: {val_iou:.4f} | Val Acc: {val_acc:.4f} | "
            f"Time: {epoch_time:.1f}s"
        )

        history["train_loss"].append(float(train_loss))
        history["train_iou"].append(float(train_iou))
        history["train_acc"].append(float(train_acc))
        history["val_loss"].append(float(val_loss))
        history["val_iou"].append(float(val_iou))
        history["val_acc"].append(float(val_acc))

        # 保存最佳模型
        is_best = val_iou > best_iou
        if is_best:
            best_iou = val_iou

        save_checkpoint(
            model, optimizer, epoch,
            {"val_iou": val_iou, "val_acc": val_acc, "best_iou": best_iou},
            output_dir,
            is_best,
        )

    # 保存训练历史
    with open(output_dir / "history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)

    # 保存实验记录
    experiment_record = {
        "model_version": output_dir.name,
        "train_date": datetime.now().isoformat(),
        "num_classes": num_classes,
        "classes": UCMERCED_CLASSES,
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "learning_rate": args.lr,
        "image_size": args.image_size,
        "device": str(device),
        "best_val_iou": best_iou,
        "final_val_acc": history["val_acc"][-1] if history["val_acc"] else 0,
        "output_dir": str(output_dir),
    }

    with open(output_dir / "experiment_record.json", "w", encoding="utf-8") as f:
        json.dump(experiment_record, f, indent=2, ensure_ascii=False)

    logger.info(f"Training completed! Best Val IoU: {best_iou:.4f}")
    logger.info(f"Results saved to: {output_dir}")


if __name__ == "__main__":
    main()
