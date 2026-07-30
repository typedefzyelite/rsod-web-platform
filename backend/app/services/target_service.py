"""从 metadata 加载土地利用类别列表。"""
import json
from pathlib import Path

from app.config import settings
from app.models.schemas import TargetItem
from app.services.platform.model_registry_service import resolve_active_paths

# 与 UCMerced 21 类说明（metadata 无 description 时的默认文案）
DEFAULT_DESCRIPTIONS: dict[str, str] = {
    "background": "未归入其他地类的背景或未标注区域",
    "bareland": "裸土、裸岩与低覆盖地表",
    "rangeland": "草地、牧场与低矮自然植被",
    "developed_space": "广场、硬化地表等人工开发区域",
    "road": "道路与交通通行地表",
    "tree": "乔木、林地及高大植被覆盖区域",
    "water": "河流、湖泊、水库等水体",
    "agriculture": "农田、耕地与农业生产区域",
    "building": "独立建筑及建筑物覆盖区域",
    "agricultural": "农田、耕作区等",
    "airplane": "机场停放飞机等",
    "baseball_diamond": "棒球钻石场地",
    "beach": "沙滩与滨海区域",
    "buildings": "城市或乡村建筑群",
    "chaparral": "低矮灌木覆盖区域",
    "dense_residential": "高密度居住区",
    "forest": "树木密集覆盖区域",
    "freeway": "快速交通干道",
    "golf_course": "高尔夫场地",
    "harbor": "港湾及码头区域",
    "intersection": "道路交叉区域",
    "medium_residential": "中等密度居住区",
    "mobile_home_park": "活动房屋或营地区域",
    "overpass": "高架与跨线桥区域",
    "parking_lot": "停车设施区域",
    "river": "河道及沿线水域",
    "runway": "机场跑道区域",
    "sparse_residential": "低密度居住区",
    "storage_tanks": "油罐或储罐设施",
    "tennis_court": "网球运动场地",
}


def _active_metadata_dir() -> Path:
    active = resolve_active_paths() or {}
    experiment_path = (
        active.get("experiment_record_path")
        or settings.segformer_experiment_record_path
    )
    if experiment_path:
        exp_path = Path(experiment_path)
        if exp_path.is_file():
            try:
                record = json.loads(exp_path.read_text(encoding="utf-8"))
                configured = record.get("metadata_dir")
                if configured:
                    metadata_path = Path(configured)
                    if not metadata_path.is_absolute():
                        metadata_path = exp_path.parent / metadata_path
                    if metadata_path.is_dir():
                        return metadata_path
            except json.JSONDecodeError:
                pass
    return Path(settings.segformer_metadata_dir)


def load_target_list() -> list[TargetItem]:
    meta_dir = _active_metadata_dir()
    class_to_idx_path = meta_dir / "class_to_idx.json"
    names_cn_path = meta_dir / "class_names_cn.json"

    if class_to_idx_path.exists():
        class_to_idx = json.loads(class_to_idx_path.read_text(encoding="utf-8"))
        names_cn = {}
        if names_cn_path.exists():
            names_cn = json.loads(names_cn_path.read_text(encoding="utf-8"))
        items: list[TargetItem] = []
        for name, idx in sorted(class_to_idx.items(), key=lambda x: x[1]):
            items.append(
                TargetItem(
                    id=int(idx),
                    name=name,
                    chinese_name=names_cn.get(name, name),
                    description=DEFAULT_DESCRIPTIONS.get(name, "土地利用类别"),
                )
            )
        return items

    return _build_hardcoded_targets()


def _build_hardcoded_targets() -> list[TargetItem]:
    return [
        TargetItem(
            id=i,
            name=name,
            chinese_name=cn,
            description=DEFAULT_DESCRIPTIONS.get(name, ""),
        )
        for i, (name, cn) in enumerate(
            [
                ("agricultural", "耕地/农业用地"),
                ("airplane", "飞机"),
                ("baseball_diamond", "棒球场"),
                ("beach", "海滩"),
                ("buildings", "建筑物"),
                ("chaparral", "灌木林地"),
                ("dense_residential", "密集住宅区"),
                ("forest", "林地"),
                ("freeway", "高速公路"),
                ("golf_course", "高尔夫球场"),
                ("harbor", "港口"),
                ("intersection", "十字路口"),
                ("medium_residential", "中等密度住宅"),
                ("mobile_home_park", "活动房屋区"),
                ("overpass", "立交桥"),
                ("parking_lot", "停车场"),
                ("river", "河流"),
                ("runway", "跑道"),
                ("sparse_residential", "稀疏住宅区"),
                ("storage_tanks", "储罐"),
                ("tennis_court", "网球场"),
            ]
        )
    ]
