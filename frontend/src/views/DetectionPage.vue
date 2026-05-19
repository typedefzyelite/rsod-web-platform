<template>
  <div class="detection-page">
    <div class="page-header">
      <div class="breadcrumb">
        <span>工作台</span>
        <span class="separator">›</span>
        <span class="active">智能检测</span>
      </div>
      <h1 class="page-title">上传遥感影像，立即识别多类目标</h1>
      <p class="page-subtitle">
        支持飞机 / 油罐 / 操场 / 建筑物 / 船舶 / 农业虫害等多目标检测
      </p>
    </div>

    <div class="model-selector">
      <el-select v-model="selectedModel" style="width: 180px">
        <el-option label="yolo11n" value="yolo11n" />
        <el-option label="pest-v1" value="pest-v1" />
        <el-option label="pest-v2" value="pest-v2" />
      </el-select>
    </div>

    <div class="function-tabs">
      <div
        v-for="tab in functionTabs"
        :key="tab.key"
        class="function-tab"
        :class="{ active: activeTab === tab.key }"
        :data-key="tab.key"
        @click="handleTabClick(tab.key)"
      >
        <input
          type="file"
          :accept="tab.accept"
          :multiple="tab.multiple"
          class="file-input"
          @change="handleFileChange($event, tab.key)"
          @click.stop
        />
        <el-icon :size="18" class="tab-icon"><component :is="tab.icon" /></el-icon>
        <div class="tab-content">
          <span class="tab-text">{{ tab.name }}</span>
          <span class="tab-desc">{{ tab.desc }}</span>
        </div>
      </div>
    </div>

    <div class="main-content">
      <div class="left-panel">
        <div class="panel-header">
          <span class="panel-title">检测预览</span>
          <el-tag
            v-if="detectionResult"
            type="success"
            effect="light"
            class="result-tag"
          >
            <el-icon class="el-icon--left"><Check /></el-icon>
            检测完成
          </el-tag>
          <el-tag v-else-if="isDetecting" type="warning" effect="light" class="result-tag">
            检测中...
          </el-tag>
        </div>

        <div class="toolbar">
          <el-button
            :class="{ active: compareMode === 'side' }"
            size="small"
            @click="compareMode = 'side'"
          >
            <el-icon><Minus /></el-icon>
            并排对比
          </el-button>
          <el-button
            :class="{ active: compareMode === 'grid' }"
            size="small"
            @click="compareMode = 'grid'"
          >
            <el-icon><Grid /></el-icon>
            栅格对比
          </el-button>
        </div>

        <div class="image-compare" :class="compareMode">
          <div class="image-card">
            <img
              v-if="originalImage"
              :src="originalImage"
              alt="原始图片"
              class="compare-image"
            />
            <div v-else class="image-placeholder">
              <el-icon :size="48"><Picture /></el-icon>
              <p>请上传图片开始检测</p>
            </div>
            <div class="image-label">原始图片</div>
          </div>
          <div class="image-card">
            <img
              v-if="resultImage"
              :src="resultImage"
              alt="检测结果"
              class="compare-image"
            />
            <div v-else class="image-placeholder">
              <el-icon :size="48"><Picture /></el-icon>
              <p>检测结果将显示于此</p>
            </div>
            <div class="image-label">检测结果</div>
            <div v-if="detectionResult" class="detection-mark"></div>
          </div>
        </div>
      </div>

      <div class="right-panel">
        <div class="info-card">
          <div class="info-item">
            <span class="info-label">检测模型</span>
            <span class="info-value">{{ selectedModel }}</span>
          </div>
          <div class="info-item">
            <span class="info-label">模型版本</span>
            <span class="info-value">v1.0.0</span>
          </div>
        </div>

        <div class="result-card">
          <div class="card-header">
            <el-icon><List /></el-icon>
            <span class="card-title">识别清单</span>
          </div>
          <div
            v-if="!detectionResult || detectionResult.total_objects === 0"
            class="empty-state"
          >
            <el-icon class="empty-icon"><CircleCheck /></el-icon>
            <p class="empty-text">未检测到目标</p>
            <p class="empty-desc">上传影像后将显示识别结果</p>
          </div>
          <div v-else class="detection-list">
            <div
              v-for="(box, index) in detectionResult.boxes"
              :key="index"
              class="detection-item"
            >
              <span class="item-name">{{ box.class_name }}</span>
              <span class="item-confidence">{{ (box.confidence * 100).toFixed(1) }}%</span>
            </div>
          </div>
        </div>

        <div class="result-card">
          <div class="card-header">
            <el-icon><ChatDotRound /></el-icon>
            <span class="card-title">AI 诊断建议</span>
          </div>
          <div class="diagnosis-content">
            <p v-if="!detectionResult">上传影像后，AI 将给出检测分析建议</p>
            <p v-else>
              检测到 {{ detectionResult.total_objects }} 个目标，耗时
              {{ detectionResult.detection_time?.toFixed?.(2) ?? detectionResult.detection_time }}s。
              模型: {{ detectionResult.model_name }}
            </p>
          </div>
        </div>

        <div class="action-buttons">
          <el-button size="default" class="btn-secondary" :disabled="isDetecting" @click="handleRedetect">
            <el-icon><Refresh /></el-icon>
            重新检测
          </el-button>
          <el-button type="primary" size="default" class="btn-primary" :disabled="!detectionResult">
            查看完整报告
          </el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { ElMessage, ElLoading } from 'element-plus'
