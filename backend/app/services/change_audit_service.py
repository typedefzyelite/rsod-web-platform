from __future__ import annotations

import csv
import io
import json
import logging
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.db.models import AnalysisReviewEvent, AuditProject, ChangeAnalysis, ChangeAnalysisJob, PatchCorrection
from app.services.detection_service import detection_service
from app.storage.factory import get_storage_client
from app.storage.path_builder import PathBuilder
from app.utils.image_preview import ensure_browser_image_url, is_tiff_object, preview_object_key

logger = logging.getLogger(__name__)

CLASS_INFO = {
    0: ("other_bareland", "其他与裸地", "#D2B48C"),
    1: ("built_up", "人工建成区", "#8B5E3C"),
    2: ("transportation", "交通路网", "#6B7280"),
    3: ("agriculture", "农业与耕地", "#EAB308"),
    4: ("vegetation", "自然植被", "#228B22"),
    5: ("water_and_tidal_flat", "水域与滩涂", "#3B82F6"),
}

RAW_CLASS_INFO = {
    0: ("background", "其他/未标注"),
    1: ("bareland", "裸地"),
    2: ("rangeland", "草地/低矮植被"),
    3: ("developed_space", "人工地表"),
    4: ("road", "道路"),
    5: ("tree", "乔木/林地"),
    6: ("water", "水域"),
    7: ("agriculture", "农业用地"),
    8: ("building", "建筑物"),
}


