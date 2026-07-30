import numpy as np

from app.services.single_image_diagnostics import (
    image_quality_metrics,
    landscape_structure_metrics,
)


def test_quality_diagnostics_flag_blank_dark_image():
    image = np.zeros((64, 64, 3), dtype=np.uint8)
    metrics = image_quality_metrics(image)
    assert metrics["status"] == "warning"
    assert {item["code"] for item in metrics["issues"]} >= {"too_dark", "low_dynamic_range"}


def test_quality_diagnostics_handles_single_pixel_image_without_nan():
    metrics = image_quality_metrics(np.array([[[120, 120, 120]]], dtype=np.uint8))
    assert metrics["edge_energy"] == 0.0


def test_landscape_structure_counts_patches_and_detects_dominance():
    labels = np.zeros((100, 100), dtype=np.uint8)
    labels[10:20, 10:20] = 1
    labels[70:80, 70:80] = 1
    stats = [
        {"class_id": 0, "class_name": "background", "class_name_cn": "背景", "pixel_count": 9800},
        {"class_id": 1, "class_name": "built", "class_name_cn": "人工建成区", "pixel_count": 200},
    ]
    metrics = landscape_structure_metrics(labels, stats)
    assert metrics["patch_count"] == 3
    built = next(item for item in metrics["class_structures"] if item["class_id"] == 1)
    assert built["patch_count"] == 2
    assert built["largest_patch_ratio"] == 0.5
    assert "dominant_class" in {item["code"] for item in metrics["issues"]}