import {
  Picture,
  Plus,
  Folder,
  Monitor,
  Check,
  Grid,
  List,
  CircleCheck,
  ChatDotRound,
  Refresh,
  Minus,
} from '@element-plus/icons-vue'
import { detectSingleImage } from '../api/detection'
import { resolveMediaUrl } from '../utils/media'

const selectedModel = ref('yolo11n')
const activeTab = ref('single')
const compareMode = ref('side')
const originalImage = ref('')
const resultImage = ref('')
const detectionResult = ref(null)
const isDetecting = ref(false)

const functionTabs = [
  {
    key: 'single',
    name: '单图检测',
    desc: '快速识别一张图片',
    icon: Picture,
    accept: 'image/*',
    multiple: false,
  },
  {
    key: 'batch',
    name: '批量检测',
    desc: '一次处理多张图片',
    icon: Plus,
    accept: 'image/*',
    multiple: true,
  },
  {
    key: 'folder',
    name: '文件夹',
    desc: '上传整个文件夹',
    icon: Folder,
    accept: 'image/*',
    multiple: true,
  },
  {
    key: 'video',
    name: '视频检测',
    desc: '上传视频自动分析',
    icon: Monitor,
    accept: 'video/*',
    multiple: false,
  },
]

const handleTabClick = (key) => {
  activeTab.value = key
  if (key !== 'single') {
    ElMessage.info('该功能将在后续版本开放，请使用单图检测')
    return
  }
  const input = document.querySelector(`.function-tab[data-key="${key}"] .file-input`)
  input?.click()
}

const handleFileChange = async (event, tabKey) => {
  event.stopPropagation()
  const files = event.target.files
  if (files?.length > 0 && tabKey === 'single') {
    await performSingleDetection(files[0])
  } else if (files?.length > 0) {
    ElMessage.info('该功能将在后续版本开放，请使用单图检测')
  }
  setTimeout(() => {
    event.target.value = ''
  }, 0)
}

const performSingleDetection = async (file) => {
  const loading = ElLoading.service({
    lock: true,
    text: '正在检测中...',
    background: 'rgba(0, 0, 0, 0.7)',
  })

  try {
    isDetecting.value = true
    detectionResult.value = null
    resultImage.value = ''

    const formData = new FormData()
    formData.append('file', file)
    formData.append('model_name', selectedModel.value)

    originalImage.value = URL.createObjectURL(file)

    const response = await detectSingleImage(formData)
    if (response.success && response.data) {
      detectionResult.value = response.data
      resultImage.value = resolveMediaUrl(response.data.result_image_url)
      if (response.data.image_url) {
        originalImage.value = resolveMediaUrl(response.data.image_url)
      }
      ElMessage.success('检测成功！')
    } else {
      ElMessage.error(response.message || '检测失败')
    }
  } catch (error) {
    console.error('检测错误:', error)
  } finally {
    isDetecting.value = false
    loading.close()
  }
}

const handleRedetect = () => {
  const input = document.querySelector('.function-tab[data-key="single"] .file-input')
  input?.click()
}
</script>

