from pydantic import BaseModel, Field


class DatasetCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None


class TrainingTaskCreateRequest(BaseModel):
    epochs: int = Field(100, ge=1, le=200)
    batch_size: int = Field(2, ge=1, le=64)
    learning_rate: float = Field(6e-5, gt=0)
    image_size: int = Field(512, ge=64, le=1024)
    test_mode: bool = True
    name: str | None = None
    pipeline: str = Field("openearthmap_v2", pattern="^(openearthmap_v2|legacy_ucmerced)$")
    base_model: str = "nvidia/segformer-b2-finetuned-ade-512-512"
    grad_accum_steps: int = Field(4, ge=1, le=64)


class ModelRegisterRequest(BaseModel):
    run_id: str = Field(..., description="finetuned 子目录名，如 segformer_ucmerced_20260522_142858")


class ModelActivateRequest(BaseModel):
    run_id: str
    alias: str = "current-production"
