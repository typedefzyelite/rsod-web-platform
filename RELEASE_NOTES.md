# LandScope OpenEarthMap 模型发布说明

本版本完成了 OpenEarthMap SegFormer-B1 模型训练、测试集评估、后端接入和跨平台部署。

## 主要内容

- 使用 OpenEarthMap 2687 对有效影像和 mask
- 区域互斥划分：1797 train / 441 val / 449 test
- SegFormer-B1，输入尺寸 512×512
- 最佳验证 mIoU：0.4962
- 测试 mIoU：0.5028
- 测试 mean Dice：0.6546
- Windows RTX 3060 CUDA 推理验证
- Windows、macOS、Linux Docker CPU 部署
- TIFF 自动生成 PNG 浏览器预览
- 保持现有前端功能和后端 API 格式兼容

## 模型文件

```text
segformer-b1_openearthmap_20260729_095812.zip
SHA256SUMS.txt
```

SHA256：

```text
67e994a605a61b31ea18f55d13c49bc7f6ee705958255e7313884e461bf4355d
```

## 注意事项

- 模型 ZIP 不应提交到普通 Git 历史。
- Docker Desktop for macOS 使用 CPU 推理，不能使用 Apple MPS。
- 原始 OpenEarthMap 数据集不包含在仓库或模型 Release 中。
- 生产环境部署前请修改默认密钥和密码。
