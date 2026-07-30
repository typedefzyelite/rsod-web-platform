#!/usr/bin/env python3
"""Fine-tune a pretrained SegFormer on real OpenEarthMap pixel masks.

Recommended RTX 3060 12 GB baseline:
    python backend/scripts/train/train_segformer_openearthmap.py \
      --model nvidia/segformer-b2-finetuned-ade-512-512 \
      --image-size 512 --batch-size 2 --grad-accum-steps 4 --epochs 100

For a 6 GB RTX 3060 laptop GPU, start with B0, batch size 2 and accumulation 8.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import shutil
import sys
import time
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageEnhance, ImageFilter
from torch import nn
from torch.utils.data import DataLoader, Dataset

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.ai.landcover_classes import OPENEARTHMAP_CLASSES
from app.utils.paths import Paths


DEFAULT_METADATA = Paths.processed_data() / "openearthmap_v2" / "metadata"
DEFAULT_DATA_ROOT = Paths.raw_data() / "openearthmap" / "extracted" / "OpenEarthMap_wo_xBD"
DEFAULT_OUTPUT = Paths.segformer_finetuned()
IGNORE_INDEX = 255
IMAGE_MEAN = torch.tensor([0.485, 0.456, 0.406], dtype=torch.float32)
IMAGE_STD = torch.tensor([0.229, 0.224, 0.225], dtype=torch.float32)


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def resolve_device(requested: str) -> torch.device:
    value = requested.lower().strip()
    if value != "auto":
        return torch.device(value)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def read_manifest(path: Path, max_samples: int | None = None) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Manifest not found: {path}")
    with path.open("r", encoding="utf-8", newline="") as file_obj:
        rows = list(csv.DictReader(file_obj))
    if max_samples:
        rows = rows[:max_samples]
    if not rows:
        raise RuntimeError(f"Manifest is empty: {path}")
    return rows


def find_data_root(metadata_dir: Path, override: Path | None) -> Path:
    if override:
        root = override.expanduser().resolve()
    else:
        stats_path = metadata_dir / "dataset_stats.json"
        root = DEFAULT_DATA_ROOT
        if stats_path.is_file():
            stats = json.loads(stats_path.read_text(encoding="utf-8"))
            recorded = stats.get("dataset_root")
            if recorded:
                root = Path(recorded)
                if not root.is_absolute():
                    root = Paths.project_root() / root
        root = root.expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(
            f"OpenEarthMap data root not found: {root}. "
            "Run prepare_openearthmap_v2.py or pass --data-root."
        )
    return root


class PairedTransform:
    """Synchronous image/mask augmentation without interpolating label ids."""

    def __init__(self, image_size: int, training: bool):
        self.image_size = image_size
        self.training = training

    @staticmethod
    def _resize(image: Image.Image, mask: Image.Image, size: tuple[int, int]):
        return (
            image.resize(size, Image.Resampling.BILINEAR),
            mask.resize(size, Image.Resampling.NEAREST),
        )

    def _random_crop(self, image: Image.Image, mask: Image.Image):
        scale = random.uniform(0.65, 1.5)
        target_short = max(self.image_size, round(self.image_size * scale))
        width, height = image.size
        resize_scale = target_short / min(width, height)
        new_size = (max(self.image_size, round(width * resize_scale)),
                    max(self.image_size, round(height * resize_scale)))
        image, mask = self._resize(image, mask, new_size)
        best_box = None
        best_score = -1.0
        # Prefer informative crops without completely excluding ordinary
        # background patches. This improves roads/buildings on imbalanced data.
        for _ in range(5):
            left = random.randint(0, image.width - self.image_size)
            top = random.randint(0, image.height - self.image_size)
            box = (left, top, left + self.image_size, top + self.image_size)
            mask_crop = np.asarray(mask.crop(box), dtype=np.uint8)
            foreground_ratio = float(np.mean(mask_crop != 0))
            class_count = int(np.unique(mask_crop).size)
            score = foreground_ratio + 0.03 * class_count
            if score > best_score:
                best_score = score
                best_box = box
            if foreground_ratio >= 0.10 and class_count >= 2:
                break
        assert best_box is not None
        return image.crop(best_box), mask.crop(best_box)

    def _validation_resize(self, image: Image.Image, mask: Image.Image):
        return self._resize(image, mask, (self.image_size, self.image_size))

    def __call__(self, image: Image.Image, mask: Image.Image):
        if self.training:
            image, mask = self._random_crop(image, mask)
            if random.random() < 0.5:
                image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                mask = mask.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            if random.random() < 0.5:
                image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                mask = mask.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            rotations = random.randint(0, 3)
            if rotations:
                angle = rotations * 90
                image = image.rotate(angle, resample=Image.Resampling.BILINEAR)
                mask = mask.rotate(angle, resample=Image.Resampling.NEAREST)

            if random.random() < 0.8:
                image = ImageEnhance.Brightness(image).enhance(random.uniform(0.8, 1.2))
                image = ImageEnhance.Contrast(image).enhance(random.uniform(0.8, 1.2))
                image = ImageEnhance.Color(image).enhance(random.uniform(0.8, 1.2))
            if random.random() < 0.15:
                image = image.filter(ImageFilter.GaussianBlur(radius=random.uniform(0.1, 1.2)))
        else:
            image, mask = self._validation_resize(image, mask)

        image_array = np.asarray(image, dtype=np.float32).copy() / 255.0
        image_tensor = torch.from_numpy(image_array).permute(2, 0, 1)
        image_tensor = (image_tensor - IMAGE_MEAN[:, None, None]) / IMAGE_STD[:, None, None]

        mask_array = np.asarray(mask, dtype=np.int64).copy()
        invalid = (mask_array < 0) | (mask_array >= len(OPENEARTHMAP_CLASSES))
        mask_array[invalid] = IGNORE_INDEX
        mask_tensor = torch.from_numpy(mask_array).long()
        return image_tensor, mask_tensor


class OpenEarthMapDataset(Dataset):
    def __init__(
        self,
        rows: list[dict[str, str]],
        data_root: Path,
        image_size: int,
        training: bool,
    ):
        self.rows = rows
        self.data_root = data_root
        self.transform = PairedTransform(image_size=image_size, training=training)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        row = self.rows[index]
        image_path = self.data_root / row["image"]
        mask_path = self.data_root / row["mask"]
        image = Image.open(image_path).convert("RGB")
        mask = Image.open(mask_path)
        image_tensor, mask_tensor = self.transform(image, mask)
        return image_tensor, mask_tensor


class DiceLoss(nn.Module):
    def __init__(self, num_classes: int, ignore_index: int = IGNORE_INDEX):
        super().__init__()
        self.num_classes = num_classes
        self.ignore_index = ignore_index

    def forward(self, logits: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
        valid = target != self.ignore_index
        safe_target = target.clone()
        safe_target[~valid] = 0
        one_hot = F.one_hot(safe_target, num_classes=self.num_classes).permute(0, 3, 1, 2)
        one_hot = one_hot.float() * valid.unsqueeze(1)
        probabilities = torch.softmax(logits, dim=1) * valid.unsqueeze(1)
        intersection = (probabilities * one_hot).sum(dim=(0, 2, 3))
        denominator = probabilities.sum(dim=(0, 2, 3)) + one_hot.sum(dim=(0, 2, 3))
        dice = (2.0 * intersection + 1.0) / (denominator + 1.0)
        present = one_hot.sum(dim=(0, 2, 3)) > 0
        return 1.0 - dice[present].mean() if present.any() else logits.sum() * 0.0


class ConfusionMatrix:
    def __init__(self, num_classes: int):
        self.num_classes = num_classes
        self.matrix = torch.zeros((num_classes, num_classes), dtype=torch.int64)

    def update(self, prediction: torch.Tensor, target: torch.Tensor) -> None:
        prediction = prediction.detach().cpu().reshape(-1)
        target = target.detach().cpu().reshape(-1)
        valid = (target >= 0) & (target < self.num_classes)
        encoded = self.num_classes * target[valid] + prediction[valid]
        counts = torch.bincount(encoded, minlength=self.num_classes**2)
        self.matrix += counts.reshape(self.num_classes, self.num_classes)

    def compute(self) -> dict:
        matrix = self.matrix.float()
        true_positive = matrix.diag()
        false_positive = matrix.sum(dim=0) - true_positive
        false_negative = matrix.sum(dim=1) - true_positive
        union = true_positive + false_positive + false_negative
        support = matrix.sum(dim=1)

        iou = torch.where(union > 0, true_positive / union, torch.nan)
        dice = torch.where(
            2 * true_positive + false_positive + false_negative > 0,
            2 * true_positive / (2 * true_positive + false_positive + false_negative),
            torch.nan,
        )
        accuracy = true_positive.sum() / matrix.sum().clamp_min(1)
        return {
            "pixel_accuracy": float(accuracy),
            "miou": float(torch.nanmean(iou)),
            "mean_dice": float(torch.nanmean(dice)),
            "per_class_iou": [None if torch.isnan(v) else float(v) for v in iou],
            "per_class_dice": [None if torch.isnan(v) else float(v) for v in dice],
            "per_class_support": [int(v) for v in support],
            "confusion_matrix": self.matrix.tolist(),
        }


def class_weights_from_metadata(metadata_dir: Path, device: torch.device) -> torch.Tensor | None:
    stats_path = metadata_dir / "dataset_stats.json"
    if not stats_path.is_file():
        return None
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    counts = stats.get("class_pixel_counts")
    if not counts or len(counts) != len(OPENEARTHMAP_CLASSES):
        return None
    frequencies = np.asarray(counts, dtype=np.float64)
    frequencies = frequencies / max(float(frequencies.sum()), 1.0)
    nonzero = frequencies[frequencies > 0]
    median = float(np.median(nonzero)) if len(nonzero) else 1.0
    weights = median / np.clip(frequencies, 1e-9, None)
    weights = np.clip(weights, 0.25, 4.0)
    weights = weights / weights.mean()
    return torch.tensor(weights, dtype=torch.float32, device=device)


def forward_logits(model: nn.Module, images: torch.Tensor, masks: torch.Tensor) -> torch.Tensor:
    outputs = model(pixel_values=images)
    logits = outputs.logits
    if logits.shape[-2:] != masks.shape[-2:]:
        logits = F.interpolate(logits, size=masks.shape[-2:], mode="bilinear", align_corners=False)
    return logits


def run_epoch(
    *,
    model: nn.Module,
    loader: DataLoader,
    device: torch.device,
    ce_loss: nn.Module,
    dice_loss: DiceLoss,
    optimizer: torch.optim.Optimizer | None,
    scheduler,
    scaler,
    grad_accum_steps: int,
    amp_enabled: bool,
    max_grad_norm: float,
) -> dict:
    training = optimizer is not None
    model.train(training)
    confusion = ConfusionMatrix(len(OPENEARTHMAP_CLASSES))
    total_loss = 0.0
    total_ce = 0.0
    total_dice = 0.0
    batches = 0

    if training:
        optimizer.zero_grad(set_to_none=True)

    grad_context = nullcontext if training else torch.no_grad
    with grad_context():
        for batch_index, (images, masks) in enumerate(loader):
            images = images.to(device, non_blocking=True)
            masks = masks.to(device, non_blocking=True)
            with torch.autocast(
                device_type=device.type,
                dtype=torch.float16,
                enabled=amp_enabled,
            ):
                logits = forward_logits(model, images, masks)
                loss_ce = ce_loss(logits, masks)
                loss_dice = dice_loss(logits, masks)
                loss = 0.6 * loss_ce + 0.4 * loss_dice

            if training:
                scaled_loss = loss / grad_accum_steps
                scaler.scale(scaled_loss).backward()
                should_step = (
                    (batch_index + 1) % grad_accum_steps == 0
                    or batch_index + 1 == len(loader)
                )
                if should_step:
                    scaler.unscale_(optimizer)
                    torch.nn.utils.clip_grad_norm_(model.parameters(), max_grad_norm)
                    scaler.step(optimizer)
                    scaler.update()
                    optimizer.zero_grad(set_to_none=True)
                    scheduler.step()

            confusion.update(logits.argmax(dim=1), masks)
            total_loss += float(loss.detach())
            total_ce += float(loss_ce.detach())
            total_dice += float(loss_dice.detach())
            batches += 1

    metrics = confusion.compute()
    metrics.update(
        {
            "loss": total_loss / max(1, batches),
            "ce_loss": total_ce / max(1, batches),
            "dice_loss": total_dice / max(1, batches),
        }
    )
    return metrics


def save_json(path: Path, payload: dict | list) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def copy_metadata(metadata_dir: Path, run_dir: Path) -> Path:
    target = run_dir / "metadata"
    target.mkdir(parents=True, exist_ok=True)
    for filename in (
        "train.csv",
        "val.csv",
        "test.csv",
        "class_to_idx.json",
        "idx_to_class.json",
        "class_names_cn.json",
        "class_colors.json",
        "merged_classes.json",
        "dataset_stats.json",
    ):
        source = metadata_dir / filename
        if source.is_file():
            shutil.copy2(source, target / filename)
    return target


def save_checkpoint(
    path: Path,
    *,
    model: nn.Module,
    optimizer,
    scheduler,
    scaler,
    epoch: int,
    best_miou: float,
    history: list[dict],
) -> None:
    torch.save(
        {
            "epoch": epoch,
            "best_miou": best_miou,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
            "scaler_state_dict": scaler.state_dict(),
            "history": history,
        },
        path,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata-dir", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--data-root", type=Path, default=None)
    parser.add_argument(
        "--model",
        default="nvidia/segformer-b2-finetuned-ade-512-512",
        help="Hugging Face model id or local pretrained model directory",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--run-name", default=None)
    parser.add_argument("--image-size", type=int, default=512)
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--grad-accum-steps", type=int, default=4)
    parser.add_argument("--lr", type=float, default=6e-5)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--warmup-ratio", type=float, default=0.05)
    parser.add_argument("--num-workers", type=int, default=4)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=15)
    parser.add_argument("--max-grad-norm", type=float, default=1.0)
    parser.add_argument("--resume", type=Path, default=None)
    parser.add_argument("--no-amp", action="store_true")
    parser.add_argument("--no-class-weights", action="store_true")
    parser.add_argument(
        "--gradient-checkpointing",
        action="store_true",
        help="Trade extra compute for lower VRAM usage (useful for B3 on 12 GB)",
    )
    parser.add_argument("--max-train-samples", type=int, default=None)
    parser.add_argument("--max-val-samples", type=int, default=None)
    parser.add_argument("--skip-test", action="store_true")
    args = parser.parse_args()

    seed_everything(args.seed)
    device = resolve_device(args.device)
    if device.type == "cuda":
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        torch.backends.cudnn.benchmark = True
    try:
        torch.set_float32_matmul_precision("high")
    except AttributeError:
        pass

    metadata_dir = args.metadata_dir.expanduser().resolve()
    data_root = find_data_root(metadata_dir, args.data_root)
    train_rows = read_manifest(metadata_dir / "train.csv", args.max_train_samples)
    val_rows = read_manifest(metadata_dir / "val.csv", args.max_val_samples)
    test_rows = read_manifest(metadata_dir / "test.csv") if not args.skip_test else []

    train_dataset = OpenEarthMapDataset(train_rows, data_root, args.image_size, training=True)
    val_dataset = OpenEarthMapDataset(val_rows, data_root, args.image_size, training=False)
    test_dataset = (
        OpenEarthMapDataset(test_rows, data_root, args.image_size, training=False)
        if test_rows else None
    )
    pin_memory = device.type == "cuda"
    loader_kwargs = {
        "batch_size": args.batch_size,
        "num_workers": args.num_workers,
        "pin_memory": pin_memory,
        "persistent_workers": args.num_workers > 0,
    }
    train_loader = DataLoader(train_dataset, shuffle=True, drop_last=True, **loader_kwargs)
    val_loader = DataLoader(val_dataset, shuffle=False, **loader_kwargs)
    test_loader = DataLoader(test_dataset, shuffle=False, **loader_kwargs) if test_dataset else None

    from transformers import (
        AutoModelForSemanticSegmentation,
        get_polynomial_decay_schedule_with_warmup,
    )

    id2label = {idx: name for idx, name in enumerate(OPENEARTHMAP_CLASSES)}
    label2id = {name: idx for idx, name in id2label.items()}
    model = AutoModelForSemanticSegmentation.from_pretrained(
        args.model,
        num_labels=len(OPENEARTHMAP_CLASSES),
        id2label=id2label,
        label2id=label2id,
        ignore_mismatched_sizes=True,
    ).to(device)
    if args.gradient_checkpointing:
        model.gradient_checkpointing_enable()

    optimizer = torch.optim.AdamW(
        model.parameters(), lr=args.lr, weight_decay=args.weight_decay
    )
    optimizer_steps_per_epoch = math.ceil(len(train_loader) / args.grad_accum_steps)
    total_steps = max(1, optimizer_steps_per_epoch * args.epochs)
    warmup_steps = int(total_steps * args.warmup_ratio)
    scheduler = get_polynomial_decay_schedule_with_warmup(
        optimizer,
        num_warmup_steps=warmup_steps,
        num_training_steps=total_steps,
        lr_end=args.lr * 0.01,
        power=1.0,
    )
    amp_enabled = device.type == "cuda" and not args.no_amp
    scaler = torch.cuda.amp.GradScaler(enabled=amp_enabled)

    weights = None if args.no_class_weights else class_weights_from_metadata(metadata_dir, device)
    ce_loss = nn.CrossEntropyLoss(
        weight=weights,
        ignore_index=IGNORE_INDEX,
        label_smoothing=0.05,
    )
    dice_loss = DiceLoss(len(OPENEARTHMAP_CLASSES))

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    model_slug = Path(args.model).name.replace("-finetuned-ade-512-512", "")
    run_name = args.run_name or f"{model_slug}_openearthmap_{timestamp}"
    run_dir = args.output_dir.expanduser().resolve() / run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    copy_metadata(metadata_dir, run_dir)

    start_epoch = 0
    best_miou = -1.0
    epochs_without_improvement = 0
    history: list[dict] = []
    if args.resume:
        checkpoint = torch.load(args.resume, map_location=device)
        model.load_state_dict(checkpoint["model_state_dict"])
        optimizer.load_state_dict(checkpoint["optimizer_state_dict"])
        scheduler.load_state_dict(checkpoint["scheduler_state_dict"])
        scaler.load_state_dict(checkpoint.get("scaler_state_dict", {}))
        start_epoch = int(checkpoint["epoch"]) + 1
        best_miou = float(checkpoint.get("best_miou", -1.0))
        history = list(checkpoint.get("history", []))

    experiment = {
        "model_id": "segformer-openearthmap-v2",
        "model_name": f"{model_slug} · OpenEarthMap 真语义分割",
        "model_version": run_name,
        "version": "v2",
        "model_format": "huggingface_pretrained_directory",
        "model_path": "best_model",
        "metadata_dir": "metadata",
        "base_model": args.model,
        "dataset": "OpenEarthMap",
        "dataset_root": str(data_root),
        "num_classes": len(OPENEARTHMAP_CLASSES),
        "classes": OPENEARTHMAP_CLASSES,
        "image_size": args.image_size,
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "grad_accum_steps": args.grad_accum_steps,
        "effective_batch_size": args.batch_size * args.grad_accum_steps,
        "learning_rate": args.lr,
        "device": str(device),
        "seed": args.seed,
        "gradient_checkpointing": args.gradient_checkpointing,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "train_date": datetime.now(timezone.utc).isoformat(),
    }
    save_json(run_dir / "experiment_record.json", experiment)

    print(f"Device: {device}")
    print(f"Data root: {data_root}")
    print(f"Samples: train={len(train_dataset)}, val={len(val_dataset)}, test={len(test_rows)}")
    print(f"Output: {run_dir}")
    if weights is not None:
        print(f"Class weights: {[round(float(v), 3) for v in weights.cpu()]}")

    for epoch in range(start_epoch, args.epochs):
        started = time.time()
        train_metrics = run_epoch(
            model=model,
            loader=train_loader,
            device=device,
            ce_loss=ce_loss,
            dice_loss=dice_loss,
            optimizer=optimizer,
            scheduler=scheduler,
            scaler=scaler,
            grad_accum_steps=args.grad_accum_steps,
            amp_enabled=amp_enabled,
            max_grad_norm=args.max_grad_norm,
        )
        val_metrics = run_epoch(
            model=model,
            loader=val_loader,
            device=device,
            ce_loss=ce_loss,
            dice_loss=dice_loss,
            optimizer=None,
            scheduler=None,
            scaler=scaler,
            grad_accum_steps=1,
            amp_enabled=amp_enabled,
            max_grad_norm=args.max_grad_norm,
        )
        record = {
            "epoch": epoch + 1,
            "seconds": round(time.time() - started, 2),
            "lr": optimizer.param_groups[0]["lr"],
            "train": train_metrics,
            "val": val_metrics,
        }
        history.append(record)
        save_json(run_dir / "history.json", history)

        current_miou = val_metrics["miou"]
        improved = current_miou > best_miou
        if improved:
            best_miou = current_miou
            epochs_without_improvement = 0
            model.save_pretrained(run_dir / "best_model", safe_serialization=True)
            save_json(run_dir / "best_metrics.json", record)
            experiment.update(
                {
                    "best_epoch": epoch + 1,
                    "best_val_iou": best_miou,
                    "best_val_dice": val_metrics["mean_dice"],
                }
            )
            save_json(run_dir / "experiment_record.json", experiment)
        else:
            epochs_without_improvement += 1

        save_checkpoint(
            run_dir / "last_checkpoint.pt",
            model=model,
            optimizer=optimizer,
            scheduler=scheduler,
            scaler=scaler,
            epoch=epoch,
            best_miou=best_miou,
            history=history,
        )
        print(
            f"Epoch {epoch + 1:03d}/{args.epochs} "
            f"train_loss={train_metrics['loss']:.4f} "
            f"train_mIoU={train_metrics['miou']:.4f} "
            f"val_loss={val_metrics['loss']:.4f} "
            f"val_mIoU={val_metrics['miou']:.4f} "
            f"val_Dice={val_metrics['mean_dice']:.4f} "
            f"time={record['seconds']:.1f}s"
        )
        if epochs_without_improvement >= args.patience:
            print(f"Early stopping after {args.patience} epochs without improvement.")
            break

    if test_loader is not None and (run_dir / "best_model").is_dir():
        best_model = AutoModelForSemanticSegmentation.from_pretrained(
            run_dir / "best_model", local_files_only=True
        ).to(device)
        test_metrics = run_epoch(
            model=best_model,
            loader=test_loader,
            device=device,
            ce_loss=ce_loss,
            dice_loss=dice_loss,
            optimizer=None,
            scheduler=None,
            scaler=scaler,
            grad_accum_steps=1,
            amp_enabled=amp_enabled,
            max_grad_norm=args.max_grad_norm,
        )
        save_json(run_dir / "test_metrics.json", test_metrics)
        experiment["test_miou"] = test_metrics["miou"]
        experiment["test_mean_dice"] = test_metrics["mean_dice"]
        save_json(run_dir / "experiment_record.json", experiment)
        print(
            f"Test mIoU={test_metrics['miou']:.4f}, "
            f"Dice={test_metrics['mean_dice']:.4f}"
        )

    print(f"Training complete. Best model: {run_dir / 'best_model'}")


if __name__ == "__main__":
    # Avoid tokenizer parallelism noise inherited from transformers environments.
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    main()