<style scoped>
.detection-page {
  width: 100%;
  position: relative;
}

.page-header {
  margin-bottom: 32px;
}

.breadcrumb {
  font-size: 14px;
  color: var(--text-secondary);
  margin-bottom: 12px;
}

.separator {
  margin: 0 6px;
}

.breadcrumb .active {
  color: var(--text-primary);
}

.page-title {
  font-size: 28px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 8px;
}

.page-subtitle {
  font-size: 14px;
  color: var(--text-secondary);
}

.model-selector {
  position: absolute;
  top: 0;
  right: 0;
  z-index: 10;
}

.function-tabs {
  display: flex;
  gap: 12px;
  margin-bottom: 24px;
}

.function-tab {
  flex: 1;
  display: flex;
  align-items: center;
  padding: 16px 20px;
  background-color: #ffffff;
  border-radius: 12px;
  cursor: pointer;
  transition: all 0.2s;
  border: 2px solid transparent;
  position: relative;
  overflow: hidden;
}

.file-input {
  position: absolute;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
  z-index: 10;
}

.function-tab:hover {
  background-color: var(--primary-light);
}

.function-tab.active {
  background-color: var(--primary-light);
  border-color: var(--primary-color);
}

.tab-icon {
  color: var(--primary-color);
  margin-right: 12px;
  flex-shrink: 0;
}

.tab-content {
  display: flex;
  flex-direction: column;
}

.tab-text {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
  line-height: 1.4;
}

.tab-desc {
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.4;
}

.main-content {
  display: flex;
  gap: 24px;
}

.left-panel {
  flex: 1;
  background-color: #ffffff;
  border-radius: 12px;
  padding: 20px;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.panel-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
}

.result-tag {
  padding: 4px 12px;
  border-radius: 20px;
  font-size: 13px;
}

.toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
}

.toolbar .el-button.active {
  background-color: var(--primary-light);
  color: var(--primary-color);
  border-color: var(--primary-color);
}

.image-compare {
  display: flex;
  gap: 16px;
  height: 320px;
}

.image-compare.grid {
  flex-wrap: wrap;
}

.image-card {
  flex: 1;
  position: relative;
  border-radius: 8px;
  overflow: hidden;
  background-color: #f9fafb;
  min-width: 0;
}

.compare-image {
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #111;
}

.image-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: var(--text-secondary);
  gap: 12px;
}

.image-label {
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  padding: 8px 12px;
  background: rgba(0, 0, 0, 0.5);
  color: #ffffff;
  font-size: 13px;
}

.detection-mark::after {
  content: '✓';
  position: absolute;
  top: 12px;
  right: 12px;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background-color: var(--primary-color);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  font-weight: bold;
}

.right-panel {
  width: 360px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  flex-shrink: 0;
}

.info-card,
.result-card {
  background-color: #ffffff;
  border-radius: 12px;
  padding: 16px;
}

.info-item {
  display: flex;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px solid var(--border-color);
}

.info-item:last-child {
  border-bottom: none;
}

.info-label {
  font-size: 13px;
  color: var(--text-secondary);
}

.info-value {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.card-header {
  display: flex;
  align-items: center;
  margin-bottom: 16px;
}

.card-header .el-icon {
  color: var(--primary-color);
  margin-right: 8px;
}

.card-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 24px 0;
}

.empty-icon {
  font-size: 48px;
  color: var(--success-color);
  margin-bottom: 12px;
}

.empty-text {
  font-size: 14px;
  font-weight: 500;
  color: var(--text-primary);
  margin-bottom: 4px;
}

.empty-desc {
  font-size: 13px;
  color: var(--text-secondary);
}

.detection-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 200px;
  overflow-y: auto;
}

.detection-item {
  display: flex;
  justify-content: space-between;
  padding: 10px 12px;
  background: var(--primary-light);
  border-radius: 8px;
}

.item-name {
  font-weight: 500;
  color: var(--text-primary);
}

.item-confidence {
  color: var(--primary-color);
  font-weight: 600;
}

.diagnosis-content {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.6;
}

.action-buttons {
  display: flex;
  gap: 12px;
}

.btn-secondary {
  flex: 1;
}

.btn-primary {
  flex: 2;
}
</style>
