from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageOps

from app.ai.landcover_classes import (
    LEGACY_MERGED_CLASS_DEFINITIONS,
    RAW_CLASS_TO_MERGED_CLASS,
)
from app.ai.segformer_model import SimpleSegFormer


class SegFormerInference:
    """SegFormer 单图推理器。

    当前版本使用重叠滑窗推理与加权拼接：
    - 将单图划分为多个重叠窗口
    - 对每个窗口做局部预测
    - 将窗口预测结果融合回整图
    - 输出彩色 mask、叠加图与类别统计

    - 旧 UCMerced 权重继续使用块级分类先验；
    - V2 真像素分割权重直接融合多尺度 logits，并关闭旧版块平滑。
    """

    def __init__(
        self,
        model_path: str | Path,
        metadata_dir: str | Path,
        experiment_record_path: str | Path | None = None,
        device: str = "auto",
        image_size: int | None = None,
        use_transformers: bool = True,
        use_tta: bool = False,
        overlay_alpha: float = 0.45,
        region_kmeans_clusters: int = 10,
        region_min_area: int = 1024,
        region_spatial_weight: float = 0.35,
        region_refine_with_full_mask: bool = True,
    ) -> None:
        self.model_path = Path(model_path)
        self.metadata_dir = Path(metadata_dir)
        self.experiment_record_path = (
            Path(experiment_record_path) if experiment_record_path else None
        )
        self.overlay_alpha = float(overlay_alpha)
        self.device = self._resolve_device(device)
        self.experiment_record = self._load_experiment_record()

        configured_metadata = self.experiment_record.get("metadata_dir")
        if configured_metadata:
            configured_path = Path(configured_metadata)
            if not configured_path.is_absolute():
                record_base = (
                    self.experiment_record_path.parent
                    if self.experiment_record_path
                    else self.model_path.parent
                )
                configured_path = record_base / configured_path
            if configured_path.is_dir():
                self.metadata_dir = configured_path

        self.idx_to_class = self._load_json(self.metadata_dir / "idx_to_class.json")
        self.class_names_cn = self._load_json(self.metadata_dir / "class_names_cn.json")
        self.class_colors = self._load_json(self.metadata_dir / "class_colors.json")
        merged_definitions = LEGACY_MERGED_CLASS_DEFINITIONS
        merged_path = self.metadata_dir / "merged_classes.json"
        if merged_path.is_file():
            loaded_merged = self._load_json(merged_path)
            if isinstance(loaded_merged, list) and loaded_merged:
                merged_definitions = loaded_merged

        self.merged_classes = {item["name"]: item for item in merged_definitions}
        self.merged_idx_to_name = {
            item["id"]: item["name"] for item in merged_definitions
        }
        self.merged_name_to_idx = {
            item["name"]: item["id"] for item in merged_definitions
        }
        self.raw_class_to_merged = {
            member: item["name"]
            for item in merged_definitions
            for member in item.get("members", [])
        } or RAW_CLASS_TO_MERGED_CLASS

        self.num_classes = int(
            self.experiment_record.get("num_classes", len(self.idx_to_class))
        )
        self.image_size = int(self.experiment_record.get("image_size", image_size or 256))
        self.use_transformers = use_transformers
        self.use_tta = bool(use_tta)
        self.model_format = self.experiment_record.get("model_format", "legacy_state_dict")
        self.is_true_segmentation_model = self.model_path.is_dir() or self.model_format.startswith(
            "huggingface"
        )

        # 为兼容现有配置保留这些参数，但实际将其映射到更稳定的滑窗策略上
        self.region_kmeans_clusters = max(2, int(region_kmeans_clusters))
        self.region_min_area = max(64, int(region_min_area))
        self.region_spatial_weight = max(0.0, float(region_spatial_weight))
        self.region_refine_with_full_mask = bool(region_refine_with_full_mask) and not (
            self.is_true_segmentation_model
        )

        self.model = self._load_model()
        self.mean = torch.tensor([0.485, 0.456, 0.406], dtype=torch.float32).view(1, 3, 1, 1)
        self.std = torch.tensor([0.229, 0.224, 0.225], dtype=torch.float32).view(1, 3, 1, 1)

    def _resolve_device(self, device: str) -> torch.device:
        """解析推理设备配置，支持 auto/cpu/cuda 等写法。"""
        normalized = (device or "auto").strip().lower()
        if normalized == "auto":
            if torch.cuda.is_available():
                return torch.device("cuda")
            if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                return torch.device("mps")
            return torch.device("cpu")
        return torch.device(normalized)

    def _load_json(self, path: Path) -> Any:
        """读取 metadata JSON 文件，不存在时直接报错。"""
        if not path.exists():
            raise FileNotFoundError(f"Metadata file not found: {path}")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _load_experiment_record(self) -> dict[str, Any]:
        """加载实验记录，用于恢复训练时的类别数、输入尺寸和版本信息。"""
        if self.experiment_record_path and self.experiment_record_path.exists():
            with open(self.experiment_record_path, "r", encoding="utf-8") as f:
                return json.load(f)

        fallback_path = self.model_path.parent / "experiment_record.json"
        if fallback_path.exists():
            with open(fallback_path, "r", encoding="utf-8") as f:
                return json.load(f)

        return {}

    def _load_model(self):
        """加载权重文件并构造推理态 SegFormer 模型。"""
        if not self.model_path.exists():
            raise FileNotFoundError(f"SegFormer model file not found: {self.model_path}")

        if self.model_path.is_dir():
            from transformers import AutoModelForSemanticSegmentation

            model = AutoModelForSemanticSegmentation.from_pretrained(
                self.model_path,
                local_files_only=True,
            )
            model = model.to(self.device)
            model.eval()
            return model

        model = SimpleSegFormer(
            num_classes=self.num_classes,
            use_transformers=self.use_transformers,
        )
        state_dict = torch.load(self.model_path, map_location=self.device)
        model.load_state_dict(state_dict, strict=True)
        model = model.to(self.device)
        model.eval()
        return model

    def _open_rgb_image(self, image_path: Path) -> Image.Image:
        """读取普通图片或多波段/高位深 GeoTIFF，并统一转换为 8 位 RGB。"""
        if image_path.suffix.lower() not in {".tif", ".tiff"}:
            with Image.open(image_path) as source:
                image = ImageOps.exif_transpose(source)
                # 遥感导出的 PNG 可能是 16 位灰度。直接 convert("RGB") 会把
                # 有效像素压成近黑色，因此先按有效动态范围拉伸到 8 位。
                if image.mode in {"I", "I;16", "I;16B", "I;16L", "F"}:
                    data = np.asarray(image, dtype=np.float32)
                    finite = data[np.isfinite(data)]
                    output = np.zeros(data.shape, dtype=np.uint8)
                    if finite.size:
                        low, high = np.percentile(finite, [2, 98])
                        if high <= low:
                            low, high = float(finite.min()), float(finite.max())
                        if high > low:
                            output = np.clip((data - low) * 255.0 / (high - low), 0, 255).astype(np.uint8)
                        elif high > 0:
                            output.fill(255)
                    return Image.fromarray(output, mode="L").convert("RGB")
                return image.convert("RGB").copy()
        try:
            import rasterio

            with rasterio.open(image_path) as src:
                indexes = list(range(1, min(src.count, 3) + 1))
                data = src.read(indexes).astype(np.float32)
            if data.shape[0] == 1:
                data = np.repeat(data, 3, axis=0)
            elif data.shape[0] == 2:
                data = np.concatenate([data, data[1:2]], axis=0)
            output = np.zeros_like(data[:3], dtype=np.uint8)
            for band_index, band in enumerate(data[:3]):
                finite = band[np.isfinite(band)]
                if finite.size == 0:
                    continue
                low, high = np.percentile(finite, [2, 98])
                if high <= low:
                    low, high = float(finite.min()), float(finite.max())
                if high > low:
                    output[band_index] = np.clip((band - low) * 255.0 / (high - low), 0, 255)
            return Image.fromarray(np.transpose(output, (1, 2, 0)), mode="RGB")
        except Exception:
            return Image.open(image_path).convert("RGB")

    def _hex_to_rgb(self, value: str) -> tuple[int, int, int]:
        """将十六进制颜色值转换为 RGB 元组。"""
        value = value.lstrip("#")
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))

    def _preprocess_image(self, image: Image.Image) -> torch.Tensor:
        """将输入图像缩放、归一化并转为模型所需张量格式。"""
        resized = image.resize((self.image_size, self.image_size), Image.BILINEAR)
        image_array = np.asarray(resized, dtype=np.float32) / 255.0
        image_tensor = torch.from_numpy(image_array).permute(2, 0, 1).unsqueeze(0)
        image_tensor = (image_tensor - self.mean) / self.std
        return image_tensor.to(self.device)

    def _aggregate_prediction(self, prediction: np.ndarray) -> np.ndarray:
        """将原始细粒度类别预测归并为前端展示使用的大类标签图。"""
        merged_prediction = np.zeros_like(prediction, dtype=np.uint8)

        for class_idx in np.unique(prediction):
            raw_class_name = self.idx_to_class.get(str(int(class_idx)), f"class_{class_idx}")
            merged_class_name = self.raw_class_to_merged.get(raw_class_name)
            if merged_class_name is None:
                merged_class_name = "other_bareland"
                if merged_class_name not in self.merged_name_to_idx:
                    raise KeyError(f"未配置原始类别到归并类别的映射: {raw_class_name}")

            merged_class_idx = self.merged_name_to_idx[merged_class_name]
            merged_prediction[prediction == class_idx] = merged_class_idx

        return merged_prediction

    def _build_color_mask(self, prediction: np.ndarray) -> np.ndarray:
        """根据类别颜色表构造彩色分割 mask。"""
        height, width = prediction.shape
        color_mask = np.zeros((height, width, 3), dtype=np.uint8)

        for class_idx in np.unique(prediction):
            class_name = self.merged_idx_to_name.get(int(class_idx), f"class_{class_idx}")
            color_hex = self.merged_classes.get(class_name, {}).get("color", "#808080")
            color_mask[prediction == class_idx] = self._hex_to_rgb(color_hex)

        return color_mask

    def _overlay_image(
        self,
        original_image: Image.Image,
        color_mask: np.ndarray,
        prediction: np.ndarray,
    ) -> Image.Image:
        """生成兼顾原图细节和地类边界的判读图。

        连续地类本来就会形成大面积区域。使用高透明度整面覆盖会让它看起来像
        一块粗糙的 Mask，因此填色保持轻量，仅在类别交界处使用高对比颜色。
        """
        original_rgb = np.asarray(original_image.convert("RGB"), dtype=np.float32)
        color_rgb = color_mask.astype(np.float32)
        fill_alpha = min(max(self.overlay_alpha * 0.38, 0.10), 0.18)
        overlay = (
            (1.0 - fill_alpha) * original_rgb
            + fill_alpha * color_rgb
        ).clip(0, 255).astype(np.uint8)

        boundary = np.zeros(prediction.shape, dtype=bool)
        boundary[1:, :] |= prediction[1:, :] != prediction[:-1, :]
        boundary[:-1, :] |= prediction[:-1, :] != prediction[1:, :]
        boundary[:, 1:] |= prediction[:, 1:] != prediction[:, :-1]
        boundary[:, :-1] |= prediction[:, :-1] != prediction[:, 1:]
        if min(prediction.shape) >= 512:
            boundary = cv2.dilate(boundary.astype(np.uint8), np.ones((2, 2), np.uint8)).astype(bool)
        overlay[boundary] = (
            color_rgb[boundary] * 0.85 + original_rgb[boundary] * 0.15
        ).clip(0, 255).astype(np.uint8)
        return Image.fromarray(overlay)

    def _build_class_stats(self, prediction: np.ndarray) -> list[dict[str, Any]]:
        """统计各归并类别的像素数量、占比与展示颜色。"""
        total_pixels = int(prediction.size)
        stats: list[dict[str, Any]] = []

        unique_classes, counts = np.unique(prediction, return_counts=True)
        for class_idx, count in zip(unique_classes.tolist(), counts.tolist()):
            class_name = self.merged_idx_to_name.get(int(class_idx), f"class_{class_idx}")
            merged_info = self.merged_classes.get(class_name, {})
            stats.append(
                {
                    "class_id": int(class_idx),
                    "class_name": class_name,
                    "class_name_cn": merged_info.get("name_cn", class_name),
                    "pixel_count": int(count),
                    "ratio": round(float(count / total_pixels), 6) if total_pixels else 0.0,
                    "color": merged_info.get("color", "#808080"),
                }
            )

        stats.sort(key=lambda item: item["pixel_count"], reverse=True)
        return stats

    @torch.no_grad()
    def _predict_logits(self, image: Image.Image) -> torch.Tensor:
        """对单张图像执行前向推理，并恢复到原图尺寸的 logits。"""
        original_width, original_height = image.size
        input_tensor = self._preprocess_image(image)
        if self.model_path.is_dir():
            outputs = self.model(pixel_values=input_tensor)
            logits = outputs.logits
            if self.use_tta and self.is_true_segmentation_model:
                flipped_input = torch.flip(input_tensor, dims=[3])
                flipped_outputs = self.model(pixel_values=flipped_input)
                flipped_logits = torch.flip(flipped_outputs.logits, dims=[3])
                logits = (logits + flipped_logits) * 0.5
        else:
            logits = self.model(input_tensor)
        logits = F.interpolate(
            logits,
            size=(original_height, original_width),
            mode="bilinear",
            align_corners=True,
        )
        return logits.squeeze(0).detach().cpu()

    @torch.no_grad()
    def _predict_label_map(self, image: Image.Image) -> np.ndarray:
        """将 logits 转为离散类别标签图。"""
        logits = self._predict_logits(image)
        return logits.argmax(dim=0).numpy().astype(np.uint8)

    def _compute_window_geometry(self, width: int, height: int) -> tuple[int, int]:
        """根据原图尺寸计算滑窗大小与步长。"""
        base_window = max(self.image_size, min(width, height) // 3)
        window_size = max(128, min(base_window, min(width, height)))
        stride = max(64, window_size // 2)
        return window_size, stride

    def _generate_positions(self, full_size: int, window_size: int, stride: int) -> list[int]:
        """生成滑窗起始位置，确保边缘区域也被完整覆盖。"""
        if full_size <= window_size:
            return [0]

        positions = list(range(0, max(1, full_size - window_size + 1), stride))
        last_start = full_size - window_size
        if positions[-1] != last_start:
            positions.append(last_start)
        return positions

    def _window_weight(self, height: int, width: int) -> np.ndarray:
        """构造窗口融合权重，降低窗口边缘预测的不稳定性。"""
        yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
        yy = (yy + 0.5) / max(height, 1)
        xx = (xx + 0.5) / max(width, 1)

        dist_x = np.minimum(xx, 1.0 - xx)
        dist_y = np.minimum(yy, 1.0 - yy)
        weight = np.minimum(dist_x, dist_y)

        weight = weight / max(weight.max(), 1e-6)
        weight = 0.25 + 0.75 * weight
        return weight.astype(np.float32)

    def _sliding_window_prediction(self, original_image: Image.Image) -> np.ndarray:
        """执行滑窗推理与加权融合，返回模型原始细粒度类别。"""
        width, height = original_image.size
        coarse_logits = self._predict_logits(original_image)
        coarse_prediction = coarse_logits.argmax(dim=0).numpy().astype(np.uint8)

        window_size, stride = self._compute_window_geometry(width, height)
        x_positions = self._generate_positions(width, window_size, stride)
        y_positions = self._generate_positions(height, window_size, stride)

        score_map = np.zeros((self.num_classes, height, width), dtype=np.float32)

        # 真像素分割模型直接融合整图 logits；旧场景级模型仍使用离散先验，
        # 以保留历史权重原有的行为。
        if self.is_true_segmentation_model:
            score_map += coarse_logits.numpy() * 0.25
        else:
            coarse_one_hot = np.eye(self.num_classes, dtype=np.float32)[coarse_prediction]
            coarse_one_hot = np.transpose(coarse_one_hot, (2, 0, 1))
            score_map += coarse_one_hot * 0.35

        for top in y_positions:
            for left in x_positions:
                right = min(left + window_size, width)
                bottom = min(top + window_size, height)

                patch = original_image.crop((left, top, right, bottom))
                patch_logits = self._predict_logits(patch).numpy()

                patch_h = bottom - top
                patch_w = right - left
                weight = self._window_weight(patch_h, patch_w)[None, :, :]

                score_map[:, top:bottom, left:right] += patch_logits * weight

        prediction = score_map.argmax(axis=0).astype(np.uint8)

        if self.region_refine_with_full_mask:
            prediction = self._refine_with_neighborhood(prediction, coarse_prediction)

        return prediction

    def _refine_with_neighborhood(
        self,
        prediction: np.ndarray,
        coarse_prediction: np.ndarray,
    ) -> np.ndarray:
        """基于局部块一致性做轻量后处理，抑制噪声区域。"""
        height, width = prediction.shape
        refined = prediction.copy()

        block_size = max(16, self.image_size // 8)
        for top in range(0, height, block_size):
            for left in range(0, width, block_size):
                bottom = min(top + block_size, height)
                right = min(left + block_size, width)

                block_pred = refined[top:bottom, left:right]
                unique_pred, counts_pred = np.unique(block_pred, return_counts=True)
                dominant_pred = int(unique_pred[np.argmax(counts_pred)])
                dominant_ratio = float(np.max(counts_pred)) / float(block_pred.size)

                if dominant_ratio < 0.5:
                    block_coarse = coarse_prediction[top:bottom, left:right]
                    unique_coarse, counts_coarse = np.unique(block_coarse, return_counts=True)
                    dominant_coarse = int(unique_coarse[np.argmax(counts_coarse)])
                    refined[top:bottom, left:right] = dominant_coarse
                elif dominant_ratio > 0.9:
                    refined[top:bottom, left:right] = dominant_pred

        return refined

    def _build_prediction_result(
        self,
        original_image: Image.Image,
        prediction: np.ndarray,
        raw_prediction: np.ndarray | None = None,
    ) -> dict[str, Any]:
        """将标签图整理为 overlay、mask、统计信息等完整结果对象。"""
        color_mask = self._build_color_mask(prediction)
        overlay_image = self._overlay_image(original_image, color_mask, prediction)
        class_stats = self._build_class_stats(prediction)
        top_class = class_stats[0] if class_stats else None

        return {
            "original_image": original_image,
            "prediction": prediction,
            "raw_prediction": raw_prediction if raw_prediction is not None else prediction,
            "overlay_image": overlay_image,
            "mask_image": Image.fromarray(color_mask),
            "class_stats": class_stats,
            "top_class": top_class,
            "num_classes": len(self.merged_idx_to_name),
            "image_size": self.image_size,
            "device": str(self.device),
            "model_version": self.experiment_record.get("model_version", self.model_path.stem),
        }

    @torch.no_grad()
    def predict(self, image_path: str | Path) -> dict[str, Any]:
        """执行单张影像推理，并返回可直接用于服务层封装的结果。"""
        image_path = Path(image_path)
        if not image_path.exists():
            raise FileNotFoundError(f"Input image not found: {image_path}")

        original_image = self._open_rgb_image(image_path)
        raw_prediction = self._sliding_window_prediction(original_image)
        final_prediction = self._aggregate_prediction(raw_prediction)
        return self._build_prediction_result(original_image, final_prediction, raw_prediction)
