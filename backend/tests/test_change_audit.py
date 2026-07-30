import io
import json
import zipfile
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from app.services.change_audit_service import (
    ChangeAuditService,
    _bounds_overlap_ratio,
    _build_visual_change_evidence,
    _fine_register_translation,
    _geometry_from_contour,
    _object_key_from_url,
    _risk,
    _validate_analysis_image,
)


def test_ecological_conversion_is_high_risk():
    level, reason = _risk(4, 1, False)
    assert level == "high"
    assert "生态" in reason


def test_pixel_geometry_is_closed_polygon():
    contour = np.array([[[1, 2]], [[5, 2]], [[5, 8]], [[1, 8]]], dtype=np.int32)
    geometry = _geometry_from_contour(contour, None)
    assert geometry["type"] == "Polygon"
    assert geometry["coordinates"][0][0] == geometry["coordinates"][0][-1]


def test_evidence_zip_contains_auditable_outputs():
    item = SimpleNamespace(
        id="analysis-test",
        project_id="project-test",
        project=SimpleNamespace(name="测试项目", location="测试地点"),
        status="completed",
        before_date="2025-01-01",
        after_date="2026-01-01",
        before_filename="before.png",
        after_filename="after.png",
        before_image_key="uploads/before.png",
        after_image_key="uploads/after.png",
        spatial_metadata={"crs": "EPSG:3857"},
        processing_seconds=1.25,
        review_status="approved",
        reviewed_by_name="测试员",
        review_comment="测试通过",
        reviewed_at=None,
        created_at=None,
        before_overlay_url=None,
        after_overlay_url=None,
        change_overlay_url=None,
        visual_change_url=None,
        summary={"total_area_m2": 100, "changed_area_m2": 10, "change_ratio": 0.1, "patch_count": 1, "high_risk_patch_count": 1, "outside_boundary_area_m2": 0},
        patch_geojson={"type": "FeatureCollection", "features": []},
        change_matrix=[{"from_id": 4, "to_id": 1, "from_name_cn": "自然植被", "to_name_cn": "人工建成区", "pixel_count": 40, "area_m2": 10}],
        detailed_change_matrix=[{"from_id": 5, "to_id": 8, "from_name_cn": "乔木/林地", "to_name_cn": "建筑物", "pixel_count": 40, "area_m2": 10}],
        patches=[{"id": 1, "from_name_cn": "自然植被", "to_name_cn": "人工建成区", "area_m2": 10, "risk_level": "high", "outside_boundary": False}],
        patch_corrections=[],
        review_events=[],
    )
    payload = ChangeAuditService.evidence_zip(item)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert {"summary.json", "quality_metrics.json", "change_matrix.csv", "detailed_9class_change_matrix.csv", "change_patches.geojson", "review_history.json", "patch_correction_history.json", "audit_report.pdf", "README.txt"} <= set(archive.namelist())
        assert json.loads(archive.read("summary.json"))["changed_area_m2"] == 10


def test_storage_url_can_be_restored_to_object_key():
    assert _object_key_from_url("/static/results/2026/07/a.png") == "results/2026/07/a.png"
    assert _object_key_from_url("http://minio/bucket/uploads/2026/07/a.tif") == "uploads/2026/07/a.tif"


def test_visual_change_detects_local_edit_but_ignores_global_shift():
    before = np.full((64, 64, 3), 80, dtype=np.uint8)
    after = np.full((64, 64, 3), 95, dtype=np.uint8)
    after[20:44, 20:44] = [200, 30, 30]
    mask, heatmap, metrics = _build_visual_change_evidence(Image.fromarray(before), Image.fromarray(after))
    assert heatmap.size == (64, 64)
    assert metrics["visual_change_ratio"] > 0.05
    assert mask[30, 30] == 1
    assert mask[5, 5] == 0