def _build_visual_change_evidence(before: Image.Image, after: Image.Image) -> tuple[np.ndarray, Image.Image, dict[str, Any]]:
    """计算对整体亮度偏移较稳健的视觉差异证据，不把它直接等同于用地变化。"""
    before_array = np.asarray(before.convert("RGB"), dtype=np.float32)
    after_array = np.asarray(after.convert("RGB"), dtype=np.float32)
    delta = after_array - before_array
    # 消除整景统一色调/亮度偏移，降低不同成像日期造成的伪变化。
    global_shift = np.median(delta.reshape(-1, 3), axis=0)
    corrected = np.abs(delta - global_shift)
    score = corrected.mean(axis=2)
    score = cv2.GaussianBlur(score, (5, 5), 0)
    median = float(np.median(score))
    mad = float(np.median(np.abs(score - median)))
    threshold = max(18.0, median + 4.0 * 1.4826 * mad)
    mask = (score >= threshold).astype(np.uint8)
    kernel = np.ones((3, 3), dtype=np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    normalized = np.clip(score * 255.0 / max(float(np.percentile(score, 99)), 1.0), 0, 255).astype(np.uint8)
    heatmap_bgr = cv2.applyColorMap(normalized, cv2.COLORMAP_TURBO)
    heatmap_rgb = cv2.cvtColor(heatmap_bgr, cv2.COLOR_BGR2RGB)
    base = np.asarray(after.convert("RGB"), dtype=np.float32)
    blended = (base * 0.55 + heatmap_rgb.astype(np.float32) * 0.45).clip(0, 255).astype(np.uint8)
    # 没达到阈值的区域降低彩色干扰，便于把注意力集中到疑似扰动。
    blended[mask == 0] = (base[mask == 0] * 0.82).clip(0, 255).astype(np.uint8)
    changed_pixels = int(mask.sum())
    total_pixels = int(mask.size)
    metrics = {
        "visual_change_pixels": changed_pixels,
        "visual_change_ratio": round(changed_pixels / total_pixels, 6) if total_pixels else 0.0,
        "visual_difference_threshold": round(threshold, 3),
        "visual_difference_mean": round(float(score.mean()), 3),
        "global_rgb_shift": [round(float(value), 3) for value in global_shift.tolist()],
    }
    return mask, Image.fromarray(blended), metrics


def _fine_register_translation(before: Image.Image, after: Image.Image) -> tuple[Image.Image, dict[str, Any]]:
    """估计并保守校正亚像素平移，同时返回可审计的配准质量指标。

    这里不使用会扭曲地物形状的自由形变。只有相位相关响应达到门槛、位移
    不超过影像短边 5% 时才应用平移；否则保留原图并明确记录原因。
    """
    before_rgb = np.asarray(before.convert("RGB"), dtype=np.uint8)
    after_rgb = np.asarray(after.convert("RGB"), dtype=np.uint8)
    height, width = before_rgb.shape[:2]
    scale = min(1.0, 1024.0 / max(width, height))
    sample_size = (max(32, int(round(width * scale))), max(32, int(round(height * scale))))

    def registration_channel(value: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(value, cv2.COLOR_RGB2GRAY)
        if scale < 1:
            gray = cv2.resize(gray, sample_size, interpolation=cv2.INTER_AREA)
        gray = cv2.GaussianBlur(gray, (5, 5), 0).astype(np.float32)
        # 梯度比原始亮度更能抵抗成像日期造成的整体色调差异。
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        return cv2.magnitude(gx, gy)

    reference = registration_channel(before_rgb)
    moving = registration_channel(after_rgb)
    window = cv2.createHanningWindow((reference.shape[1], reference.shape[0]), cv2.CV_32F)
    (sample_dx, sample_dy), response = cv2.phaseCorrelate(reference, moving, window)
    dx = float(sample_dx / scale)
    dy = float(sample_dy / scale)
    magnitude = float((dx * dx + dy * dy) ** 0.5)
    max_shift = max(2.0, min(width, height) * 0.05)
    applied = bool(response >= 0.12 and 0.35 <= magnitude <= max_shift)

    before_gray = cv2.cvtColor(before_rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    after_gray = cv2.cvtColor(after_rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    before_mae = float(np.mean(np.abs(before_gray - after_gray)))
    if applied:
        matrix = np.float32([[1, 0, -dx], [0, 1, -dy]])
        registered = cv2.warpAffine(
            after_rgb, matrix, (width, height), flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REFLECT,
        )
    else:
        registered = after_rgb
    registered_gray = cv2.cvtColor(registered, cv2.COLOR_RGB2GRAY).astype(np.float32)
    after_mae = float(np.mean(np.abs(before_gray - registered_gray)))
    improvement = max(0.0, before_mae - after_mae)
    quality = max(0.0, min(1.0, float(response) * (1.0 + min(improvement / 20.0, 0.5))))
    if magnitude < 0.35:
        reason = "估计位移低于校正阈值"
    elif response < 0.12:
        reason = "影像纹理相关性不足，未自动移动"
    elif magnitude > max_shift:
        reason = "估计位移过大，疑似非同区域或变化过强，未自动移动"
    else:
        reason = "通过保守平移完成精配准"
    return Image.fromarray(registered), {
        "method": "phase_correlation_translation",
        "applied": applied,
        "estimated_shift_pixels": [round(dx, 4), round(dy, 4)],
        "shift_magnitude_pixels": round(magnitude, 4),
        "response": round(float(response), 6),
        "quality_score": round(quality, 6),
        "grayscale_mae_before": round(before_mae, 4),
        "grayscale_mae_after": round(after_mae, 4),
        "reason": reason,
    }


def _build_change_matrix(before: np.ndarray, after: np.ndarray, class_info: dict[int, tuple], pixel_area: float) -> list[dict[str, Any]]:
    matrix: list[dict[str, Any]] = []
    for from_id, from_info in class_info.items():
        for to_id, to_info in class_info.items():
            count = int(np.count_nonzero((before == from_id) & (after == to_id)))
            if count:
                matrix.append({
                    "from_id": from_id,
                    "from_name": from_info[0],
                    "from_name_cn": from_info[1],
                    "to_id": to_id,
                    "to_name": to_info[0],
                    "to_name_cn": to_info[1],
                    "pixel_count": count,
                    "area_m2": round(count * pixel_area, 2),
                })
    return matrix


def _validate_image_dimensions(path: Path, label: str) -> tuple[int, int]:
    """只读取影像头信息，在解码/重投影前拦截异常超大影像。"""
    try:
        if path.suffix.lower() in {".tif", ".tiff"}:
            import rasterio

            with rasterio.open(path) as source:
                width, height = source.width, source.height
        else:
            with Image.open(path) as source:
                width, height = source.size
    except Exception as exc:
        raise ValueError(f"{label}不是可读取的遥感影像：{exc}") from exc
    if width <= 0 or height <= 0:
        raise ValueError(f"{label}尺寸无效")
    if width > 20_000 or height > 20_000 or width * height > 100_000_000:
        raise ValueError(f"{label}尺寸过大：单边不得超过 20000 像素，总像素不得超过 1 亿")
    return width, height


def _risk(from_id: int, to_id: int, outside: bool) -> tuple[str, str]:
    if outside and to_id in {0, 1, 2}:
        return "high", "红线外出现裸地、建设或交通扩张"
    if from_id in {3, 4, 5} and to_id in {0, 1, 2}:
        return "high", "生态/农业用地转为裸地或建设用地"
    if from_id != to_id:
        return "medium", "土地类型发生明显变化"
    return "low", "未发现显著变化"


def _geometry_from_contour(contour: np.ndarray, transform: list[float] | None) -> dict:
    points = contour.reshape(-1, 2).tolist()
    if len(points) < 3:
        x, y, w, h = cv2.boundingRect(contour)
        points = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    if transform:
        a, b, c, d, e, f = transform
        points = [[a * x + b * y + c, d * x + e * y + f] for x, y in points]
    if points[0] != points[-1]:
        points.append(points[0])
    return {"type": "Polygon", "coordinates": [points]}


def _read_spatial_metadata(path: Path, fallback_pixel_size: float) -> dict[str, Any]:
    result: dict[str, Any] = {
        "is_georeferenced": False,
        "crs": None,
        "transform": None,
        "bounds": None,
        "coordinate_mode": "pixel",
        "pixel_area_m2": round(fallback_pixel_size * fallback_pixel_size, 6),
        "pixel_size_source": "user",
    }
    try:
        import rasterio

        with rasterio.open(path) as src:
            if src.crs and src.transform:
                t = src.transform
                result.update(
                    {
                        "is_georeferenced": True,
                        "crs": src.crs.to_string(),
                        "transform": [t.a, t.b, t.c, t.d, t.e, t.f],
                        "bounds": list(src.bounds),
                        "coordinate_mode": "map",
                        "width": src.width,
                        "height": src.height,
                        "pixel_size_source": "geotiff",
                    }
                )
                if src.crs.is_projected:
                    result["pixel_area_m2"] = round(abs(t.a * t.e - t.b * t.d), 6)
                else:
                    try:
                        from pyproj import Geod

                        geod = Geod(ellps="WGS84")
                        xs = [src.bounds.left, src.bounds.right, src.bounds.right, src.bounds.left]
                        ys = [src.bounds.bottom, src.bounds.bottom, src.bounds.top, src.bounds.top]
                        area, _ = geod.polygon_area_perimeter(xs, ys)
                        result["pixel_area_m2"] = round(abs(area) / (src.width * src.height), 6)
                    except Exception:
                        result["pixel_size_source"] = "user_geographic_fallback"
    except Exception:
        pass
    return result


def _align_geotiff_to_reference(reference_path: Path, moving_path: Path) -> tuple[Path, bool]:
    """将后期 GeoTIFF 自动重投影到前期影像的 CRS、范围和像元网格。"""
    try:
        import rasterio
        from rasterio.warp import Resampling, reproject, transform_bounds

        with rasterio.open(reference_path) as reference, rasterio.open(moving_path) as moving:
            if not reference.crs or not moving.crs:
                return moving_path, False
            moving_bounds = transform_bounds(
                moving.crs,
                reference.crs,
                *moving.bounds,
                densify_pts=21,
            )
            reference_bounds = (
                reference.bounds.left,
                reference.bounds.bottom,
                reference.bounds.right,
                reference.bounds.top,
            )
            overlap = _bounds_overlap_ratio(reference_bounds, moving_bounds)
            if overlap[0] <= 0 or overlap[1] <= 0:
                raise ValueError(
                    "两期 GeoTIFF 的地理范围不重叠，不能进行同一区域变化审计。"
                    "请上传同一地点、不同日期的两张影像；相邻图幅或不同地点不能作为前后期影像。"
                )
            if min(overlap) < 0.9:
                raise ValueError(
                    "两期 GeoTIFF 的共同覆盖范围不足 90%"
                    f"（前期覆盖 {overlap[0]:.1%}，后期覆盖 {overlap[1]:.1%}）。"
                    "请先裁剪为相同区域，或选择覆盖同一地点的两期影像。"
                )
            same_grid = (
                reference.crs == moving.crs
                and reference.transform == moving.transform
                and reference.width == moving.width
                and reference.height == moving.height
            )
            if same_grid:
                return moving_path, False
            temp = tempfile.NamedTemporaryFile(delete=False, suffix="_aligned.tif")
            temp.close()
            aligned_path = Path(temp.name)
            profile = moving.profile.copy()
            profile.update(
                driver="GTiff",
                crs=reference.crs,
                transform=reference.transform,
                width=reference.width,
                height=reference.height,
            )
            with rasterio.open(aligned_path, "w", **profile) as destination:
                for band_index in range(1, moving.count + 1):
                    reproject(
                        source=rasterio.band(moving, band_index),
                        destination=rasterio.band(destination, band_index),
                        src_transform=moving.transform,
                        src_crs=moving.crs,
                        dst_transform=reference.transform,
                        dst_crs=reference.crs,
                        resampling=Resampling.bilinear,
                    )
            return aligned_path, True
    except Exception as exc:
        if isinstance(exc, ValueError):
            raise
        raise ValueError(f"GeoTIFF 自动对齐失败：{exc}") from exc


def _bounds_overlap_ratio(
    reference_bounds: tuple[float, float, float, float],
    moving_bounds: tuple[float, float, float, float],
) -> tuple[float, float]:
    """返回交集分别占两个地理范围的比例。边界顺序为 left, bottom, right, top。"""
    ref_left, ref_bottom, ref_right, ref_top = reference_bounds
    mov_left, mov_bottom, mov_right, mov_top = moving_bounds
    width = max(0.0, min(ref_right, mov_right) - max(ref_left, mov_left))
    height = max(0.0, min(ref_top, mov_top) - max(ref_bottom, mov_bottom))
    intersection = width * height
    reference_area = max(0.0, ref_right - ref_left) * max(0.0, ref_top - ref_bottom)
    moving_area = max(0.0, mov_right - mov_left) * max(0.0, mov_top - mov_bottom)
    return (
        intersection / reference_area if reference_area else 0.0,
        intersection / moving_area if moving_area else 0.0,
    )


def _shape(value: dict | None):
    if not value:
        return None
    try:
        from shapely.geometry import shape

        geometry = value
        if value.get("type") == "FeatureCollection":
            geometries = [shape(item["geometry"]) for item in value.get("features", [])]
            from shapely.ops import unary_union

            return unary_union(geometries) if geometries else None
        if value.get("type") == "Feature":
            geometry = value.get("geometry")
        return shape(geometry)
    except Exception:
        return None


def _save_image(storage, image: Image.Image, prefix: str) -> tuple[str, str]:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    key = PathBuilder.build_result_object_key(prefix=prefix)
    storage.upload_bytes(buffer.getvalue(), key, content_type="image/png")
    return key, storage.get_url(key)


def _save_browser_preview(storage, object_key: str, image: Image.Image) -> str | None:
    """为浏览器无法直接显示的 TIFF 保存与本次分析一致的 RGB 预览。"""
    if not is_tiff_object(object_key):
        return None
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG", optimize=True)
    key = preview_object_key(object_key)
    storage.upload_bytes(buffer.getvalue(), key, content_type="image/png")
    return key


def _validate_analysis_image(image: Image.Image, label: str, filename: str) -> dict[str, Any]:
    """记录输入影像的基础质量指标，仅拒绝无法判读的空白图。"""
    sampled_image = image.convert("RGB").copy()
    sampled_image.thumbnail((256, 256), Image.Resampling.BILINEAR)
    sample = np.asarray(sampled_image, dtype=np.uint8)
    unique_colors = int(np.unique(sample.reshape(-1, 3), axis=0).shape[0])
    luminance = sample.astype(np.float32).mean(axis=2)
    low, high = np.percentile(luminance, [2, 98])
    dynamic_range = float(high - low)
    channel_std = float(sample.astype(np.float32).std())
    grayscale = cv2.cvtColor(sample, cv2.COLOR_RGB2GRAY)
    texture_strength = float(cv2.Laplacian(grayscale, cv2.CV_32F).std())

    # 颜色数量少并不能证明文件是标注图：量化、调色板和单波段遥感产品
    # 都可能只有少量色阶。这里只拦截几乎完全空白且没有纹理的文件。
    if dynamic_range < 2 and channel_std < 2 and texture_strength < 0.5:
        raise ValueError(f"{label}“{filename}”接近空白，缺少可用于判读的影像信息，请检查文件内容。")

    return {
        "unique_sample_colors": unique_colors,
        "luminance_dynamic_range": round(dynamic_range, 3),
        "channel_std": round(channel_std, 3),
        "texture_strength": round(texture_strength, 3),
        "limited_tonal_variety": unique_colors <= 64,
    }


def _object_key_from_url(url: str | None) -> str | None:
    """从本地或 MinIO 公共 URL 中恢复统一存储键，用于生命周期清理。"""
    if not url:
        return None
    normalized = url.replace("\\", "/")
    for marker in ("/results/", "/uploads/"):
        if marker in normalized:
            return marker.strip("/") + "/" + normalized.split(marker, 1)[1]
    return None


class ChangeAuditService:
    @staticmethod
    def effective_change_matrix(item: ChangeAnalysis) -> list[dict[str, Any]]:
        """在自动矩阵上应用斑块纠错，生成独立的人工采用统计口径。"""
        rows: dict[tuple[int, int], dict[str, Any]] = {}
        pixel_area = float((item.spatial_metadata or {}).get("pixel_area_m2", 0) or 0)
        for stored in item.change_matrix or []:
            key = (int(stored.get("from_id", 0)), int(stored.get("to_id", 0)))
            rows[key] = dict(stored)
        for patch in ChangeAuditService.effective_patches(item):
            if not patch.get("corrected"):
                continue
            pixels = int(patch.get("pixel_count", 0) or 0)
            auto_key = (int(patch.get("auto_from_id", 0)), int(patch.get("auto_to_id", 0)))
            corrected_key = (int(patch.get("from_id", 0)), int(patch.get("to_id", 0)))
            if auto_key in rows:
                rows[auto_key]["pixel_count"] = max(0, int(rows[auto_key].get("pixel_count", 0)) - pixels)
            if corrected_key not in rows:
                from_info = CLASS_INFO[corrected_key[0]]
                to_info = CLASS_INFO[corrected_key[1]]
                rows[corrected_key] = {
                    "from_id": corrected_key[0], "from_name": from_info[0], "from_name_cn": from_info[1],
                    "to_id": corrected_key[1], "to_name": to_info[0], "to_name_cn": to_info[1],
                    "pixel_count": 0, "area_m2": 0,
                }
            rows[corrected_key]["pixel_count"] = int(rows[corrected_key].get("pixel_count", 0)) + pixels
        output = []
        for row in rows.values():
            pixels = int(row.get("pixel_count", 0))
            if pixels <= 0:
                continue
            row["area_m2"] = round(pixels * pixel_area, 2) if pixel_area else round(float(row.get("area_m2", 0)), 2)
            output.append(row)
        return sorted(output, key=lambda value: value.get("area_m2", 0), reverse=True)

    @staticmethod
    def effective_patches(item: ChangeAnalysis) -> list[dict[str, Any]]:
        latest: dict[int, PatchCorrection] = {}
        for correction in item.patch_corrections:
            current = latest.get(correction.patch_id)
            if current is None or correction.version > current.version:
                latest[correction.patch_id] = correction

        output: list[dict[str, Any]] = []
        for stored in item.patches or []:
            patch = dict(stored)
            correction = latest.get(int(patch.get("id", -1)))
            patch["auto_from_id"] = patch.get("from_id")
            patch["auto_from_name_cn"] = patch.get("from_name_cn")
            patch["auto_to_id"] = patch.get("to_id")
            patch["auto_to_name_cn"] = patch.get("to_name_cn")
            patch["auto_risk_level"] = patch.get("risk_level")
            patch["corrected"] = correction is not None
            patch["dismissed"] = False
            if correction is not None:
                patch.update(correction.corrected_values or {})
                patch["correction"] = ChangeAuditService.serialize_correction(correction)
            output.append(patch)
        return output

    @staticmethod
    def serialize_correction(item: PatchCorrection) -> dict[str, Any]:
        return {
            "id": str(item.id),
            "type": "patch_correction",
            "patch_id": item.patch_id,
            "version": item.version,
            "actor_name": item.actor_name,
            "original_values": item.original_values,
            "corrected_values": item.corrected_values,
            "note": item.note,
            "created_at": item.created_at,
        }

    @staticmethod
    def serialize_review_event(item: AnalysisReviewEvent) -> dict[str, Any]:
        return {
            "id": str(item.id),
            "type": "review",
            "actor_name": item.actor_name,
            "previous_status": item.previous_status,
            "new_status": item.new_status,
            "comment": item.comment,
            "created_at": item.created_at,
        }

    @staticmethod
    def project_asset_keys(project: AuditProject) -> set[str]:
        keys: set[str] = set()
        for analysis in project.analyses:
            for key in (analysis.before_image_key, analysis.after_image_key):
                if key:
                    keys.add(key)
                    if is_tiff_object(key):
                        keys.add(preview_object_key(key))
            for url in (analysis.before_overlay_url, analysis.after_overlay_url, analysis.change_overlay_url, analysis.visual_change_url):
                key = _object_key_from_url(url)
                if key:
                    keys.add(key)
        for job in project.analysis_jobs:
            for key in (job.before_image_key, job.after_image_key):
                if key:
                    keys.add(key)
                    if is_tiff_object(key):
                        keys.add(preview_object_key(key))
        for case in project.governance_cases:
            for evidence in case.evidences:
                if evidence.object_key:
                    keys.add(evidence.object_key)
        for asset in project.land_assets:
            for document in asset.regulatory_documents:
                if document.object_key:
                    keys.add(document.object_key)
        return keys

    @staticmethod
    def delete_storage_keys(keys: set[str]) -> list[str]:
        storage = get_storage_client()
        failed: list[str] = []
        for key in keys:
            try:
                storage.delete(key)
            except Exception:
                failed.append(key)
        return failed

    @staticmethod
    def delete_project_assets(project: AuditProject) -> None:
        ChangeAuditService.delete_storage_keys(ChangeAuditService.project_asset_keys(project))

    @staticmethod
    def serialize_project(project: AuditProject, include_analyses: bool = False) -> dict:
        data = {
            "id": str(project.id),
            "name": project.name,
            "description": project.description,
            "location": project.location,
            "boundary_geojson": project.boundary_geojson,
            "created_at": project.created_at,
        }
        if include_analyses:
            ordered = sorted(project.analyses, key=lambda item: item.created_at, reverse=True)
            data["analyses"] = [ChangeAuditService.serialize_analysis(a) for a in ordered]
            ordered_jobs = sorted(project.analysis_jobs, key=lambda item: item.created_at, reverse=True)
            data["analysis_jobs"] = [ChangeAuditService.serialize_job(job) for job in ordered_jobs[:20]]
        return data

    @staticmethod
    def serialize_job(item: ChangeAnalysisJob, include_result: bool = False) -> dict:
        data = {
            "id": str(item.id),
            "project_id": str(item.project_id),
            "analysis_id": str(item.analysis_id) if item.analysis_id else None,
            "status": item.status,
            "progress": item.progress,
            "stage": item.stage,
            "error_message": item.error_message,
            "before_date": item.before_date,
            "after_date": item.after_date,
            "before_filename": item.before_filename,
            "after_filename": item.after_filename,
            "started_at": item.started_at,
            "completed_at": item.completed_at,
            "created_at": item.created_at,
        }
        if include_result and item.analysis is not None:
            data["result"] = ChangeAuditService.serialize_analysis(item.analysis)
        return data

    @staticmethod
    def serialize_analysis(item: ChangeAnalysis, details: bool = True) -> dict:
        storage = get_storage_client()
        effective_patches = ChangeAuditService.effective_patches(item)
        summary = dict(item.summary or {})
        summary["corrected_patch_count"] = sum(bool(patch.get("corrected")) for patch in effective_patches)
        summary["dismissed_patch_count"] = sum(bool(patch.get("dismissed")) for patch in effective_patches)
        summary["effective_patch_count"] = sum(not patch.get("dismissed") for patch in effective_patches)
        summary["effective_changed_area_m2"] = round(
            sum(float(patch.get("area_m2", 0)) for patch in effective_patches if not patch.get("dismissed")), 2
        )
        summary["effective_high_risk_patch_count"] = sum(patch.get("risk_level") == "high" and not patch.get("dismissed") for patch in effective_patches)
        summary["effective_high_risk_area_m2"] = round(
            sum(float(patch.get("area_m2", 0)) for patch in effective_patches if patch.get("risk_level") == "high" and not patch.get("dismissed")), 2
        )
        effective_matrix = ChangeAuditService.effective_change_matrix(item)
        effective_changed_rows = [row for row in effective_matrix if row.get("from_id") != row.get("to_id")]
        effective_changed_area = round(sum(float(row.get("area_m2", 0)) for row in effective_changed_rows), 2)
        total_area = float(summary.get("total_area_m2", 0) or 0)
        summary["effective_matrix_changed_area_m2"] = effective_changed_area
        summary["effective_matrix_change_ratio"] = round(effective_changed_area / total_area, 6) if total_area else 0
        summary["statistics_basis"] = "human_confirmed" if summary["corrected_patch_count"] else "automatic"
        data = {
            "id": str(item.id),
            "project_id": str(item.project_id),
            "status": item.status,
            "before_date": item.before_date,
            "after_date": item.after_date,
            "before_filename": item.before_filename,
            "after_filename": item.after_filename,
            "before_image_url": ensure_browser_image_url(storage, item.before_image_key),
            "after_image_url": ensure_browser_image_url(storage, item.after_image_key),
            "before_overlay_url": item.before_overlay_url,
            "after_overlay_url": item.after_overlay_url,
            "change_overlay_url": item.change_overlay_url,
            "visual_change_url": item.visual_change_url,
            "summary": summary,
            "processing_seconds": item.processing_seconds,
            "review_status": item.review_status or "pending",
            "review_comment": item.review_comment,
            "reviewed_by_name": item.reviewed_by_name,
            "reviewed_at": item.reviewed_at,
            "created_at": item.created_at,
        }
        if details:
            corrections = sorted(item.patch_corrections, key=lambda value: value.created_at, reverse=True)
            review_events = sorted(item.review_events, key=lambda value: value.created_at, reverse=True)
            timeline = [ChangeAuditService.serialize_correction(value) for value in corrections]
            timeline.extend(ChangeAuditService.serialize_review_event(value) for value in review_events)
            timeline.sort(key=lambda value: value.get("created_at"), reverse=True)
            patch_by_id = {int(patch.get("id")): patch for patch in effective_patches}
            patch_geojson = json.loads(json.dumps(item.patch_geojson or {"type": "FeatureCollection", "features": []}))
            for feature in patch_geojson.get("features", []):
                patch_id = int((feature.get("properties") or {}).get("id", -1))
                if patch_id in patch_by_id:
                    feature["properties"] = patch_by_id[patch_id]
            data.update(
                spatial_metadata=item.spatial_metadata or {},
                change_matrix=item.change_matrix or [],
                effective_change_matrix=effective_matrix,
                detailed_change_matrix=item.detailed_change_matrix or [],
                patches=effective_patches,
                patch_geojson=patch_geojson,
                correction_history=[ChangeAuditService.serialize_correction(value) for value in corrections],
                review_history=[ChangeAuditService.serialize_review_event(value) for value in review_events],
                audit_timeline=timeline,
            )
        return data

    @staticmethod
    def run(
        db: Session,
        project: AuditProject,
        before_key: str,
        after_key: str,
        before_filename: str,
        after_filename: str,
        before_date: str,
        after_date: str,
        pixel_size_m: float,
        min_patch_area_m2: float,
        progress_callback: Callable[[int, str], None] | None = None,
    ) -> ChangeAnalysis:
        def progress(value: int, stage: str) -> None:
            if progress_callback is not None:
                progress_callback(value, stage)

        started = time.time()
        storage = get_storage_client()
        before_path = storage.download_to_temp(before_key, suffix=Path(before_filename).suffix)
        after_path = storage.download_to_temp(after_key, suffix=Path(after_filename).suffix)
        temporary_alignment_paths: list[Path] = []
        result_keys: list[str] = []
        completed = False
        try:
            progress(10, "检查影像")
            _validate_image_dimensions(before_path, "前期影像")
            _validate_image_dimensions(after_path, "后期影像")
            before_meta = _read_spatial_metadata(before_path, pixel_size_m)
            after_meta = _read_spatial_metadata(after_path, pixel_size_m)
            inference_after_path = after_path
            if before_meta.get("is_georeferenced") and after_meta.get("is_georeferenced"):
                inference_after_path, alignment_applied = _align_geotiff_to_reference(before_path, after_path)
                if alignment_applied:
                    temporary_alignment_paths.append(inference_after_path)
            else:
                alignment_applied = False

            with detection_service.inference_session() as model:
                progress(25, "读取与对齐影像")
                before_rgb = model._open_rgb_image(before_path)
                after_rgb = model._open_rgb_image(inference_after_path)
                if before_rgb.size != after_rgb.size:
                    raise ValueError(f"普通图片无法自动空间配准，两期尺寸必须一致，当前为 {before_rgb.size} 和 {after_rgb.size}")
                before_quality = _validate_analysis_image(before_rgb, "前期影像", before_filename)
                after_quality = _validate_analysis_image(after_rgb, "后期影像", after_filename)
                progress(32, "精配准与质量诊断")
                after_rgb, fine_registration = _fine_register_translation(before_rgb, after_rgb)
                if fine_registration["applied"]:
                    fine_file = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
                    fine_file.close()
                    fine_path = Path(fine_file.name)
                    after_rgb.save(fine_path, format="PNG")
                    inference_after_path = fine_path
                    temporary_alignment_paths.append(fine_path)
                progress(40, "判读前期影像")
                before_result = model.predict(before_path)
                progress(58, "判读后期影像")
                after_result = model.predict(inference_after_path)
            progress(72, "计算变化区域")
            for source_key, rgb_image in ((before_key, before_rgb), (after_key, after_rgb)):
                preview_key = _save_browser_preview(storage, source_key, rgb_image)
                if preview_key:
                    result_keys.append(preview_key)
            before_labels = before_result["prediction"]
            after_labels = after_result["prediction"]
            before_raw_labels = before_result["raw_prediction"]
            after_raw_labels = after_result["raw_prediction"]
            pixel_area = float(before_meta["pixel_area_m2"])
            transform = before_meta.get("transform")
            boundary = _shape(project.boundary_geojson)

            matrix = _build_change_matrix(before_labels, after_labels, CLASS_INFO, pixel_area)
            detailed_matrix = _build_change_matrix(before_raw_labels, after_raw_labels, RAW_CLASS_INFO, pixel_area)
            visual_mask, visual_heatmap, visual_metrics = _build_visual_change_evidence(before_rgb, after_rgb)

            patches: list[dict[str, Any]] = []
            features: list[dict[str, Any]] = []
            min_pixels = max(1, int(round(min_patch_area_m2 / max(pixel_area, 1e-9))))
            patch_id = 0
            for from_id in CLASS_INFO:
                for to_id in CLASS_INFO:
                    if from_id == to_id:
                        continue
                    mask = ((before_labels == from_id) & (after_labels == to_id)).astype(np.uint8)
                    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
                    for label_id in range(1, count):
                        pixels = int(stats[label_id, cv2.CC_STAT_AREA])
                        if pixels < min_pixels:
                            continue
                        component = (labels == label_id).astype(np.uint8)
                        contours, _ = cv2.findContours(component, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                        if not contours:
                            continue
                        contour = max(contours, key=cv2.contourArea)
                        geometry = _geometry_from_contour(contour, transform)
                        patch_shape = _shape(geometry)
                        outside_area = 0.0
                        outside = False
                        if boundary is not None and patch_shape is not None and not patch_shape.is_empty:
                            ratio = max(0.0, 1.0 - patch_shape.intersection(boundary).area / max(patch_shape.area, 1e-12))
                            outside_area = pixels * pixel_area * ratio
                            outside = ratio > 0.01
                        risk, reason = _risk(from_id, to_id, outside)
                        x, y, w, h, _ = stats[label_id].tolist()
                        patch_id += 1
                        patch = {
                            "id": patch_id,
                            "from_id": from_id,
                            "from_name_cn": CLASS_INFO[from_id][1],
                            "to_id": to_id,
                            "to_name_cn": CLASS_INFO[to_id][1],
                            "pixel_count": pixels,
                            "area_m2": round(pixels * pixel_area, 2),
                            "area_mu": round(pixels * pixel_area / 666.6667, 3),
                            "area_hectare": round(pixels * pixel_area / 10000, 4),
                            "outside_boundary": outside,
                            "outside_area_m2": round(outside_area, 2),
                            "risk_level": risk,
                            "risk_reason": reason,
                            "pixel_bbox": [x, y, w, h],
                            "visual_support_ratio": round(float(visual_mask[component == 1].mean()), 4) if pixels else 0.0,
                        }
                        support = patch["visual_support_ratio"]
                        patch["evidence_level"] = "strong" if support >= 0.5 else ("medium" if support >= 0.2 else "semantic_only")
                        patches.append(patch)
                        features.append({"type": "Feature", "geometry": geometry, "properties": patch})

            progress(86, "整理风险斑块")
            patches.sort(key=lambda p: ({"high": 0, "medium": 1, "low": 2}[p["risk_level"]], -p["area_m2"]))
            changed_pixels = int(np.count_nonzero(before_labels != after_labels))
            detailed_changed_pixels = int(np.count_nonzero(before_raw_labels != after_raw_labels))
            total_pixels = int(before_labels.size)
            high_area = sum(p["area_m2"] for p in patches if p["risk_level"] == "high")
            outside_area = sum(p["outside_area_m2"] for p in patches)
            before_class_stats = before_result.get("class_stats", [])
            after_class_stats = after_result.get("class_stats", [])
            before_top_class = before_class_stats[0] if before_class_stats else {}
            after_top_class = after_class_stats[0] if after_class_stats else {}
            summary = {
                "total_area_m2": round(total_pixels * pixel_area, 2),
                "changed_area_m2": round(changed_pixels * pixel_area, 2),
                "changed_area_mu": round(changed_pixels * pixel_area / 666.6667, 3),
                "change_ratio": round(changed_pixels / total_pixels, 6) if total_pixels else 0,
                "detailed_changed_area_m2": round(detailed_changed_pixels * pixel_area, 2),
                "detailed_change_ratio": round(detailed_changed_pixels / total_pixels, 6) if total_pixels else 0,
                "patch_count": len(patches),
                "high_risk_patch_count": sum(p["risk_level"] == "high" for p in patches),
                "high_risk_area_m2": round(high_area, 2),
                "outside_boundary_area_m2": round(outside_area, 2),
                "min_patch_area_m2": min_patch_area_m2,
                "before_class_stats": before_class_stats,
                "after_class_stats": after_class_stats,
                "before_top_class_name_cn": before_top_class.get("class_name_cn"),
                "before_top_class_ratio": before_top_class.get("ratio", 0.0),
                "after_top_class_name_cn": after_top_class.get("class_name_cn"),
                "after_top_class_ratio": after_top_class.get("ratio", 0.0),
                "input_image_quality": {"before": before_quality, "after": after_quality},
                **visual_metrics,
                "visual_change_area_m2": round(visual_metrics["visual_change_pixels"] * pixel_area, 2),
                "semantic_visual_overlap_ratio": round(float(visual_mask[before_labels != after_labels].mean()), 6) if changed_pixels else 0.0,
            }

            change_overlay = after_rgb.copy()
            draw = ImageDraw.Draw(change_overlay, "RGBA")
            for patch in patches:
                x, y, w, h = patch["pixel_bbox"]
                color = (239, 68, 68, 220) if patch["risk_level"] == "high" else (245, 158, 11, 210)
                draw.rectangle((x, y, x + w, y + h), outline=color, width=max(2, min(after_rgb.size) // 300))
                draw.rectangle((x, max(0, y - 18), x + 48, y), fill=color)
                draw.text((x + 3, max(0, y - 17)), f"#{patch['id']}", fill="white")

            before_overlay_key, before_overlay_url = _save_image(storage, before_result["overlay_image"], "audit_before")
            result_keys.append(before_overlay_key)
            after_overlay_key, after_overlay_url = _save_image(storage, after_result["overlay_image"], "audit_after")
            result_keys.append(after_overlay_key)
            change_overlay_key, change_overlay_url = _save_image(storage, change_overlay, "audit_change")
            result_keys.append(change_overlay_key)
            visual_change_key, visual_change_url = _save_image(storage, visual_heatmap, "audit_visual_change")
            result_keys.append(visual_change_key)
            progress(95, "保存结果与证据")
            record = ChangeAnalysis(
                project_id=project.id,
                before_date=before_date,
                after_date=after_date,
                before_filename=before_filename,
                after_filename=after_filename,
                before_image_key=before_key,
                after_image_key=after_key,
                before_overlay_url=before_overlay_url,
                after_overlay_url=after_overlay_url,
                change_overlay_url=change_overlay_url,
                visual_change_url=visual_change_url,
                spatial_metadata={
                    **before_meta,
                    "width": before_rgb.width,
                    "height": before_rgb.height,
                    "alignment_applied": alignment_applied,
                    "fine_registration": fine_registration,
                    "after_original_crs": after_meta.get("crs"),
                    "after_original_transform": after_meta.get("transform"),
                },
                change_matrix=matrix,
                detailed_change_matrix=detailed_matrix,
                patches=patches,
                patch_geojson={"type": "FeatureCollection", "features": features},
                summary=summary,
                processing_seconds=round(time.time() - started, 3),
            )
            db.add(record)
            db.commit()
            db.refresh(record)
            completed = True
            return record
        finally:
            for temporary_path in (before_path, after_path, *temporary_alignment_paths):
                try:
                    temporary_path.unlink(missing_ok=True)
                except Exception:
                    logger.warning("Failed to clean temporary analysis file %s", temporary_path, exc_info=True)
            if not completed:
                for result_key in result_keys:
                    try:
                        storage.delete(result_key)
                    except Exception:
                        logger.warning("Failed to roll back analysis result object %s", result_key, exc_info=True)

    @staticmethod
    def report_pdf(item: ChangeAnalysis) -> bytes:
        """生成可归档的中文 PDF 审计报告。"""
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        output = io.BytesIO()
        document = SimpleDocTemplate(output, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm)
        styles = getSampleStyleSheet()
        normal = ParagraphStyle("cn", parent=styles["BodyText"], fontName="STSong-Light", fontSize=9, leading=14)
        title = ParagraphStyle("cn-title", parent=styles["Title"], fontName="STSong-Light", fontSize=20, leading=28, alignment=TA_CENTER)
        heading = ParagraphStyle("cn-heading", parent=styles["Heading2"], fontName="STSong-Light", fontSize=13, leading=20, spaceBefore=10)
        project = item.project
        summary = ChangeAuditService.serialize_analysis(item, details=False)["summary"]
        review_text = {"pending": "待复核", "approved": "复核通过", "rejected": "复核驳回"}.get(item.review_status or "pending", "待复核")
        story = [
            Paragraph("LandScope 多时相遥感用地变化审计报告", title),
            Spacer(1, 8 * mm),
            Table([
                ["项目名称", project.name, "项目地点", project.location or "未填写"],
                ["前期日期", item.before_date, "后期日期", item.after_date],
                ["审计编号", str(item.id), "复核状态", review_text],
                ["坐标系统", (item.spatial_metadata or {}).get("crs") or "像素坐标", "处理耗时", f"{item.processing_seconds or 0:.3f} 秒"],
            ], colWidths=[25 * mm, 57 * mm, 25 * mm, 57 * mm]),
            Spacer(1, 5 * mm),
            Paragraph("一、审计结论", heading),
            Table([
                ["分析总面积", f"{summary.get('total_area_m2', 0):,.2f} m²", "采用变化面积", f"{summary.get('effective_matrix_changed_area_m2', summary.get('changed_area_m2', 0)):,.2f} m²"],
                ["采用变化比例", f"{summary.get('effective_matrix_change_ratio', summary.get('change_ratio', 0)) * 100:.2f}%", "人工确认有效斑块", str(summary.get("effective_patch_count", summary.get("patch_count", 0)))],
                ["人工确认高风险", str(summary.get("effective_high_risk_patch_count", summary.get("high_risk_patch_count", 0))), "已纠错斑块", str(summary.get("corrected_patch_count", 0))],
                ["9类细分变化", f"{summary.get('detailed_change_ratio', 0) * 100:.2f}%", "视觉疑似扰动", f"{summary.get('visual_change_ratio', 0) * 100:.2f}%"],
            ], colWidths=[32 * mm, 50 * mm, 32 * mm, 50 * mm]),
            Paragraph("双证据说明：语义变化表示模型判定土地类别发生改变；视觉疑似扰动表示影像外观显著变化，可能来自施工、季节、阴影或成像条件，必须结合原图人工复核。", normal),
            Paragraph("二、主要土地转移", heading),
        ]
        table_style = TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), "STSong-Light"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94A3B8")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ])
        for flowable in story:
            if isinstance(flowable, Table):
                flowable.setStyle(table_style)
        matrix_rows = [["原地类", "现地类", "像元数", "面积(m²)"]]
        changed_rows = [row for row in ChangeAuditService.effective_change_matrix(item) if row.get("from_id") != row.get("to_id")]
        for row in sorted(changed_rows, key=lambda value: value.get("area_m2", 0), reverse=True)[:30]:
            matrix_rows.append([row.get("from_name_cn"), row.get("to_name_cn"), str(row.get("pixel_count")), f"{row.get('area_m2', 0):,.2f}"])
        if len(matrix_rows) == 1:
            matrix_rows.append(["未发现", "显著变化", "0", "0.00"])
        matrix_table = Table(matrix_rows, colWidths=[45 * mm, 45 * mm, 32 * mm, 42 * mm], repeatRows=1)
        matrix_table.setStyle(table_style)
        story.extend([matrix_table, Paragraph("三、风险斑块清单", heading)])
        patch_rows = [["编号", "土地转移", "面积(m²)", "风险", "红线外"]]
        for patch in ChangeAuditService.effective_patches(item)[:50]:
            risk_text = "已排除" if patch.get("dismissed") else ({"high": "高", "medium": "中", "low": "低"}.get(patch.get("risk_level"), "-"))
            patch_rows.append([str(patch.get("id")), f"{patch.get('from_name_cn')} → {patch.get('to_name_cn')}", f"{patch.get('area_m2', 0):,.2f}", risk_text, "是" if patch.get("outside_boundary") else "否"])
        if len(patch_rows) == 1:
            patch_rows.append(["-", "未发现达到阈值的变化斑块", "0.00", "低", "否"])
        patch_table = Table(patch_rows, colWidths=[15 * mm, 75 * mm, 30 * mm, 20 * mm, 24 * mm], repeatRows=1)
        patch_table.setStyle(table_style)
        story.extend([
            patch_table,
            Paragraph("四、人工复核", heading),
            Paragraph(f"复核状态：{review_text}　复核人：{item.reviewed_by_name or '未复核'}", normal),
            Paragraph(f"复核意见：{item.review_comment or '暂无'}", normal),
            Spacer(1, 5 * mm),
            Paragraph("说明：本报告记录遥感影像自动判读结果，面积依据 GeoTIFF 空间信息或用户填写的像元分辨率计算。正式执法、验收或规划结论应结合原始影像与专业人员复核。", normal),
        ])
        document.build(story)
        return output.getvalue()

    @staticmethod
    def evidence_zip(item: ChangeAnalysis) -> bytes:
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            serialized = ChangeAuditService.serialize_analysis(item)
            archive.writestr("summary.json", json.dumps(serialized["summary"], ensure_ascii=False, indent=2))
            archive.writestr("quality_metrics.json", json.dumps({
                "semantic_change_ratio": (item.summary or {}).get("change_ratio", 0),
                "detailed_change_ratio": (item.summary or {}).get("detailed_change_ratio", 0),
                "visual_change_ratio": (item.summary or {}).get("visual_change_ratio", 0),
                "semantic_visual_overlap_ratio": (item.summary or {}).get("semantic_visual_overlap_ratio", 0),
                "visual_difference_threshold": (item.summary or {}).get("visual_difference_threshold", 0),
                "fine_registration": (item.spatial_metadata or {}).get("fine_registration", {}),
                "disclaimer": "视觉差异不是用地变化结论，可能受季节、阴影、传感器和成像条件影响。",
            }, ensure_ascii=False, indent=2))
            archive.writestr("change_patches.geojson", json.dumps(serialized["patch_geojson"], ensure_ascii=False, indent=2))
            archive.writestr("review_history.json", json.dumps(serialized["review_history"], ensure_ascii=False, indent=2, default=str))
            archive.writestr("patch_correction_history.json", json.dumps(serialized["correction_history"], ensure_ascii=False, indent=2, default=str))
            csv_buffer = io.StringIO()
            writer = csv.DictWriter(csv_buffer, fieldnames=["from_name_cn", "to_name_cn", "pixel_count", "area_m2"])
            writer.writeheader()
            for row in serialized["effective_change_matrix"]:
                writer.writerow({key: row.get(key) for key in writer.fieldnames})
            archive.writestr("change_matrix.csv", "\ufeff" + csv_buffer.getvalue())
            automatic_buffer = io.StringIO()
            automatic_writer = csv.DictWriter(automatic_buffer, fieldnames=["from_name_cn", "to_name_cn", "pixel_count", "area_m2"])
            automatic_writer.writeheader()
            for row in item.change_matrix or []:
                automatic_writer.writerow({key: row.get(key) for key in automatic_writer.fieldnames})
            archive.writestr("automatic_change_matrix.csv", "\ufeff" + automatic_buffer.getvalue())
            detailed_buffer = io.StringIO()
            detailed_writer = csv.DictWriter(detailed_buffer, fieldnames=["from_name_cn", "to_name_cn", "pixel_count", "area_m2"])
            detailed_writer.writeheader()
            for row in item.detailed_change_matrix or []:
                detailed_writer.writerow({key: row.get(key) for key in detailed_writer.fieldnames})
            archive.writestr("detailed_9class_change_matrix.csv", "\ufeff" + detailed_buffer.getvalue())
            archive.writestr("README.txt", "本证据包由 LandScope 生成。change_matrix.csv 为采用人工纠错后的正式统计口径，automatic_change_matrix.csv 保留原始自动矩阵；另含9类细分矩阵、配准/视觉质量指标、变化斑块、完整复核与纠错流水及PDF报告。\n原始自动判读不会被人工修改覆盖。视觉差异不是用地变化结论，可能受季节、阴影、传感器和成像条件影响；面积结果取决于GeoTIFF空间信息或用户填写的像元分辨率。")
            archive.writestr("audit_report.pdf", ChangeAuditService.report_pdf(item))
            storage = get_storage_client()
            evidence_images = {
                "images/before_landcover_interpretation.png": item.before_overlay_url,
                "images/semantic_change_patches.png": item.change_overlay_url,
                "images/visual_difference_heatmap.png": item.visual_change_url,
            }
            for filename, url in evidence_images.items():
                key = _object_key_from_url(url)
                if key and storage.exists(key):
                    archive.writestr(filename, storage.open_bytes(key))
        return output.getvalue()


change_audit_service = ChangeAuditService()
