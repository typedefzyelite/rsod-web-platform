"""单图土地利用分析服务。

该服务位于 API 层与 AI 推理层之间，负责：
- 解析当前激活模型路径；
- 按需懒加载 `SegFormerInference`；
- 从存储后端下载待分析图片到临时文件；
- 执行推理并上传结果图 / mask 图；
- 将推理结果组装成统一的 `DetectionResult` 响应对象。
"""

import io
import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.models.schemas import DetectionResult, SegmentationClassStat
from app.services.platform.model_registry_service import resolve_active_paths
from app.services.single_image_diagnostics import build_single_image_diagnostics
from app.storage.factory import get_storage_client
from app.storage.path_builder import PathBuilder
from app.utils.image_preview import ensure_browser_image_url


class DetectionService:
    """封装单图语义分割分析主流程的服务类。"""

    def __init__(self):
        """初始化服务状态，但不立即加载模型。"""
        self.model = None
        self._load_error: str | None = None
        self._model_path: str | None = None
        self._experiment_record_path: str | None = None
        # PyTorch 模型对象在并发推理时会显著放大内存占用，Mac CPU/MPS 尤其明显。
        # 所有入口共用同一把锁，避免单图分析和双时相分析互相抢占模型。
        self._inference_lock = threading.RLock()

    def _resolved_paths(self) -> tuple[str, str]:
        """解析当前应使用的模型权重路径和实验记录路径。"""
        active = resolve_active_paths()
        model_path = (
            active.get("model_path") if active else None
        ) or settings.segformer_model_path
        experiment_path = (
            active.get("experiment_record_path") if active else None
        ) or settings.segformer_experiment_record_path
        return model_path, experiment_path

    def reload(self) -> None:
        """切换激活模型后清空缓存，下次推理时重新加载。"""
        self.model = None
        self._load_error = None
        self._model_path = None
        self._experiment_record_path = None

    def _load_model(self):
        """按当前配置加载 SegFormer 推理器实例。"""
        model_path, experiment_path = self._resolved_paths()
        self._model_path = model_path
        self._experiment_record_path = experiment_path

        if not os.path.exists(model_path):
            self._load_error = f"模型权重不存在: {model_path}"
            return
        from app.ai.segformer_inference import SegFormerInference

        self.model = SegFormerInference(
            model_path=model_path,
            metadata_dir=settings.segformer_metadata_dir,
            experiment_record_path=experiment_path,
            device=settings.segformer_device,
            image_size=settings.segformer_image_size,
            use_transformers=settings.segformer_use_transformers,
            use_tta=settings.segformer_tta,
            overlay_alpha=settings.segformer_overlay_alpha,
            region_kmeans_clusters=settings.region_kmeans_clusters,
            region_min_area=settings.region_min_area,
            region_spatial_weight=settings.region_spatial_weight,
            region_refine_with_full_mask=settings.region_refine_with_full_mask,
        )
        self._load_error = None

    def _ensure_model(self) -> None:
        """确保模型已就绪；未加载时触发懒加载，失败则抛出运行时异常。"""
        if self.model is None and self._load_error is None:
            self._load_model()
        if self.model is None:
            raise RuntimeError(
                self._load_error or "SegFormer 模型未加载，请检查权重与 metadata 路径"
            )

    @contextmanager
    def inference_session(self):
        """串行化模型加载和推理，但不阻塞 FastAPI 的事件循环。"""
        with self._inference_lock:
            self._ensure_model()
            yield self.model

    @staticmethod
    def _save_pil_image_to_bytes(image, format_name: str = "PNG") -> bytes:
        """将 PIL 图像编码为字节流，便于统一上传到存储后端。"""
        buffer = io.BytesIO()
        image.save(buffer, format=format_name)
        return buffer.getvalue()

    def detect_single_image(
        self,
        image_object_key: str,
        original_filename: str | None = None,
        model_name: str = "segformer-ucmerced-v1",
    ) -> DetectionResult:
        """执行单图分析并返回标准化结果。

        这里串联了完整的服务层主流程：
        1. 从对象存储或本地存储下载原图到临时文件；
        2. 调用推理器获取 overlay、mask 和类别统计；
        3. 将结果图与 mask 图重新上传到存储；
        4. 组装统一的 `DetectionResult`，供 API 层直接返回。
        """
        start_time = time.time()
        detection_id = str(uuid.uuid4())
        storage = get_storage_client()

        temp_image_path = storage.download_to_temp(
            image_object_key,
            suffix=Path(original_filename or image_object_key).suffix or ".png",
        )
        result_object_key = None
        mask_object_key = None

        try:
            browser_image_url = ensure_browser_image_url(
                storage,
                image_object_key,
                source_path=temp_image_path,
            )
            with self.inference_session() as model:
                prediction = model.predict(str(temp_image_path))

            analysis_profile = build_single_image_diagnostics(
                prediction["original_image"],
                prediction["prediction"],
                prediction.get("class_stats", []),
            )

            result_object_key = PathBuilder.build_result_object_key(
                original_filename=original_filename,
                prefix="result",
            )
            overlay_bytes = self._save_pil_image_to_bytes(prediction["overlay_image"])
            storage.upload_bytes(overlay_bytes, result_object_key, content_type="image/png")

            mask_object_key = PathBuilder.build_mask_object_key(
                original_filename=original_filename
            )
            mask_bytes = self._save_pil_image_to_bytes(prediction["mask_image"])
            storage.upload_bytes(mask_bytes, mask_object_key, content_type="image/png")
        except Exception:
            # 两个输出对象不是原子上传；第二个对象失败时必须回收第一个，
            # 原始上传则由 API 层统一决定是否保留。
            for object_key in (result_object_key, mask_object_key):
                if object_key:
                    try:
                        storage.delete(object_key)
                    except Exception:
                        pass
            raise
        finally:
            # 无论推理成功与否，都尝试清理临时下载文件，避免本地临时目录不断堆积。
            try:
                Path(temp_image_path).unlink(missing_ok=True)
            except Exception:
                pass

        detection_time = time.time() - start_time
        top_class = prediction.get("top_class") or {}
        class_stats = [
            SegmentationClassStat(**item)
            for item in prediction.get("class_stats", [])
        ]

        return DetectionResult(
            detection_id=detection_id,
            image_url=browser_image_url,
            result_image_url=storage.get_url(result_object_key),
            boxes=[],
            total_objects=0,
            detection_time=round(detection_time, 3),
            model_name=model_name or prediction.get("model_version", "segformer"),
            created_at=datetime.now(),
            class_stats=class_stats,
            top_class_name=top_class.get("class_name"),
            top_class_name_cn=top_class.get("class_name_cn"),
            top_class_ratio=top_class.get("ratio"),
            mask_image_url=storage.get_url(mask_object_key),
            original_image_key=image_object_key,
            result_image_key=result_object_key,
            mask_image_key=mask_object_key,
            analysis_profile=analysis_profile,
            task_type="segmentation",
        )


# 全局单例服务：模型在首次分析时才真正加载，避免服务启动阶段被大模型初始化阻塞。
detection_service = DetectionService()
