"""Create a deterministic before/after image pair for local change-audit testing.

The output is synthetic test data derived from a real OpenEarthMap RGB tile. It is
not historical imagery and must not be used for accuracy evaluation.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter


def _default_source() -> Path:
    project_root = Path(__file__).resolve().parents[2]
    workspace_root = project_root.parent
    return (
        workspace_root
        / "backend/data/raw/openearthmap/extracted/OpenEarthMap_wo_xBD"
        / "bielefeld/images/bielefeld_5.tif"
    )


def _add_industrial_site(source: Image.Image) -> Image.Image:
    image = source.convert("RGB").copy()
    width, height = image.size
    scale_x, scale_y = width / 1000.0, height / 1000.0

    def points(values: list[tuple[int, int]]) -> list[tuple[int, int]]:
        return [(round(x * scale_x), round(y * scale_y)) for x, y in values]

    # A softly blended construction pad avoids a pasted-on rectangular border.
    site_mask = Image.new("L", image.size, 0)
    mask_draw = ImageDraw.Draw(site_mask)
    site_polygon = points([(510, 465), (835, 445), (900, 725), (550, 770), (485, 625)])
    mask_draw.polygon(site_polygon, fill=230)
    site_mask = site_mask.filter(ImageFilter.GaussianBlur(max(3, round(6 * min(scale_x, scale_y)))))

    base = np.asarray(image, dtype=np.float32)
    rng = np.random.default_rng(20260730)
    soil = np.empty_like(base)
    soil[:] = [139, 128, 105]
    noise = rng.normal(0, 10, size=base.shape[:2])[..., None]
    soil = np.clip(soil + noise, 0, 255).astype(np.uint8)
    site_layer = Image.fromarray(soil, mode="RGB").filter(ImageFilter.GaussianBlur(0.7))
    image.paste(site_layer, (0, 0), site_mask)

    draw = ImageDraw.Draw(image, "RGBA")

    # Access road and paved internal circulation.
    road = points([(475, 745), (565, 683), (655, 655), (900, 640)])
    draw.line(road, fill=(73, 76, 78, 255), width=max(12, round(25 * min(scale_x, scale_y))), joint="curve")
    draw.line(road, fill=(155, 158, 158, 190), width=max(2, round(3 * min(scale_x, scale_y))), joint="curve")
    draw.line(points([(645, 655), (640, 490)]), fill=(72, 75, 76, 255), width=max(10, round(21 * min(scale_x, scale_y))))

    # Industrial roofs with shadows and rooftop details.
    buildings = [
        (550, 505, 665, 605, (202, 210, 210, 255)),
        (690, 495, 845, 605, (181, 195, 202, 255)),
        (700, 665, 855, 730, (213, 207, 190, 255)),
    ]
    for left, top, right, bottom, color in buildings:
        x1, y1 = round(left * scale_x), round(top * scale_y)
        x2, y2 = round(right * scale_x), round(bottom * scale_y)
        shadow = max(4, round(8 * min(scale_x, scale_y)))
        draw.rounded_rectangle((x1 + shadow, y1 + shadow, x2 + shadow, y2 + shadow), radius=3, fill=(25, 29, 31, 125))
        draw.rounded_rectangle((x1, y1, x2, y2), radius=3, fill=color, outline=(91, 102, 105, 255), width=max(2, round(3 * min(scale_x, scale_y))))
        draw.line((x1 + 8, y1 + 10, x2 - 8, y1 + 10), fill=(238, 240, 235, 150), width=max(1, round(2 * scale_y)))
        unit_w = max(5, round(12 * scale_x))
        unit_h = max(3, round(7 * scale_y))
        for offset in (0.3, 0.65):
            cx = round(x1 + (x2 - x1) * offset)
            cy = round(y1 + (y2 - y1) * 0.5)
            draw.rectangle((cx - unit_w, cy - unit_h, cx + unit_w, cy + unit_h), fill=(92, 105, 109, 210))

    # Parking lot markings and a few vehicles provide strong developed-space cues.
    lot = tuple(round(v * s) for v, s in zip((535, 625, 625, 705), (scale_x, scale_y, scale_x, scale_y)))
    draw.rectangle(lot, fill=(75, 78, 79, 255), outline=(55, 58, 59, 255), width=max(2, round(3 * scale_x)))
    for index in range(6):
        x = round((545 + index * 13) * scale_x)
        draw.line((x, round(635 * scale_y), x, round(695 * scale_y)), fill=(230, 224, 194, 210), width=max(1, round(scale_x)))
    for index, color in enumerate(((224, 224, 220, 255), (50, 83, 120, 255), (184, 52, 43, 255))):
        x = round((549 + index * 25) * scale_x)
        y = round(650 * scale_y)
        draw.rounded_rectangle((x, y, x + round(8 * scale_x), y + round(18 * scale_y)), radius=2, fill=color)

    # Slight sharpening restores aerial-photo texture after compositing.
    return ImageEnhance.Sharpness(image).enhance(1.15)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a synthetic before/after audit demo pair")
    parser.add_argument("--source", type=Path, default=_default_source())
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "demo/change_audit_test_pair",
    )
    args = parser.parse_args()

    if not args.source.is_file():
        raise SystemExit(f"Source image not found: {args.source}")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(args.source) as opened:
        before = opened.convert("RGB")
    after = _add_industrial_site(before)

    before_path = args.output_dir / "same_area_before_2024.png"
    after_path = args.output_dir / "same_area_after_2026_synthetic.png"
    before.save(before_path, format="PNG", optimize=True)
    after.save(after_path, format="PNG", optimize=True)
    print(before_path)
    print(after_path)


if __name__ == "__main__":
    main()
