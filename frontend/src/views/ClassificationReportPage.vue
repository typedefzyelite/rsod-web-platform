<template>
  <div class="report-page">
    <div class="page-header">
      <div>
        <h1 class="page-title">分类报告</h1>
        <p class="page-subtitle">查看当前遥感影像的土地利用分类结果与统计信息</p>
      </div>
      <div class="header-actions">
        <el-button class="btn-outline" @click="goBack">
          返回分析页
        </el-button>
      </div>
    </div>

    <template v-if="reportData">
      <div class="report-layout">
        <section class="report-card hero-card">
          <div class="hero-grid">
            <div class="image-panel">
              <div class="panel-title">原始影像</div>
              <img :src="reportData.image_url" alt="原始影像" class="report-image" />
            </div>
            <div class="image-panel">
              <div class="panel-title">分类结果</div>
              <img :src="reportData.result_image_url" alt="分类结果" class="report-image" />
            </div>
          </div>
        </section>

        <div class="summary-grid">
          <section class="report-card stat-card">
            <div class="stat-label">主导类别</div>
            <div class="stat-value">{{ reportData.top_class_name_cn || '暂无' }}</div>
            <div class="stat-desc">{{ reportData.top_class_name || 'N/A' }}</div>
          </section>

          <section class="report-card stat-card">
            <div class="stat-label">主导占比</div>
            <div class="stat-value">{{ formatRatio(reportData.top_class_ratio) }}</div>
            <div class="stat-desc">像素面积占比</div>
          </section>

          <section class="report-card stat-card">
            <div class="stat-label">识别类别数</div>
            <div class="stat-value">{{ reportData.class_stats?.length || 0 }}</div>
            <div class="stat-desc">当前检测结果中的有效类别</div>
          </section>

          <section class="report-card stat-card">
            <div class="stat-label">分析耗时</div>
            <div class="stat-value small">{{ reportData.detection_time || 0 }}s</div>
            <div class="stat-desc">自动地类判读</div>
          </section>
        </div>

        <section v-if="analysisProfile" class="report-card">
          <div class="section-header">
            <h3>单期影像体检</h3>
            <span class="section-tip">确定性指标，不使用生成式结论</span>
          </div>
          <div class="diagnostic-grid">
            <article><span>质量门禁</span><strong :class="analysisProfile.quality?.status">{{ analysisProfile.quality?.status === 'warning' ? '需复核' : '通过' }}</strong><small>亮度 {{ formatRatio(analysisProfile.quality?.brightness) }} · 动态范围 {{ formatRatio(analysisProfile.quality?.dynamic_range) }}</small></article>
            <article><span>景观多样性</span><strong>{{ formatIndex(analysisProfile.landscape?.landscape_diversity) }}</strong><small>归一化 Shannon 指数</small></article>
            <article><span>空间斑块</span><strong>{{ formatNumber(analysisProfile.landscape?.patch_count) }}</strong><small>{{ formatNumber(analysisProfile.landscape?.patches_per_megapixel, 1) }} 个 / 百万像素</small></article>
            <article><span>分类边界密度</span><strong>{{ formatIndex(analysisProfile.landscape?.boundary_density) }}</strong><small>相邻异类像素边界占比</small></article>
          </div>
          <div class="finding-list">
            <div v-for="finding in analysisProfile.findings" :key="finding.code" :class="['finding', finding.severity]">
              <b>{{ finding.severity === 'warning' ? '需复核' : '通过' }}</b><span>{{ finding.message }}</span>
            </div>
          </div>
        </section>

        <section class="report-card">
          <div class="section-header">
            <h3>分类明细</h3>
            <span class="section-tip">按面积占比从高到低展示</span>
          </div>

          <div class="class-list">
            <div
              v-for="item in sortedClassStats"
              :key="`${item.class_id}-${item.class_name}`"
              class="class-item"
            >
              <div class="class-main">
                <span class="class-color" :style="{ backgroundColor: item.color }"></span>
                <div class="class-text">
                  <div class="class-name">{{ item.class_name_cn }}</div>
                  <div class="class-subname">{{ item.class_name }}</div>
                </div>
              </div>

              <div class="class-metrics">
                <div class="metric-value">{{ formatRatio(item.ratio) }}</div>
                <div class="metric-sub">像素 {{ formatNumber(item.pixel_count) }}</div>
              </div>
            </div>
          </div>
        </section>

        <section class="report-card">
          <div class="section-header">
            <h3>结果说明</h3>
          </div>

          <div class="meta-list">
            <div class="meta-row">
              <span class="meta-key">检测编号</span>
              <span class="meta-value mono">{{ reportData.detection_id || 'N/A' }}</span>
            </div>
            <div class="meta-row">
              <span class="meta-key">生成时间</span>
              <span class="meta-value">{{ formatDate(reportData.created_at) }}</span>
            </div>
            <div class="meta-row">
              <span class="meta-key">任务类型</span>
              <span class="meta-value">{{ reportData.task_type || 'segmentation' }}</span>
            </div>
            <div class="meta-row">
              <span class="meta-key">结果说明</span>
              <span class="meta-value">
                当前报告基于语义分割结果生成，统计值表示各地类在整幅影像中的像素占比。
              </span>
            </div>
          </div>
        </section>
      </div>
    </template>

    <section v-else class="empty-card">
      <el-empty description="暂无可查看的分类报告，请先完成一次分析" />
      <el-button type="primary" @click="goBack">前往分析页</el-button>
    </section>
  </div>
