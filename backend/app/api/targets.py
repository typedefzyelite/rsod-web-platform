from fastapi import APIRouter

from app.models.schemas import TargetItem, TargetListResponse

router = APIRouter(prefix="/targets", tags=["targets"])


@router.get("/list", response_model=TargetListResponse)
async def get_target_list():
    targets = [
        TargetItem(
            id=0,
            name="airplane",
            chinese_name="飞机",
            description="固定翼飞机、直升机等",
        ),
        TargetItem(
            id=1,
            name="oil_tank",
            chinese_name="油罐",
            description="储油罐、化工罐等",
        ),
        TargetItem(
            id=2,
            name="playground",
            chinese_name="操场",
            description="运动场、操场等",
        ),
        TargetItem(
            id=3,
            name="building",
            chinese_name="建筑物",
            description="各类建筑物",
        ),
        TargetItem(
            id=4,
            name="ship",
            chinese_name="船舶",
            description="各类船舶",
        ),
        TargetItem(
            id=5,
            name="pest",
            chinese_name="农业虫害",
            description="农作物病虫害",
        ),
    ]
    return TargetListResponse(success=True, message="获取成功", data=targets)
