from __future__ import annotations

import logging

import torch.nn as nn

logger = logging.getLogger(__name__)


class SimpleSegFormer(nn.Module):
    """SegFormer 语义分割模型包装。

    当前项目的单图分析功能要求加载本地训练好的 SegFormer 权重，
    因此这里改为：
    - 仅使用 transformers 的 SegFormer 结构
    - 基于本地代码离线构造 b0 配置
    - 不再调用 HuggingFace `from_pretrained(...)` 触发联网下载
    - 当 transformers 缺失时直接抛出明确错误，而不是退回 CNN fallback
    """

    def __init__(self, num_classes: int = 21, use_transformers: bool = True):
        super().__init__()
        self.num_classes = num_classes
        self.use_transformers = use_transformers

        if not use_transformers:
            raise RuntimeError(
                "The current project SegFormer inference requires transformers-based "
                "model construction. Please enable `use_transformers` and ensure the "
                "`transformers` package is installed."
            )

        self._build_transformers_model()

    def _build_transformers_model(self) -> None:
        """离线构造与训练权重兼容的 SegFormer-B0 模型结构。"""
        try:
            from transformers import SegformerConfig, SegformerForSemanticSegmentation
        except Exception as exc:
            raise RuntimeError(
                "Failed to import transformers. The configured SegFormer weights were "
                "trained with HuggingFace SegFormer and cannot be loaded by the old "
                "CNN fallback. Please install `transformers` in the backend runtime "
                "environment."
            ) from exc

        config = SegformerConfig(
            num_labels=self.num_classes,
            num_channels=3,
            num_encoder_blocks=4,
            depths=[2, 2, 2, 2],
            sr_ratios=[8, 4, 2, 1],
            hidden_sizes=[32, 64, 160, 256],
            patch_sizes=[7, 3, 3, 3],
            strides=[4, 2, 2, 2],
            num_attention_heads=[1, 2, 5, 8],
            mlp_ratios=[4, 4, 4, 4],
            hidden_act="gelu",
            hidden_dropout_prob=0.0,
            attention_probs_dropout_prob=0.0,
            classifier_dropout_prob=0.1,
            initializer_range=0.02,
            drop_path_rate=0.1,
            layer_norm_eps=1e-6,
            decoder_hidden_size=256,
            semantic_loss_ignore_index=255,
        )

        self.model = SegformerForSemanticSegmentation(config)
        logger.info(
            "Initialized SegFormer-B0 model from local config (offline mode), num_classes=%s.",
            self.num_classes,
        )

    def forward(self, x):
        outputs = self.model(pixel_values=x)
        return outputs.logits
