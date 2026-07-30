"""Deterministic quality and landscape diagnostics for one segmentation result."""

from __future__ import annotations

from typing import Any

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover - production images include OpenCV.
    cv2 = None


def _component_areas(mask: np.ndarray) -> list[int]:
    binary = np.asarray(mask, dtype=np.uint8)
    if cv2 is not None:
        count, _, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
        return [int(value) for value in stats[1:count, cv2.CC_STAT_AREA]]

    # Small dependency-free fallback for diagnostics tests and minimal installations.
    height, width = binary.shape
    visited = np.zeros_like(binary, dtype=bool)
    areas: list[int] = []
    for row in range(height):
        for column in range(width):
            if not binary[row, column] or visited[row, column]:
                continue
            stack = [(row, column)]
            visited[row, column] = True
            area = 0
            while stack:
                current_row, current_column = stack.pop()
                area += 1
                for next_row in range(max(0, current_row - 1), min(height, current_row + 2)):
                    for next_column in range(max(0, current_column - 1), min(width, current_column + 2)):
                        if binary[next_row, next_column] and not visited[next_row, next_column]:
                            visited[next_row, next_column] = True
                            stack.append((next_row, next_column))
            areas.append(area)
    return areas


def image_quality_metrics(image: Any) -> dict[str, Any]:
    rgb = np.asarray(image.convert("RGB") if hasattr(image, "convert") else image, dtype=np.uint8)
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        raise ValueError("影像质量诊断需要 RGB 影像")
    rgb = rgb[:, :, :3]
    gray = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    brightness = float(gray.mean() / 255.0)
    contrast = float(gray.std() / 255.0)
    dark_ratio = float(np.mean(gray <= 12))
    bright_ratio = float(np.mean(gray >= 243))
    p05, p95 = np.percentile(gray, [5, 95])
    dynamic_range = float((p95 - p05) / 255.0)
    horizontal = np.diff(gray, axis=1)
    vertical = np.diff(gray, axis=0)
    horizontal_energy = float(np.mean(horizontal * horizontal)) if horizontal.size else 0.0
    vertical_energy = float(np.mean(vertical * vertical)) if vertical.size else 0.0
    edge_energy = (horizontal_energy + vertical_energy) / (255.0 ** 2)

    issues: list[dict[str, str]] = []
    if dark_ratio >= 0.35 or brightness < 0.16:
        issues.append({"code": "too_dark", "severity": "warning", "message": "暗部占比较高，阴影可能干扰地类判读"})
    if bright_ratio >= 0.25 or brightness > 0.88:
        issues.append({"code": "too_bright", "severity": "warning", "message": "高亮饱和区域较多，可能存在过曝或无效背景"})
    if dynamic_range < 0.12:
        issues.append({"code": "low_dynamic_range", "severity": "warning", "message": "影像动态范围偏低，地物纹理区分度有限"})
    if edge_energy < 0.00035:
        issues.append({"code": "low_sharpness", "severity": "warning", "message": "影像边缘能量偏低，可能存在模糊或分辨率不足"})

    return {
        "status": "warning" if issues else "good",
        "brightness": round(brightness, 4),
        "contrast": round(contrast, 4),
        "dark_pixel_ratio": round(dark_ratio, 4),
        "bright_pixel_ratio": round(bright_ratio, 4),
        "dynamic_range": round(dynamic_range, 4),
        "edge_energy": round(edge_energy, 6),
        "issues": issues,
    }


def landscape_structure_metrics(prediction: np.ndarray, class_stats: list[dict[str, Any]]) -> dict[str, Any]:
    labels = np.asarray(prediction)
    if labels.ndim != 2 or labels.size == 0:
        raise ValueError("空间结构诊断需要二维分类标签图")
    height, width = labels.shape
    total_pixels = int(labels.size)
    minimum_patch_pixels = max(4, int(total_pixels * 0.00001))
    stat_by_id = {int(item["class_id"]): item for item in class_stats}
    class_structures: list[dict[str, Any]] = []
    total_patch_count = 0

    unique_labels, counts = np.unique(labels, return_counts=True)
    ratios = counts.astype(np.float64) / total_pixels
    entropy = float(-np.sum(ratios * np.log(ratios + 1e-12)))
    normalized_diversity = entropy / np.log(max(2, len(ratios))) if len(ratios) > 1 else 0.0

    for class_id, class_pixels in zip(unique_labels.tolist(), counts.tolist()):
        areas = [area for area in _component_areas(labels == class_id) if area >= minimum_patch_pixels]
        patch_count = len(areas)
        total_patch_count += patch_count
        info = stat_by_id.get(int(class_id), {})
        class_structures.append({
            "class_id": int(class_id),
            "class_name": info.get("class_name", f"class_{class_id}"),
            "class_name_cn": info.get("class_name_cn", info.get("class_name", f"类别 {class_id}")),
            "pixel_count": int(class_pixels),
            "patch_count": patch_count,
            "largest_patch_ratio": round(max(areas, default=0) / max(1, class_pixels), 4),
        })

    horizontal_boundaries = int(np.count_nonzero(labels[:, 1:] != labels[:, :-1]))
    vertical_boundaries = int(np.count_nonzero(labels[1:, :] != labels[:-1, :]))
    possible_boundaries = height * max(0, width - 1) + max(0, height - 1) * width
    boundary_density = (horizontal_boundaries + vertical_boundaries) / max(1, possible_boundaries)
    fragmentation = total_patch_count / max(total_pixels / 1_000_000, 0.01)
    dominant_ratio = float(max(ratios, default=0.0))

    issues: list[dict[str, str]] = []
    if dominant_ratio >= 0.85:
        issues.append({"code": "dominant_class", "severity": "warning", "message": "单一地类占比超过 85%，建议核对场景适配性与影像质量"})
    if boundary_density >= 0.18 or fragmentation >= 450:
        issues.append({"code": "high_fragmentation", "severity": "warning", "message": "分类边界较破碎，可能存在噪声、混合像元或尺度不匹配"})

    class_structures.sort(key=lambda item: item["pixel_count"], reverse=True)
    return {
        "width": int(width),
        "height": int(height),
        "total_pixels": total_pixels,
        "class_count": len(unique_labels),
        "patch_count": total_patch_count,
        "minimum_patch_pixels": minimum_patch_pixels,
        "dominant_class_ratio": round(dominant_ratio, 4),
        "landscape_diversity": round(normalized_diversity, 4),
        "boundary_density": round(float(boundary_density), 4),
        "patches_per_megapixel": round(float(fragmentation), 2),
        "class_structures": class_structures,
        "issues": issues,
    }


def build_single_image_diagnostics(image: Any, prediction: np.ndarray, class_stats: list[dict[str, Any]]) -> dict[str, Any]:
    quality = image_quality_metrics(image)
    landscape = landscape_structure_metrics(prediction, class_stats)
    findings = [*quality["issues"], *landscape["issues"]]
    if not findings:
        findings.append({"code": "checks_passed", "severity": "info", "message": "未发现明显影像质量或空间结构异常"})
    return {
        "version": 1,
        "quality": quality,
        "landscape": landscape,
        "findings": findings,
    }
