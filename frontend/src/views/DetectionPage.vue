<template>
  <div class="detection-workspace">
    <!-- 顶部控制栏 -->
    <div class="control-bar">
      <div class="control-left">
        <div class="model-picker">
          <span class="model-label">分析方案</span>
          <el-select v-model="selectedModel" class="model-select" :loading="modelsLoading" :disabled="isDetecting">
            <el-option
              v-for="m in modelOptions"
              :key="m.id"
              :label="m.available ? m.name : `${m.name}（不可用）`"
              :value="m.id"
              :disabled="!m.available"
            />
          </el-select>
        </div>
        <div class="mode-tabs">
          <button
            v-for="mode in compareModes"
            :key="mode.key"
            class="mode-tab"
            :class="{ active: compareMode === mode.key }"
            @click="compareMode = mode.key"
          >
            <el-icon :size="14"><component :is="mode.icon" /></el-icon>
            {{ mode.name }}
          </button>
        </div>
      </div>
      <div class="control-right">
        <el-button class="btn-outline" :disabled="isDetecting || !selectedModelAvailable" @click="handleRedetect">
          <el-icon><Refresh /></el-icon>
          {{ detectionResult ? '分析另一张' : '选择影像' }}
        </el-button>
        <el-button class="btn-neon" :disabled="!detectionResult || isDetecting" @click="handleViewReport">查看分类报告</el-button>
      </div>
    </div>

    <!-- 上传区域 -->
    <div class="upload-zone">
      <div
        v-for="tab in functionTabs"
        :key="tab.key"
        class="upload-trigger"
        :class="{ active: activeTab === tab.key, disabled: isDetecting || !selectedModelAvailable }"
        :data-key="tab.key"
        @click="handleTabClick(tab.key)"
      >
        <input
          type="file"
          :accept="tab.accept"
          :multiple="tab.multiple"
          class="file-input"
          :disabled="isDetecting || !selectedModelAvailable"
          @change="handleFileChange($event, tab.key)"
          @click.stop
          ref="fileInputs"
        />
        <div class="trigger-icon">
          <el-icon :size="22"><component :is="tab.icon" /></el-icon>
        </div>
        <span class="trigger-name">{{ isDetecting ? '正在分析' : tab.name }}</span>
        <small>{{ selectedModelAvailable ? 'PNG / JPEG / WebP / TIFF，最大 200MB' : '当前分析模型不可用' }}</small>
      </div>
      <div v-if="selectedFile" class="file-summary">
        <div><b>{{ selectedFile.name }}</b><span>{{ formatBytes(selectedFile.size) }}</span></div>
        <span>{{ selectedFile.width ? `${selectedFile.width} × ${selectedFile.height} px` : '尺寸由后端读取' }}</span>
      </div>
    </div>

    <section v-if="detectionResult" class="summary-cards">
      <article><span>主导地类</span><strong>{{ detectionResult.top_class_name_cn || '暂无' }}</strong><small>{{ formatRatio(detectionResult.top_class_ratio) }}</small></article>
      <article><span>景观多样性</span><strong>{{ formatIndex(analysisProfile?.landscape?.landscape_diversity) }}</strong><small>0 单一 · 1 多样</small></article>
      <article><span>空间斑块</span><strong>{{ formatNumber(analysisProfile?.landscape?.patch_count) }}</strong><small>{{ formatNumber(analysisProfile?.landscape?.patches_per_megapixel, 1) }} 个 / 百万像素</small></article>
      <article :class="analysisProfile?.quality?.status === 'warning' ? 'warning' : 'success'"><span>影像质量门禁</span><strong>{{ analysisProfile?.quality?.status === 'warning' ? '需复核' : '通过' }}</strong><small>{{ analysisProfile?.quality?.issues?.length || 0 }} 项质量提示</small></article>
    </section>

    <!-- 主画布区 -->
    <div class="canvas-layout">
      <!-- 图像查看器 -->
      <div class="image-viewer">
        <div class="viewer-header">
          <span class="viewer-title">
            <el-icon><Picture /></el-icon>
            单期影像诊断画布
          </span>
          <span class="viewer-badge" v-if="detectionResult">
            <el-icon><Check /></el-icon>
            分析完成 · {{ detectionResult.class_stats?.length || 0 }} 个类别
          </span>
        </div>

        <div class="viewer-content" v-loading="isDetecting" element-loading-text="正在执行语义分割与空间诊断…">
          <template v-if="!detectionResult">
            <div class="viewer-empty">
              <el-icon :size="48" class="empty-icon"><Monitor /></el-icon>
              <p class="empty-title">上传影像开始分析</p>
              <p class="empty-desc">上传后将生成完整地类图、影像质量门禁和景观空间结构指标</p>
            </div>
          </template>
          <template v-else>
            <div v-if="compareMode === 'side'" class="compare-grid side">
              <div class="compare-frame">
                <img :src="originalImage" alt="原始图片" class="compare-img" />
                <div class="frame-label">
                  <span class="label-dot original" />
                  原始影像
                </div>
              </div>
              <div class="compare-frame">
                <img :src="resultImage" alt="分类结果" class="compare-img" />
                <div class="frame-label">
                  <span class="label-dot result" />
                  分类结果
                </div>
                <div class="frame-badge">
                  <el-icon :size="12"><Check /></el-icon>
                  {{ detectionResult.detection_time }}s
                </div>
              </div>
            </div>
            <div v-else-if="compareMode === 'overlay'" class="overlay-frame">
              <img :src="originalImage" alt="原始影像" class="compare-img" />
              <img :src="resultImage" alt="分类叠加结果" class="compare-img overlay-result" :style="{ opacity: overlayOpacity / 100 }" />
              <div class="frame-label"><span class="label-dot result" />原图与分类结果叠加</div>
              <div class="opacity-control" @pointerdown.stop>
                <span>分类透明度</span>
                <input v-model.number="overlayOpacity" type="range" min="0" max="100" step="5" />
                <b>{{ overlayOpacity }}%</b>
              </div>
            </div>
            <div v-else class="mask-frame">
              <img :src="maskImage" alt="纯分类掩膜" class="compare-img" />
              <div class="frame-label"><span class="label-dot result" />纯分类掩膜</div>
            </div>
          </template>
        </div>
      </div>

      <!-- 侧边结果面板 -->
      <aside class="results-panel">
        <!-- 结果明细 -->
        <div class="panel-section">
          <h4 class="section-heading">
            <el-icon :size="14"><List /></el-icon>
            结果明细
          </h4>

          <div v-if="!detectionResult || !detectionResult.class_stats?.length" class="section-empty">
            <el-icon :size="32"><CircleCheck /></el-icon>
            <p>暂未生成分类结果</p>
          </div>
          <div v-else class="result-items">
            <div
              v-for="item in detectionResult.class_stats"
              :key="`${item.class_id}-${item.class_name}`"
              class="result-item"
            >
              <div class="item-left">
                <span
                  class="item-color"
                  :style="{ backgroundColor: item.color }"
                ></span>
                <div class="item-texts">
                  <span class="item-name">{{ item.class_name_cn }}</span>
                  <span class="item-subname">{{ item.class_name }}</span>
                </div>
              </div>
              <span class="item-conf">
                {{ formatRatio(item.ratio) }}
              </span>
              <span class="item-bar"><i :style="{ width: `${Math.min(100, Number(item.ratio || 0) * 100)}%`, backgroundColor: item.color }" /></span>
            </div>
          </div>
        </div>

        <!-- 分析信息 -->
        <div class="panel-section">
          <h4 class="section-heading">
            <el-icon :size="14"><Grid /></el-icon>
            分析信息
          </h4>
          <div class="model-info-grid">
            <div class="info-row">
              <span class="info-key">分析方式</span>
              <span class="info-val">土地利用语义分割</span>
            </div>
            <div class="info-row">
              <span class="info-key">识别类别</span>
              <span class="info-val mono">{{ detectionResult ? `${detectionResult.class_stats?.length || 0} 类` : '—' }}</span>
            </div>
            <div class="info-row">
              <span class="info-key">耗时</span>
              <span class="info-val mono">
                {{ detectionResult ? detectionResult.detection_time + 's' : '—' }}
              </span>
            </div>
            <div class="info-row"><span class="info-key">影像尺寸</span><span class="info-val mono">{{ analysisProfile?.landscape ? `${analysisProfile.landscape.width} × ${analysisProfile.landscape.height}` : '—' }}</span></div>
            <div class="info-row"><span class="info-key">边界密度</span><span class="info-val mono">{{ formatIndex(analysisProfile?.landscape?.boundary_density) }}</span></div>
          </div>
        </div>

        <!-- 确定性诊断 -->
        <div class="panel-section">
          <h4 class="section-heading">
            <el-icon :size="14"><ChatDotRound /></el-icon>
            诊断发现
          </h4>
          <div v-if="analysisProfile?.findings?.length" class="finding-list">
            <div v-for="finding in analysisProfile.findings" :key="finding.code" class="finding-item" :class="finding.severity">
              <span>{{ finding.severity === 'warning' ? '!' : '✓' }}</span><p>{{ finding.message }}</p>
            </div>
          </div>
          <p v-else class="section-note">
            <template v-if="!detectionResult">
              上传后系统会检查亮度、动态范围、清晰度、地类主导度和空间破碎度。
            </template>
            <template v-else>
              当前结果来自旧版记录，尚未包含空间诊断指标，可重新分析生成。
            </template>
          </p>
        </div>
      </aside>
    </div>

    <section v-if="analysisProfile" class="diagnostic-details">
      <article class="diagnostic-panel">
        <div class="detail-heading"><div><h3>影像质量指标</h3><p>所有提示均由固定阈值触发，可复核原始数值。</p></div><el-tag :type="analysisProfile.quality.status === 'warning' ? 'warning' : 'success'">{{ analysisProfile.quality.status === 'warning' ? '建议人工复核' : '质量门禁通过' }}</el-tag></div>
        <div class="quality-grid">
          <div><span>平均亮度</span><strong>{{ formatRatio(analysisProfile.quality.brightness) }}</strong></div>
          <div><span>灰度对比度</span><strong>{{ formatRatio(analysisProfile.quality.contrast) }}</strong></div>
          <div><span>动态范围</span><strong>{{ formatRatio(analysisProfile.quality.dynamic_range) }}</strong></div>
          <div><span>暗像素占比</span><strong>{{ formatRatio(analysisProfile.quality.dark_pixel_ratio) }}</strong></div>
          <div><span>高亮像素占比</span><strong>{{ formatRatio(analysisProfile.quality.bright_pixel_ratio) }}</strong></div>
          <div><span>边缘能量</span><strong>{{ formatMetric(analysisProfile.quality.edge_energy, 6) }}</strong></div>
        </div>
      </article>

      <article class="diagnostic-panel">
        <div class="detail-heading"><div><h3>地类空间结构</h3><p>按像素量排序；斑块仅统计超过最小噪声阈值的八邻域连通区域。</p></div><small>最小 {{ formatNumber(analysisProfile.landscape.minimum_patch_pixels) }} 像素</small></div>
        <div class="structure-table-wrap">
          <table class="structure-table">
            <thead><tr><th>地类</th><th>像素量</th><th>占比</th><th>连通斑块</th><th>最大斑块占该类</th></tr></thead>
            <tbody>
              <tr v-for="item in landscapeClassRows" :key="item.class_id">
                <td><span class="structure-color" :style="{ backgroundColor: item.color }" />{{ item.class_name_cn }}</td>
                <td>{{ formatNumber(item.pixel_count) }}</td>
                <td>{{ formatRatio(item.ratio) }}</td>
                <td>{{ formatNumber(item.patch_count) }}</td>
                <td>{{ formatRatio(item.largest_patch_ratio) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </section>
  </div>
</template>

<script setup>
// 土地利用分析主页面：负责模型选择、图片上传、调用后端分析接口、
// 展示原图与分类结果，并将最近一次分析结果缓存到 sessionStorage 供报告页复用。
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Picture,
  Monitor,
  Check,
  Grid,
  List,
  CircleCheck,
  ChatDotRound,
  Refresh,
  Minus,
} from '@element-plus/icons-vue'
import { detectSingleImage, getModelList } from '../api/detection'
import { buildStaticUrl } from '../utils/staticUrl'

const router = useRouter()

// 页面核心状态：包括当前模型、模型列表、当前分析模式与最近一次分析结果。
const selectedModel = ref('segformer-ucmerced-v1')
const modelOptions = ref([])
const modelsLoading = ref(false)
const activeTab = ref('single')
const compareMode = ref('side')
const overlayOpacity = ref(55)
const originalImage = ref('')
const resultImage = ref('')
const maskImage = ref('')
const detectionResult = ref(null)
const isDetecting = ref(false)
const selectedFile = ref(null)

const analysisProfile = computed(() => detectionResult.value?.analysis_profile || null)
const landscapeClassRows = computed(() => {
  const stats = new Map((detectionResult.value?.class_stats || []).map(item => [Number(item.class_id), item]))
  return (analysisProfile.value?.landscape?.class_structures || []).map(item => ({
    ...item,
    ratio: item.pixel_count / Math.max(1, analysisProfile.value.landscape.total_pixels),
    color: stats.get(Number(item.class_id))?.color || '#808080',
  }))
})
const selectedModelAvailable = computed(() => {
  const selected = modelOptions.value.find(item => item.id === selectedModel.value)
  return Boolean(selected?.available)
})

const compareModes = [
  { key: 'side', name: '并排对比', icon: Minus },
  { key: 'overlay', name: '透明叠加', icon: Picture },
  { key: 'mask', name: '纯掩膜', icon: Grid },
]

const buildBackendFileUrl = buildStaticUrl

const loadModels = async () => {
  // 页面初始化时向后端请求可用模型列表，并同步默认模型。
  modelsLoading.value = true
  try {
    const res = await getModelList()
    if (res.data?.length) {
      modelOptions.value = res.data
      if (res.default_model) {
        selectedModel.value = res.default_model
      }
    }
  } catch (e) {
    console.warn('加载模型列表失败', e)
    modelOptions.value = [
      {
        id: 'segformer-ucmerced-v1',
        name: '土地利用语义分割模型',
        available: false,
        description: '请启动后端',
      },
    ]
  } finally {
    modelsLoading.value = false
  }
}

onMounted(loadModels)

const functionTabs = [
  {
    key: 'single',
    name: '单图分析',
    icon: Picture,
    accept: 'image/png,image/jpeg,image/webp,image/tiff,.tif,.tiff',
    multiple: false,
  },
]

const formatRatio = (ratio) => {
  // 将后端返回的小数占比转换为百分比文本，供结果侧栏展示。
  const numeric = Number(ratio ?? 0)
  return `${(numeric * 100).toFixed(2)}%`
}
const formatIndex = value => Number.isFinite(Number(value)) ? Number(value).toFixed(3) : '—'
const formatMetric = (value, digits = 4) => Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : '—'
const formatNumber = (value, digits = 0) => Number.isFinite(Number(value)) ? Number(value).toLocaleString('zh-CN', { maximumFractionDigits: digits }) : '—'
const formatBytes = value => {
  const bytes = Number(value || 0)
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${bytes} B`
}

const fileInputs = ref([])

const handleTabClick = (key) => {
  // 点击功能卡片时切换当前模式，并主动触发隐藏文件选择框。
  if (isDetecting.value || !selectedModelAvailable.value) return
  activeTab.value = key
  const triggers = document.querySelectorAll('.upload-trigger')
  let target = null
  triggers.forEach((t) => {
    if (t.getAttribute('data-key') === key) target = t
  })
  if (target) {
    target.querySelector('.file-input')?.click()
  }
}

const handleFileChange = async (event, tabKey) => {
  // 统一处理文件选择结果，目前仅支持单图分析入口。
  event.stopPropagation()
  event.preventDefault()
  const files = event.target.files
  if (files && files.length > 0) {
    if (tabKey === 'single') {
      const file = files[0]
      if (file.size > 200 * 1024 * 1024) {
        ElMessage.error('影像超过 200MB 限制')
      } else if (!file.type.startsWith('image/') && !/\.(tif|tiff)$/i.test(file.name)) {
        ElMessage.error('请选择 PNG、JPEG、WebP 或 TIFF 影像')
      } else {
        selectedFile.value = { name: file.name, size: file.size, width: null, height: null }
        if (!/\.tiff?$/i.test(file.name)) {
          try {
            const bitmap = await createImageBitmap(file)
            selectedFile.value.width = bitmap.width
            selectedFile.value.height = bitmap.height
            bitmap.close()
          } catch (_) {
            // Some browser-supported image codecs do not expose dimensions here.
          }
        }
        await performSingleDetection(file)
      }
    }
  }
  // 清空 input 值，保证再次选择同一文件时也能触发 change 事件。
  setTimeout(() => {
    event.target.value = ''
  }, 0)
}

const performSingleDetection = async (file) => {
  // 单图分析主流程：构造表单、请求后端、更新页面状态并缓存报告数据。
  try {
    isDetecting.value = true
    const formData = new FormData()
    formData.append('file', file)
    formData.append('model_name', selectedModel.value)
    const response = await detectSingleImage(formData)
    if (response.success && response.data) {
      originalImage.value = buildBackendFileUrl(response.data.image_url)
      detectionResult.value = response.data
      resultImage.value = buildBackendFileUrl(response.data.result_image_url)
      maskImage.value = buildBackendFileUrl(response.data.mask_image_url)
      sessionStorage.setItem('latestClassificationReport', JSON.stringify(response.data))
      ElMessage.success('语义分割与空间诊断已完成')
    } else {
      ElMessage.error(response.message || '分析失败')
    }
  } catch (error) {
    console.warn('单图分析请求失败', error)
  } finally {
    isDetecting.value = false
  }
}

const handleRedetect = () => {
  // 复用上传入口，允许用户快速重新选择文件并再次发起分析。
  if (isDetecting.value || !selectedModelAvailable.value) return
  const triggers = document.querySelectorAll('.upload-trigger')
  let target = null
  triggers.forEach((t) => {
    if (t.getAttribute('data-key') === 'single') target = t
  })
  if (target) {
    target.querySelector('.file-input')?.click()
  }
}

const handleViewReport = () => {
  // 只有在存在分析结果时才允许跳转报告页，避免空页面展示。
  if (!detectionResult.value) {
    ElMessage.warning('请先完成一次分析后再查看分类报告')
    return
  }
  router.push('/classification-report')
}
</script>

<style scoped lang="scss">
.detection-workspace {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
  max-width: 1400px;
  margin: 0 auto;
}

/* 控制栏 */
.control-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--space-3) var(--space-5);
  background: var(--glass-bg);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-lg);
  flex-wrap: wrap;
  gap: var(--space-3);
}

.control-left {
  display: flex;
  align-items: center;
  gap: var(--space-5);
}

.model-picker {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.model-label {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  font-weight: var(--font-medium);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.model-select {
  width: 180px;
}

.mode-tabs {
  display: flex;
  gap: var(--space-1);
  background: var(--bg-surface);
  border-radius: var(--radius-md);
  padding: 3px;
}

.mode-tab {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-sm);
  border: none;
  background: transparent;
  color: var(--text-tertiary);
  font-size: var(--text-xs);
  font-weight: var(--font-medium);
  cursor: pointer;
  transition: all var(--transition-base);

  &:hover {
    color: var(--text-primary);
  }

  &.active {
    background: var(--accent-soft);
    color: var(--accent-mid);
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.1);
  }
}

.control-right {
  display: flex;
  gap: var(--space-2);
}

.btn-outline {
  border-radius: var(--radius-md);
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  color: var(--text-primary);

  &:hover {
    border-color: var(--accent-border);
    color: var(--accent-mid);
  }
}

.btn-neon {
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, var(--accent-start), var(--accent-end));
  border: none;
  color: #fff;
  font-weight: var(--font-semibold);

  &:hover {
    box-shadow: 0 4px 16px var(--accent-glow);
  }
}

/* 上传区域 */
.upload-zone {
  display: flex;
  gap: var(--space-3);
  justify-content: flex-start;
  align-items: stretch;
}

.upload-trigger {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  padding: var(--space-5) var(--space-4);
  background: var(--glass-bg);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-lg);
  cursor: pointer;
  transition: all var(--transition-base);
  overflow: hidden;
  min-width: 160px;

  > small {
    color: var(--text-tertiary);
    font-size: 10px;
    text-align: center;
  }

  &.disabled {
    cursor: not-allowed;
    filter: saturate(.45);
    opacity: .7;
    transform: none;
  }

  &::before {
    content: '';
    position: absolute;
    bottom: 0;
    left: 50%;
    transform: translateX(-50%) scaleX(0);
    width: 50%;
    height: 2px;
    background: linear-gradient(90deg, var(--accent-start), var(--accent-end));
    transition: transform var(--transition-base);
  }

  &:hover {
    background: var(--bg-surface-hover);
    border-color: var(--accent-border);
    transform: translateY(-2px);
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.2);

    &::before { transform: translateX(-50%) scaleX(1); }

    .trigger-icon {
      transform: scale(1.1);
      box-shadow: 0 4px 16px var(--accent-glow);
    }
  }

  &.active {
    background: var(--accent-soft);
    border-color: var(--accent-border);
    box-shadow: 0 0 24px rgba(139, 92, 246, 0.1);

    &::before { transform: translateX(-50%) scaleX(1); }

    .trigger-icon {
      box-shadow: 0 4px 20px var(--accent-glow);
    }
  }
}

.file-summary {
  min-width: 260px;
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-5);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);

  > div { display: flex; justify-content: space-between; gap: var(--space-3); }
  b { min-width: 0; overflow: hidden; color: var(--text-primary); font-size: var(--text-sm); text-overflow: ellipsis; white-space: nowrap; }
  span { color: var(--text-tertiary); font-size: var(--text-xs); }
}

.summary-cards {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-3);

  article {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    padding: var(--space-4);
    border: 1px solid var(--glass-border);
    border-radius: var(--radius-lg);
    background: var(--glass-bg);
  }

  span, small { color: var(--text-tertiary); font-size: var(--text-xs); }
  strong { overflow: hidden; color: var(--text-primary); font-size: var(--text-xl); text-overflow: ellipsis; white-space: nowrap; }
  .warning strong { color: var(--color-warning); }
  .success strong { color: var(--color-success); }
}

.file-input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
  z-index: 10;
}

.trigger-icon {
  width: 40px;
  height: 40px;
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, var(--accent-start), var(--accent-end));
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
  transition: all var(--transition-base);
  box-shadow: 0 2px 8px var(--accent-glow);
}

.trigger-name {
  font-size: var(--text-sm);
  font-weight: var(--font-semibold);
  color: var(--text-primary);
}

/* 主画布区 */
.canvas-layout {
  display: grid;
  grid-template-columns: 1fr 320px;
  gap: var(--space-5);
  align-items: start;
}

/* 图像查看器 */
.image-viewer {
  background: var(--glass-bg);
  backdrop-filter: blur(var(--glass-blur));
  -webkit-backdrop-filter: blur(var(--glass-blur));
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-xl);
  overflow: hidden;
  box-shadow: var(--shadow-card);
}

.viewer-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.viewer-title {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
  font-weight: var(--font-semibold);
  color: var(--text-primary);
}

.viewer-badge {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  padding: var(--space-1) var(--space-3);
  border-radius: var(--radius-full);
  background: var(--color-success-soft);
  color: var(--color-success);
  font-size: var(--text-xs);
  font-weight: var(--font-medium);
}

.viewer-content {
  min-height: 480px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-5);
}

.viewer-empty {
  text-align: center;
  padding: var(--space-10) var(--space-5);
}

.empty-icon {
  color: var(--text-tertiary);
  margin-bottom: var(--space-4);
  opacity: 0.4;
}

.empty-title {
  font-size: var(--text-lg);
  font-weight: var(--font-semibold);
  color: var(--text-primary);
  margin-bottom: var(--space-2);
}

.empty-desc {
  font-size: var(--text-sm);
  color: var(--text-tertiary);
  max-width: 400px;
  margin: 0 auto;
  line-height: var(--leading-relaxed);
}

/* 对比网格 */
.compare-grid {
  display: grid;
  width: 100%;
  gap: var(--space-3);

  &.side {
    grid-template-columns: 1fr 1fr;
  }

}

.compare-frame,
.overlay-frame,
.mask-frame {
  position: relative;
  border-radius: var(--radius-lg);
  overflow: hidden;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  min-height: 430px;

  &:hover {
    border-color: var(--accent-border);
  }
}

.compare-frame { min-height: 360px; }

.overlay-frame,
.mask-frame {
  width: 100%;
  height: min(62vh, 680px);
}

.compare-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #09090b;
}

.overlay-result { position: absolute; inset: 0; transition: opacity .12s linear; }

.opacity-control {
  position: absolute;
  top: var(--space-3);
  left: 50%;
  z-index: 3;
  display: grid;
  grid-template-columns: auto minmax(100px, 190px) 42px;
  align-items: center;
  gap: var(--space-2);
  width: min(390px, calc(100% - 24px));
  padding: var(--space-2) var(--space-3);
  border: 1px solid rgba(255,255,255,.18);
  border-radius: var(--radius-full);
  background: rgba(9, 9, 11, .82);
  color: #fff;
  font-size: var(--text-xs);
  transform: translateX(-50%);
  backdrop-filter: blur(12px);

  input { width: 100%; accent-color: var(--accent-mid); }
  b { font-family: var(--font-mono); text-align: right; }
}

.frame-label {
  position: absolute;
  bottom: 0;
  inset-inline: 0;
  padding: var(--space-2) var(--space-3);
  background: linear-gradient(to top, rgba(0,0,0,0.7), transparent);
  color: #fff;
  font-size: var(--text-xs);
  font-weight: var(--font-medium);
  display: flex;
  align-items: center;
  gap: var(--space-2);
  backdrop-filter: blur(4px);
}

.label-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;

  &.original {
    background: var(--cyan-end);
    box-shadow: 0 0 6px var(--cyan-glow);
  }

  &.result {
    background: var(--accent-mid);
    box-shadow: 0 0 6px var(--accent-glow);
  }
}

.frame-badge {
  position: absolute;
  top: var(--space-3);
  right: var(--space-3);
  display: flex;
  align-items: center;
  gap: var(--space-1);
  padding: var(--space-1) var(--space-2);
  border-radius: var(--radius-full);
  background: var(--glass-bg);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--glass-border);
  color: var(--text-primary);
  font-size: var(--text-xs);
  font-weight: var(--font-medium);
  font-family: var(--font-mono);
}

/* 侧边结果面板 */
.results-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.panel-section {
  background: var(--glass-bg);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-lg);
  padding: var(--space-4);
  box-shadow: var(--shadow-card);
}

.section-heading {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
  font-weight: var(--font-semibold);
  color: var(--text-primary);
  margin-bottom: var(--space-3);
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--border-subtle);
}

.section-empty {
  text-align: center;
  padding: var(--space-6) 0;
  color: var(--text-tertiary);
  font-size: var(--text-sm);

  .el-icon {
    margin-bottom: var(--space-2);
    opacity: 0.4;
  }
}

.result-items {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  max-height: 240px;
  overflow-y: auto;
}

.result-item {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  background: var(--bg-surface);
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
}

.item-left {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}

.item-color {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  flex-shrink: 0;
  border: 1px solid rgba(0, 0, 0, 0.08);
}

.item-texts {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.item-name {
  font-size: var(--text-sm);
  color: var(--text-primary);
  font-weight: var(--font-medium);
}

.item-subname {
  font-size: var(--text-xs);
  color: var(--text-secondary);
}

.item-bar {
  grid-column: 1 / -1;
  width: 100%;
  height: 4px;
  background: var(--bg-surface-hover);
  border-radius: var(--radius-full);
  overflow: hidden;
}

.item-bar i {
  display: block;
  height: 100%;
  border-radius: inherit;
  transition: width var(--transition-slow);
}

.item-conf {
  font-size: var(--text-xs);
  font-weight: var(--font-semibold);
  color: var(--accent-mid);
  font-family: var(--font-mono);
  flex-shrink: 0;
  min-width: 52px;
  text-align: right;
}

.model-info-grid {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.info-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: var(--space-2) 0;
  border-bottom: 1px solid var(--border-subtle);

  &:last-child { border-bottom: none; }
}

.info-key {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.info-val {
  font-size: var(--text-xs);
  font-weight: var(--font-medium);
  color: var(--text-primary);

  &.mono {
    font-family: var(--font-mono);
  }
}

.section-note {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  line-height: var(--leading-relaxed);

  strong {
    color: var(--accent-mid);
    font-weight: var(--font-semibold);
  }

  code {
    font-family: var(--font-mono);
    padding: 1px 6px;
    border-radius: var(--radius-sm);
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    font-size: var(--text-xs);
  }
}

.finding-list { display: flex; flex-direction: column; gap: var(--space-2); }
.finding-item {
  display: grid;
  grid-template-columns: 22px 1fr;
  gap: var(--space-2);
  align-items: start;
  padding: var(--space-2);
  border-radius: var(--radius-md);
  background: var(--color-success-soft);
  color: var(--color-success);

  > span { display: grid; place-items: center; width: 20px; height: 20px; border-radius: 50%; border: 1px solid currentColor; font-size: 11px; font-weight: bold; }
  p { color: var(--text-secondary); font-size: var(--text-xs); line-height: 1.55; }
  &.warning { background: var(--color-warning-soft); color: var(--color-warning); }
}

.diagnostic-details { display: grid; grid-template-columns: .85fr 1.15fr; gap: var(--space-4); }
.diagnostic-panel { min-width: 0; padding: var(--space-5); border: 1px solid var(--glass-border); border-radius: var(--radius-xl); background: var(--glass-bg); box-shadow: var(--shadow-card); }
.detail-heading {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: var(--space-3);
  margin-bottom: var(--space-4);

  h3 { color: var(--text-primary); font-size: var(--text-base); }
  p, > small { margin-top: 4px; color: var(--text-tertiary); font-size: var(--text-xs); line-height: 1.55; }
}
.quality-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2);

  > div { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); padding: var(--space-3); border-radius: var(--radius-md); background: var(--bg-surface); }
  span { color: var(--text-tertiary); font-size: var(--text-xs); }
  strong { color: var(--text-primary); font-family: var(--font-mono); font-size: var(--text-sm); }
}
.structure-table-wrap { overflow-x: auto; }
.structure-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-xs);

  th, td { padding: 10px 9px; border-bottom: 1px solid var(--border-subtle); text-align: right; white-space: nowrap; }
  th { color: var(--text-tertiary); font-weight: var(--font-medium); }
  td { color: var(--text-secondary); font-family: var(--font-mono); }
  th:first-child, td:first-child { text-align: left; }
  td:first-child { color: var(--text-primary); font-family: inherit; font-weight: var(--font-medium); }
  tbody tr:last-child td { border-bottom: 0; }
}
.structure-color { display: inline-block; width: 9px; height: 9px; margin-right: 7px; border-radius: 50%; }

@media (max-width: 1024px) {
  .canvas-layout {
    grid-template-columns: 1fr;
  }

  .results-panel {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
  }

  .summary-cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .compare-frame { min-height: 300px; }
  .diagnostic-details { grid-template-columns: 1fr; }
}

@media (max-width: 640px) {
  .upload-zone {
    flex-direction: column;
  }

  .summary-cards { grid-template-columns: 1fr; }
  .compare-grid.side { grid-template-columns: 1fr; }
  .compare-frame { min-height: 280px; }
  .overlay-frame, .mask-frame { height: 55vh; min-height: 360px; }
  .quality-grid { grid-template-columns: 1fr; }

  .control-bar {
    flex-direction: column;
    align-items: stretch;
  }

  .control-left {
    flex-wrap: wrap;
  }

  .control-right {
    justify-content: stretch;

    .el-button { flex: 1; }
  }
}
</style>
