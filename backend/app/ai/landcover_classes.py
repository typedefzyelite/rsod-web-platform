"""Land-cover label definitions shared by training and inference.

OpenEarthMap uses label ids 0..8.  The model is trained on all nine official
labels so that no source annotation is discarded.  The web application keeps
its compact reporting taxonomy by merging those raw labels after inference.

The legacy UCMerced names are intentionally retained in the merge table so
older checkpoints continue to work without changing the API response shape.
"""

from __future__ import annotations


OPENEARTHMAP_CLASSES = [
    "background",
    "bareland",
    "rangeland",
    "developed_space",
    "road",
    "tree",
    "water",
    "agriculture",
    "building",
]

OPENEARTHMAP_CLASS_NAMES_CN = {
    "background": "其他/未标注",
    "bareland": "裸地",
    "rangeland": "草地/低矮植被",
    "developed_space": "人工地表",
    "road": "道路",
    "tree": "乔木/林地",
    "water": "水域",
    "agriculture": "农业用地",
    "building": "建筑物",
}

# Colors used by the web result mask. They are deliberately high contrast and
# stable across training runs; label TIFF files themselves contain integer ids.
OPENEARTHMAP_CLASS_COLORS = {
    "background": "#111827",
    "bareland": "#D2B48C",
    "rangeland": "#7CFC00",
    "developed_space": "#A855F7",
    "road": "#6B7280",
    "tree": "#166534",
    "water": "#2563EB",
    "agriculture": "#EAB308",
    "building": "#DC2626",
}


LEGACY_MERGED_CLASS_DEFINITIONS = [
    {
        "id": 0,
        "name": "built_up",
        "name_cn": "人工建成区",
        "color": "#8B5E3C",
        "members": [
            "buildings",
            "dense_residential",
            "medium_residential",
            "sparse_residential",
            "mobile_home_park",
            "storage_tanks",
            "parking_lot",
        ],
    },
    {
        "id": 1,
        "name": "transportation",
        "name_cn": "交通路网",
        "color": "#6B7280",
        "members": ["freeway", "overpass", "intersection", "runway", "airplane"],
    },
    {
        "id": 2,
        "name": "agriculture",
        "name_cn": "农业与耕地",
        "color": "#9ACD32",
        "members": ["agricultural", "golf_course", "baseball_diamond", "tennis_court"],
    },
    {
        "id": 3,
        "name": "vegetation",
        "name_cn": "自然植被",
        "color": "#228B22",
        "members": ["forest", "chaparral"],
    },
    {
        "id": 4,
        "name": "water_and_tidal_flat",
        "name_cn": "水域与滩涂",
        "color": "#3B82F6",
        "members": ["river", "harbor", "beach"],
    },
]


MERGED_CLASS_DEFINITIONS = [
    {
        "id": 0,
        "name": "other_bareland",
        "name_cn": "其他与裸地",
        "color": "#D2B48C",
        "members": ["background", "unknown", "bareland"],
    },
    {
        "id": 1,
        "name": "built_up",
        "name_cn": "人工建成区",
        "color": "#8B5E3C",
        "members": [
            "building",
            "buildings",
            "developed_space",
            "dense_residential",
            "medium_residential",
            "sparse_residential",
            "mobile_home_park",
            "storage_tanks",
            "parking_lot",
        ],
    },
    {
        "id": 2,
        "name": "transportation",
        "name_cn": "交通路网",
        "color": "#6B7280",
        "members": [
            "road",
            "freeway",
            "overpass",
            "intersection",
            "runway",
            "airplane",
        ],
    },
    {
        "id": 3,
        "name": "agriculture",
        "name_cn": "农业与耕地",
        "color": "#EAB308",
        "members": [
            "agriculture",
            "agricultural",
            "agriculture_land",
            "golf_course",
            "baseball_diamond",
            "tennis_court",
        ],
    },
    {
        "id": 4,
        "name": "vegetation",
        "name_cn": "自然植被",
        "color": "#228B22",
        "members": ["tree", "rangeland", "forest", "chaparral"],
    },
    {
        "id": 5,
        "name": "water_and_tidal_flat",
        "name_cn": "水域与滩涂",
        "color": "#3B82F6",
        "members": ["water", "river", "harbor", "beach"],
    },
]

RAW_CLASS_TO_MERGED_CLASS = {
    member: item["name"]
    for item in MERGED_CLASS_DEFINITIONS
    for member in item["members"]
}


def openearthmap_metadata() -> dict:
    """Return JSON-serialisable metadata for a nine-class training run."""

    return {
        "classes": OPENEARTHMAP_CLASSES,
        "class_to_idx": {
            name: idx for idx, name in enumerate(OPENEARTHMAP_CLASSES)
        },
        "idx_to_class": {
            str(idx): name for idx, name in enumerate(OPENEARTHMAP_CLASSES)
        },
        "class_names_cn": OPENEARTHMAP_CLASS_NAMES_CN,
        "class_colors": OPENEARTHMAP_CLASS_COLORS,
        "merged_classes": MERGED_CLASS_DEFINITIONS,
    }