</template>

<script setup>
// 分类报告页：负责读取最近一次分析结果缓存，并以报告形式展示主导类别、
// 类别统计、生成时间和结果说明，是分析页完成推理后的二次展示页面。
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { buildStaticUrl } from '../utils/staticUrl'

const router = useRouter()
// 报告主体数据来源于分析页写入的 sessionStorage 缓存，避免刷新前再次请求后端。
const reportData = ref(null)

const raw = sessionStorage.getItem('latestClassificationReport')
if (raw) {
  try {
    const parsed = JSON.parse(raw)
    reportData.value = {
      ...parsed,
      image_url: buildStaticUrl(parsed.image_url),
      result_image_url: buildStaticUrl(parsed.result_image_url),
    }
  } catch (error) {
    console.warn('解析分类报告失败', error)
    reportData.value = null
  }
}

const sortedClassStats = computed(() => {
  // 按像素占比降序排序，确保报告中最重要的类别优先展示。
  return [...(reportData.value?.class_stats || [])].sort((a, b) => (b.ratio || 0) - (a.ratio || 0))
})
const analysisProfile = computed(() => reportData.value?.analysis_profile || null)

const formatRatio = (ratio) => {
  // 将小数占比格式化为百分比文本。
  const numeric = Number(ratio ?? 0)
  return `${(numeric * 100).toFixed(2)}%`
}

const formatNumber = (value) => {
  // 按中文数字格式输出像素计数，提升可读性。
  return Number(value ?? 0).toLocaleString('zh-CN')
}

const formatIndex = value => Number.isFinite(Number(value)) ? Number(value).toFixed(3) : '—'

const formatDate = (value) => {
  // 格式化后端返回的创建时间，空值时给出兜底文案。
  if (!value) return '未知'
  return new Date(value).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

const goBack = () => {
  // 返回分析页，便于用户重新上传影像或发起新的分析任务。
  router.push('/detection')
}
</script>

<style scoped lang="scss">
.report-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
  max-width: 1400px;
  margin: 0 auto;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: var(--space-4);
  padding: var(--space-2) 0;
}

.page-title {
  font-size: var(--text-2xl);
  font-weight: var(--font-bold);
  color: var(--text-primary);
  margin-bottom: var(--space-2);
}