def test_fine_registration_corrects_small_translation():
    rng = np.random.default_rng(42)
    before = rng.integers(0, 255, (128, 128, 3), dtype=np.uint8)
    after = np.roll(np.roll(before, 3, axis=1), -2, axis=0)
    registered, metrics = _fine_register_translation(Image.fromarray(before), Image.fromarray(after))
    assert metrics["applied"] is True
    assert metrics["shift_magnitude_pixels"] == pytest.approx((3 ** 2 + 2 ** 2) ** 0.5, abs=0.6)
    assert metrics["grayscale_mae_after"] < metrics["grayscale_mae_before"]
    assert registered.size == (128, 128)


def test_low_color_original_image_is_not_rejected():
    image = np.zeros((64, 64, 3), dtype=np.uint8)
    image[:32, :32] = [40, 80, 40]
    image[:32, 32:] = [80, 120, 70]
    image[32:, :32] = [130, 110, 70]
    image[32:, 32:] = [180, 180, 160]
    metrics = _validate_analysis_image(Image.fromarray(image), "测试影像", "original.tif")
    assert metrics["unique_sample_colors"] == 4
    assert metrics["limited_tonal_variety"] is True


def test_blank_image_is_rejected():
    with pytest.raises(ValueError, match="接近空白"):
        _validate_analysis_image(Image.new("RGB", (64, 64), "black"), "测试影像", "blank.tif")


def test_geographic_overlap_ratio_distinguishes_adjacent_tiles():
    assert _bounds_overlap_ratio((0, 0, 10, 10), (10, 0, 20, 10)) == (0.0, 0.0)
    reference_ratio, moving_ratio = _bounds_overlap_ratio((0, 0, 10, 10), (1, 1, 11, 11))
    assert reference_ratio == pytest.approx(0.81)
    assert moving_ratio == pytest.approx(0.81)


def test_background_job_serialization_preserves_progress_and_error():
    job = SimpleNamespace(
        id="job-test",
        project_id="project-test",
        analysis_id=None,
        status="failed",
        progress=58,
        stage="处理失败",
        error_message="影像范围不重叠",
        before_date="2025-01-01",
        after_date="2026-01-01",
        before_filename="before.tif",
        after_filename="after.tif",
        started_at=None,
        completed_at=None,
        created_at=None,
        analysis=None,
    )
    payload = ChangeAuditService.serialize_job(job)
    assert payload["status"] == "failed"
    assert payload["progress"] == 58
    assert payload["error_message"] == "影像范围不重叠"


def test_latest_patch_correction_is_applied_without_overwriting_auto_values():
    corrections = [
        SimpleNamespace(
            id="correction-1", patch_id=7, version=1, actor_name="复核员",
            original_values={"from_id": 4, "to_id": 1, "risk_level": "high"},
            corrected_values={"from_id": 3, "from_name_cn": "农业与耕地", "to_id": 2, "to_name_cn": "交通路网", "risk_level": "medium"},
            note="现场核实", created_at=None,
        )
    ]
    analysis = SimpleNamespace(
        patches=[{"id": 7, "from_id": 4, "from_name_cn": "自然植被", "to_id": 1, "to_name_cn": "人工建成区", "risk_level": "high"}],
        patch_corrections=corrections,
    )
    patch = ChangeAuditService.effective_patches(analysis)[0]
    assert patch["from_name_cn"] == "农业与耕地"
    assert patch["risk_level"] == "medium"
    assert patch["auto_from_name_cn"] == "自然植被"
    assert patch["auto_risk_level"] == "high"
    assert patch["corrected"] is True


def test_project_asset_keys_include_regulatory_documents():
    project = SimpleNamespace(
        analyses=[], analysis_jobs=[], governance_cases=[],
        land_assets=[SimpleNamespace(regulatory_documents=[
            SimpleNamespace(object_key="documents/permit.pdf"),
            SimpleNamespace(object_key=None),
        ])],
    )
    assert ChangeAuditService.project_asset_keys(project) == {"documents/permit.pdf"}
