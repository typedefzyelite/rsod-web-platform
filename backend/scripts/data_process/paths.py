"""Land-use segmentation data paths (team repo standard)."""
from pathlib import Path

from app.utils.paths import Paths

BACKEND_ROOT = Paths.root()
DATA_ROOT = Paths.data()

RAW_ROOT = Paths.raw_data()
RAW_UCMERCED_IMAGES = RAW_ROOT / "UCMerced_LandUse" / "Images"
RAW_IMAGES = RAW_ROOT / "images"
RAW_MASKS = RAW_ROOT / "masks"

STAGING_ROOT = Paths.staging_data() / "prepared"
PROCESSED_ROOT = Paths.ucmerced_processed_data()
METADATA_DIR = Paths.ucmerced_metadata()

# UCMerced official 21 land-use classes
UCMERCED_CLASSES = [
    "agricultural",
    "airplane",
    "baseball_diamond",
    "beach",
    "buildings",
    "chaparral",
    "dense_residential",
    "forest",
    "freeway",
    "golf_course",
    "harbor",
    "intersection",
    "medium_residential",
    "mobile_home_park",
    "overpass",
    "parking_lot",
    "river",
    "runway",
    "sparse_residential",
    "storage_tanks",
    "tennis_court",
]

# Folder name variants in some downloads (no underscores / merged words)
FOLDER_ALIASES = {
    "baseballdiamond": "baseball_diamond",
    "denseresidential": "dense_residential",
    "golfcourse": "golf_course",
    "mediumresidential": "medium_residential",
    "mobilehomepark": "mobile_home_park",
    "parkinglot": "parking_lot",
    "sparseresidential": "sparse_residential",
    "storagetanks": "storage_tanks",
    "tenniscourt": "tennis_court",
}

CLASS_TO_ID = {name: idx for idx, name in enumerate(UCMERCED_CLASSES)}

CLASS_NAMES_CN = {
    "agricultural": "耕地/农业用地",
    "airplane": "飞机",
    "baseball_diamond": "棒球场",
    "beach": "海滩",
    "buildings": "建筑物",
    "chaparral": "灌木林地",
    "dense_residential": "密集住宅区",
    "forest": "林地",
    "freeway": "高速公路",
    "golf_course": "高尔夫球场",
    "harbor": "港口",
    "intersection": "十字路口",
    "medium_residential": "中等密度住宅",
    "mobile_home_park": "活动房屋区",
    "overpass": "立交桥",
    "parking_lot": "停车场",
    "river": "河流",
    "runway": "跑道",
    "sparse_residential": "稀疏住宅区",
    "storage_tanks": "储罐",
    "tennis_court": "网球场",
}

CLASS_COLORS = {
    "agricultural": "#d2b48c",
    "airplane": "#ff6347",
    "baseball_diamond": "#deb887",
    "beach": "#f4a460",
    "buildings": "#8b4513",
    "chaparral": "#6b8e23",
    "dense_residential": "#cd5c5c",
    "forest": "#228b22",
    "freeway": "#708090",
    "golf_course": "#32cd32",
    "harbor": "#1e90ff",
    "intersection": "#ffa500",
    "medium_residential": "#db7093",
    "mobile_home_park": "#bc8f8f",
    "overpass": "#a0522d",
    "parking_lot": "#696969",
    "river": "#4169e1",
    "runway": "#2f4f4f",
    "sparse_residential": "#e9967a",
    "storage_tanks": "#b8860b",
    "tennis_court": "#9acd32",
}

IMAGE_SUFFIXES = {".tif", ".tiff", ".jpg", ".jpeg", ".png", ".bmp"}
SPLIT_SEED = 42
TRAIN_RATIO = 0.70
VAL_RATIO = 0.15
TEST_RATIO = 0.15


def resolve_folder_to_class(folder_name: str) -> str | None:
    if folder_name in CLASS_TO_ID:
        return folder_name
    return FOLDER_ALIASES.get(folder_name)


def pick_class_folders(raw_dir: Path) -> dict[str, Path]:
    """One folder per canonical class; pick the folder with the most images."""
    from collections import defaultdict

    candidates: dict[str, list[Path]] = defaultdict(list)
    for folder in sorted(raw_dir.iterdir()):
        if not folder.is_dir():
            continue
        canonical = resolve_folder_to_class(folder.name)
        if canonical is not None:
            candidates[canonical].append(folder)

    chosen: dict[str, Path] = {}
    for canonical, folders in candidates.items():
        chosen[canonical] = max(
            folders,
            key=lambda p: sum(
                1 for f in p.iterdir() if f.suffix.lower() in IMAGE_SUFFIXES
            ),
        )
    return chosen