.page-subtitle {
  font-size: var(--text-sm);
  color: var(--text-tertiary);
}

.header-actions {
  display: flex;
  gap: var(--space-2);
}

.btn-outline {
  border-radius: var(--radius-md);
}

.report-layout {
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
}

.report-card,
.empty-card {
  background: var(--glass-bg);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-card);
}

.report-card {
  padding: var(--space-5);
}

.empty-card {
  min-height: 360px;
  display: grid;
  place-items: center;
  padding: var(--space-8);
}

.hero-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-4);
}

.image-panel {
  background: var(--bg-surface);
  border-radius: var(--radius-lg);
  overflow: hidden;
  border: 1px solid var(--border-subtle);
}

.panel-title {
  padding: var(--space-3) var(--space-4);
  font-size: var(--text-sm);
  font-weight: var(--font-semibold);
  color: var(--text-primary);
  border-bottom: 1px solid var(--border-subtle);
}

.report-image {
  display: block;
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: contain;
  background: #09090b;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-4);
}

.stat-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.stat-label {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.stat-value {
  font-size: 28px;
  line-height: 1.2;
  font-weight: var(--font-bold);
  color: var(--accent-mid);

  &.small {
    font-size: var(--text-lg);
    word-break: break-all;
  }
}

.stat-desc {
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.diagnostic-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-3);

  article { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-4); border-radius: var(--radius-lg); background: var(--bg-surface); border: 1px solid var(--border-subtle); }
  span, small { color: var(--text-tertiary); font-size: var(--text-xs); }
  strong { color: var(--text-primary); font-size: var(--text-xl); }
  strong.warning { color: var(--color-warning); }
  strong.good { color: var(--color-success); }
}

.finding-list { display: flex; flex-direction: column; gap: var(--space-2); margin-top: var(--space-4); }
.finding { display: grid; grid-template-columns: 62px 1fr; gap: var(--space-3); padding: var(--space-3); border-radius: var(--radius-md); background: var(--color-success-soft); color: var(--color-success); font-size: var(--text-sm); }
.finding span { color: var(--text-secondary); }
.finding.warning { background: var(--color-warning-soft); color: var(--color-warning); }

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-4);

  h3 {
    font-size: var(--text-lg);
    font-weight: var(--font-semibold);
    color: var(--text-primary);
  }
}

.section-tip {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.class-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.class-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
}

.class-main {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-width: 0;
}

.class-color {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  flex-shrink: 0;
}

.class-text {
  min-width: 0;
}

.class-name {
  font-size: var(--text-sm);
  font-weight: var(--font-semibold);
  color: var(--text-primary);
}

.class-subname {
  font-size: var(--text-xs);
  color: var(--text-secondary);
}

.class-metrics {
  text-align: right;
  flex-shrink: 0;
}

.metric-value {
  font-size: var(--text-sm);
  font-weight: var(--font-semibold);
  color: var(--accent-mid);
  font-family: var(--font-mono);
}

.metric-sub {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.meta-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.meta-row {
  display: grid;
  grid-template-columns: 120px 1fr;
  gap: var(--space-4);
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--border-subtle);

  &:last-child {
    padding-bottom: 0;
    border-bottom: none;
  }
}

.meta-key {
  font-size: var(--text-sm);
  color: var(--text-tertiary);
}

.meta-value {
  font-size: var(--text-sm);
  color: var(--text-primary);
  line-height: 1.7;

  &.mono {
    font-family: var(--font-mono);
    word-break: break-all;
  }
}

@media (max-width: 1024px) {
  .hero-grid,
  .summary-grid,
  .diagnostic-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .page-header {
    flex-direction: column;
  }

  .class-item,
  .meta-row {
    grid-template-columns: 1fr;
  }

  .class-item {
    align-items: flex-start;
    flex-direction: column;
  }

  .class-metrics {
    text-align: left;
  }
}
</style>
