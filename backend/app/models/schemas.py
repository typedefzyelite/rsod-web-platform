from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class DetectionBox(BaseModel):
    """兼容保留：历史目标检测框结构。"""

    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float
    class_id: int
    class_name: str


class SegmentationClassStat(BaseModel):
    class_id: int
    class_name: str
    class_name_cn: str
    pixel_count: int
    ratio: float
    color: str


class DetectionResult(BaseModel):
    detection_id: str
    image_url: str
    result_image_url: str
    boxes: List[DetectionBox] = Field(default_factory=list)
    total_objects: int = 0
    detection_time: float
    model_name: str
    created_at: datetime
    class_stats: List[SegmentationClassStat] = Field(default_factory=list)
    top_class_name: Optional[str] = None
    top_class_name_cn: Optional[str] = None
    top_class_ratio: Optional[float] = None
    mask_image_url: Optional[str] = None
    original_image_key: Optional[str] = None
    result_image_key: Optional[str] = None
    mask_image_key: Optional[str] = None
    analysis_profile: Optional[dict] = None
    task_type: str = "segmentation"


class SingleDetectionResponse(BaseModel):
    success: bool
    message: str
    data: Optional[DetectionResult] = None


class HistoryItem(BaseModel):
    id: str
    image_url: str
    result_image_url: str
    total_objects: int
    created_at: datetime
    model_name: str


class HistoryResponse(BaseModel):
    success: bool
    message: str
    data: List[HistoryItem]
    total: int


class TargetItem(BaseModel):
    id: int
    name: str
    chinese_name: str
    description: Optional[str] = None


class TargetListResponse(BaseModel):
    success: bool
    message: str
    data: List[TargetItem]
