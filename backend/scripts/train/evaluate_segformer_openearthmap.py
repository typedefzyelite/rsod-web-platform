#!/usr/bin/env python3
"""Evaluate a trained OpenEarthMap SegFormer and export visual comparisons."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw
from torch import nn
from torch.utils.data import DataLoader

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.ai.landcover_classes import (
    OPENEARTHMAP_CLASSES,
    OPENEARTHMAP_CLASS_COLORS,
)
from scripts.train.train_segformer_openearthmap import (
    IMAGE_MEAN,
    IMAGE_STD,
    DiceLoss,
    OpenEarthMapDataset,
    find_data_root,
    read_manifest,
    resolve_device,
    run_epoch,
)


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))


def colorize(mask: np.ndarray) -> Image.Image:
    output = np.zeros((*mask.shape, 3), dtype=np.uint8)
    for class_id, name in enumerate(OPENEARTHMAP_CLASSES):
        output[mask == class_id] = hex_to_rgb(OPENEARTHMAP_CLASS_COLORS[name])
    return Image.fromarray(output)


def denormalize(image_tensor: torch.Tensor) -> Image.Image:
    image = image_tensor.cpu() * IMAGE_STD[:, None, None] + IMAGE_MEAN[:, None, None]
    image = image.clamp(0, 1).permute(1, 2, 0).numpy()
    return Image.fromarray((image * 255).astype(np.uint8))


@torch.no_grad()
def export_visuals(
    model: nn.Module,
    dataset: OpenEarthMapDataset,
    device: torch.device,
    output_dir: Path,
    count: int,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for index in range(min(count, len(dataset))):
        image_tensor, mask_tensor = dataset[index]
        outputs = model(pixel_values=image_tensor.unsqueeze(0).to(device))
        logits = F.interpolate(
            outputs.logits,
            size=mask_tensor.shape,
            mode="bilinear",
            align_corners=False,
        )
        prediction = logits.argmax(dim=1).squeeze(0).cpu().numpy()

        image = denormalize(image_tensor)
        ground_truth = colorize(mask_tensor.numpy())
        predicted = colorize(prediction)
        width, height = image.size
        title_height = 32
        canvas = Image.new("RGB", (width * 3, height + title_height), "white")
        canvas.paste(image, (0, title_height))
        canvas.paste(ground_truth, (width, title_height))
        canvas.paste(predicted, (width * 2, title_height))
        draw = ImageDraw.Draw(canvas)
        draw.text((8, 8), "RGB image", fill="black")
        draw.text((width + 8, 8), "Ground truth", fill="black")
        draw.text((width * 2 + 8, 8), "Prediction", fill="black")
        canvas.save(output_dir / f"sample_{index:03d}.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--metadata-dir", type=Path, default=None)
    parser.add_argument("--data-root", type=Path, default=None)
    parser.add_argument("--split", choices=("train", "val", "test"), default="test")
    parser.add_argument("--image-size", type=int, default=None)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--num-workers", type=int, default=4)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--visual-samples", type=int, default=20)
    args = parser.parse_args()

    run_dir = args.run_dir.expanduser().resolve()
    model_dir = run_dir / "best_model"
    if not (model_dir / "config.json").is_file():
        raise FileNotFoundError(f"V2 model directory not found: {model_dir}")

    experiment_path = run_dir / "experiment_record.json"
    experiment = (
        json.loads(experiment_path.read_text(encoding="utf-8"))
        if experiment_path.is_file()
        else {}
    )
    image_size = args.image_size or int(experiment.get("image_size", 512))
    metadata_dir = (
        args.metadata_dir.expanduser().resolve()
        if args.metadata_dir
        else run_dir / "metadata"
    )
    data_root = find_data_root(metadata_dir, args.data_root)
    rows = read_manifest(metadata_dir / f"{args.split}.csv")
    dataset = OpenEarthMapDataset(rows, data_root, image_size, training=False)
    loader = DataLoader(
        dataset,
        batch_size=args.batch_size,
        shuffle=False,
        num_workers=args.num_workers,
        pin_memory=torch.cuda.is_available(),
        persistent_workers=args.num_workers > 0,
    )

    from transformers import AutoModelForSemanticSegmentation

    device = resolve_device(args.device)
    model = AutoModelForSemanticSegmentation.from_pretrained(
        model_dir, local_files_only=True
    ).to(device)
    ce_loss = nn.CrossEntropyLoss(ignore_index=255)
    dice_loss = DiceLoss(len(OPENEARTHMAP_CLASSES))
    scaler = torch.cuda.amp.GradScaler(enabled=False)
    metrics = run_epoch(
        model=model,
        loader=loader,
        device=device,
        ce_loss=ce_loss,
        dice_loss=dice_loss,
        optimizer=None,
        scheduler=None,
        scaler=scaler,
        grad_accum_steps=1,
        amp_enabled=device.type == "cuda",
        max_grad_norm=1.0,
    )

    output_dir = run_dir / f"evaluation_{args.split}"
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    export_visuals(model, dataset, device, output_dir / "visuals", args.visual_samples)
    print(f"{args.split} mIoU={metrics['miou']:.4f}")
    print(f"{args.split} Dice={metrics['mean_dice']:.4f}")
    print(f"Results: {output_dir}")


if __name__ == "__main__":
    main()
