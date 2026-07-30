<template>
  <div class="audit-page">
    <header class="hero">
      <div>
        <div class="eyebrow">LandScope · 用地变化核验</div>
        <h1>多时相用地变化审计</h1>
        <p>比较同一区域前后两期遥感影像，自动计算真实变化面积、风险斑块与红线外扰动，并输出可复核证据包。</p>
      </div>
      <div class="hero-badge"><el-icon><DataAnalysis /></el-icon><span>面积 · 斑块 · 红线<br><b>双时相变化核验</b></span></div>
    </header>

    <el-alert title="前后期必须是同一地点、不同日期的两张影像。GeoTIFF 会核对地理范围并自动对齐；相邻图幅、不同地点，以及训练数据中的影像与标注图都不能作为前后期。" type="info" show-icon :closable="false" />

    <section class="overview-cards">
      <article><span>审计项目</span><strong>{{ overview.project_count }}</strong><small>已纳入管理</small></article>
      <article><span>累计分析</span><strong>{{ overview.analysis_count }}</strong><small>{{ overview.active_job_count ? `${overview.active_job_count} 个任务处理中` : '当前没有运行任务' }}</small></article>
      <article class="warning"><span>待人工复核</span><strong>{{ overview.pending_review_count }}</strong><small>需要专业人员确认</small></article>
      <article class="danger"><span>累计高风险斑块</span><strong>{{ overview.high_risk_patch_count }}</strong><small>{{ formatArea(overview.changed_area_m2) }} 累计变化</small></article>
    </section>

    <section class="workspace">
      <aside class="project-panel glass-card">
        <div class="section-title">
          <div><span class="step">01</span><h2>选择审计项目</h2></div>
          <el-button size="small" type="primary" plain @click="openCreateProject"><el-icon><Plus /></el-icon>新建</el-button>
        </div>
        <div v-if="projects.length" class="project-list">
          <button v-for="item in projects" :key="item.id" :class="['project-item', { active: selectedProject?.id === item.id }]" @click="selectProject(item)">
            <span class="project-icon"><el-icon><OfficeBuilding /></el-icon></span>
            <span><b>{{ item.name }}</b><small>{{ item.location || '未填写地点' }}</small></span>
            <el-icon class="chevron"><ArrowRight /></el-icon>
          </button>
        </div>
        <el-empty v-else description="还没有项目，先新建一个" :image-size="80" />
        <div v-if="selectedProject" class="project-summary">
          <p>{{ selectedProject.description || '暂无项目说明' }}</p>
          <el-tag :type="selectedProject.boundary_geojson ? 'success' : 'info'" size="small">
            {{ selectedProject.boundary_geojson ? '已配置项目红线' : '未配置红线（仍可分析）' }}
          </el-tag>
          <el-tag size="small" type="primary">{{ collaborationRoleLabel(selectedProject.collaboration_role) }}</el-tag>
          <div class="project-actions">
            <el-button v-if="canManageProject" size="small" @click="openEditProject">编辑项目</el-button>
            <el-button v-if="selectedProject.is_owner" size="small" type="danger" plain @click="removeProject">删除</el-button>
          </div>
          <div v-if="selectedProject.analyses?.length" class="analysis-history">
            <b>历史审计</b>
            <button v-for="item in selectedProject.analyses" :key="item.id" @click="selectAnalysis(item)">
              <span>{{ item.before_date }} → {{ item.after_date }}</span>
              <small>{{ reviewLabel(item.review_status) }} · {{ item.summary.patch_count || 0 }} 个斑块</small>
            </button>
          </div>
        </div>
      </aside>

      <main class="analysis-panel glass-card">
        <div class="section-title"><div><span class="step">02</span><h2>上传两期影像</h2></div></div>
        <el-alert v-if="!canAnalyze" title="当前项目角色为只读或复核角色，可以查看和下载结果，但不能提交影像分析。" type="info" :closable="false" style="margin-bottom:12px" />
        <div class="upload-grid">
          <label class="upload-box" :class="{ ready: beforeFile }">
            <input type="file" accept=".png,.jpg,.jpeg,.tif,.tiff" @change="setFile($event, 'before')" />
            <el-icon :size="34"><UploadFilled /></el-icon>
            <b>前期影像</b><span>{{ beforeFile?.name || '点击选择 PNG / JPG / GeoTIFF' }}</span>
            <input v-model="form.beforeDate" class="date-input" type="date" @click.stop />
          </label>
          <div class="timeline-arrow"><span>变化</span><el-icon><Right /></el-icon></div>
          <label class="upload-box" :class="{ ready: afterFile }">
            <input type="file" accept=".png,.jpg,.jpeg,.tif,.tiff" @change="setFile($event, 'after')" />
            <el-icon :size="34"><UploadFilled /></el-icon>
            <b>后期影像</b><span>{{ afterFile?.name || '点击选择 PNG / JPG / GeoTIFF' }}</span>
            <input v-model="form.afterDate" class="date-input" type="date" @click.stop />
          </label>
        </div>
        <div class="parameters">
          <label><span>普通图片空间分辨率</span><el-input-number v-model="form.pixelSize" :min="0.01" :max="100" :step="0.1" /><small>米 / 像元；GeoTIFF 会自动覆盖</small></label>
          <label><span>最小变化斑块</span><el-input-number v-model="form.minPatchArea" :min="0" :max="100000" :step="10" /><small>平方米，小斑点将被过滤</small></label>
        </div>
        <el-button class="run-button" type="primary" size="large" :loading="submitting" :disabled="!canRun || running || !canAnalyze" @click="runAudit">
          <el-icon v-if="!submitting"><Aim /></el-icon>{{ submitting ? '正在上传影像…' : (running ? '分析任务正在运行' : '开始变化审计') }}
        </el-button>
        <div v-if="activeJob" class="job-status" :class="activeJob.status">
          <div class="job-heading">
            <div><b>{{ activeJob.stage }}</b><small>{{ jobStatusLabel(activeJob.status) }} · {{ activeJob.before_filename }} → {{ activeJob.after_filename }}</small></div>
            <el-tag :type="jobTagType(activeJob.status)" size="small">{{ activeJob.progress || 0 }}%</el-tag>
          </div>
          <el-progress :percentage="activeJob.progress || 0" :status="activeJob.status === 'failed' ? 'exception' : (activeJob.status === 'completed' ? 'success' : '')" />
          <p v-if="activeJob.error_message" class="job-error">{{ activeJob.error_message }}</p>
          <el-button v-if="canAnalyze && ['failed','cancelled'].includes(activeJob.status)" size="small" type="warning" plain :loading="retrying" @click="retryJob">重新处理</el-button>
          <el-button v-if="canAnalyze && ['queued','running','cancelling'].includes(activeJob.status)" size="small" type="danger" plain :loading="cancelling" :disabled="activeJob.status==='cancelling'" @click="cancelJob">{{ activeJob.status==='cancelling'?'正在安全停止':'取消任务' }}</el-button>
          <small v-else-if="running">可以离开或刷新页面，任务进度会保留。</small>
        </div>
      </main>
    </section>

    <template v-if="result">
      <section class="result-header">
        <div><span class="step">03</span><h2>审计结论</h2><p>{{ result.before_date }} → {{ result.after_date }} · 耗时 {{ result.processing_seconds }} 秒</p></div>
        <div class="result-actions">
          <el-tag :type="reviewTagType(result.review_status)">{{ reviewLabel(result.review_status) }}</el-tag>
          <el-button v-if="canCorrect" type="warning" plain @click="sendToGovernance"><el-icon><Tickets /></el-icon>规则研判并立案</el-button>
          <el-button @click="exportPdf"><el-icon><Document /></el-icon>PDF 报告</el-button>
          <el-button type="success" @click="exportEvidence"><el-icon><Download /></el-icon>完整证据 ZIP</el-button>
        </div>
      </section>

      <section class="review-bar glass-card">
        <div><b>人工复核</b><span>{{ result.reviewed_by_name ? `最近由 ${result.reviewed_by_name} 复核` : '模型结果尚未经过人工确认' }}</span></div>
        <el-input v-model="reviewComment" placeholder="填写复核意见或整改说明" maxlength="2000" show-word-limit />
        <el-button v-if="canReview" type="success" plain @click="saveReview('approved')">确认通过</el-button>
        <el-button v-if="canReview" type="danger" plain @click="saveReview('rejected')">退回整改</el-button>
      </section>

      <section class="metrics">
        <article><span>{{ result.summary.statistics_basis === 'human_confirmed' ? '人工采用变化面积' : '变化面积' }}</span><strong>{{ formatArea(result.summary.effective_matrix_changed_area_m2 ?? result.summary.changed_area_m2) }}</strong><small>{{ pct(result.summary.effective_matrix_change_ratio ?? result.summary.change_ratio) }} 的分析区域</small></article>
        <article><span>9 类细分变化</span><strong>{{ pct(result.summary.detailed_change_ratio) }}</strong><small>{{ formatArea(result.summary.detailed_changed_area_m2) }}</small></article>
        <article class="visual"><span>视觉疑似扰动</span><strong>{{ pct(result.summary.visual_change_ratio) }}</strong><small>仅作线索，不等同用地变化</small></article>
        <article><span>人工确认有效斑块</span><strong>{{ result.summary.effective_patch_count }}</strong><small>{{ result.summary.corrected_patch_count || 0 }} 个已纠错 · {{ result.summary.dismissed_patch_count || 0 }} 个已排除</small></article>
        <article class="danger"><span>当前高风险斑块</span><strong>{{ result.summary.effective_high_risk_patch_count }}</strong><small>{{ formatArea(result.summary.effective_high_risk_area_m2) }}</small></article>
        <article class="warning"><span>红线外扰动</span><strong>{{ formatArea(result.summary.outside_boundary_area_m2) }}</strong><small>{{ selectedProject.boundary_geojson ? '已执行红线核验' : '未提供红线' }}</small></article>
      </section>

      <section class="images glass-card">
        <div class="image-card">
          <div class="image-heading"><div><h3>前期地类判读</h3><small>{{ result.before_filename }}</small></div><el-radio-group v-model="beforeImageView" size="small"><el-radio-button value="interpretation">判读图</el-radio-button><el-radio-button value="original">原图</el-radio-button></el-radio-group></div>
          <img :src="beforeImageView === 'original' ? result.before_image_url : result.before_overlay_url" alt="前期地类判读" />
          <p class="class-summary">最大地类：<b>{{ result.summary.before_top_class_name_cn || '暂无统计' }}</b><span v-if="result.summary.before_top_class_name_cn"> {{ pct(result.summary.before_top_class_ratio) }}</span></p>
          <p v-if="isSingleClassHeavy(result.summary.before_top_class_ratio)" class="class-warning">该期结果类别过于集中，请结合原图核对影像质量与判读边界。</p>
        </div>
        <div class="image-card">
          <div class="image-heading"><div><h3>后期地类判读</h3><small>{{ result.after_filename }}</small></div><el-radio-group v-model="afterImageView" size="small"><el-radio-button value="interpretation">判读图</el-radio-button><el-radio-button value="original">原图</el-radio-button></el-radio-group></div>
          <img :src="afterImageView === 'original' ? result.after_image_url : result.after_overlay_url" alt="后期地类判读" />
          <p class="class-summary">最大地类：<b>{{ result.summary.after_top_class_name_cn || '暂无统计' }}</b><span v-if="result.summary.after_top_class_name_cn"> {{ pct(result.summary.after_top_class_ratio) }}</span></p>
          <p v-if="isSingleClassHeavy(result.summary.after_top_class_ratio)" class="class-warning">该期结果类别过于集中，请结合原图核对影像质量与判读边界。</p>
        </div>
        <div class="image-card risk-image-card"><div class="image-heading"><div><h3>风险斑块定位</h3><small>点击红色或橙色框可查看并纠错</small></div></div><img :src="result.change_overlay_url" alt="风险变化斑块" @click="handleRiskImageClick" /></div>
        <div class="image-card"><div class="image-heading"><h3>视觉差异热力图</h3></div><img :src="result.visual_change_url" alt="视觉疑似变化热力图" /></div>
      </section>

      <el-alert title="双证据解释：语义变化是模型判定的地类转移；视觉疑似扰动只说明影像外观显著变化，也可能由季节、阴影或传感器差异造成，必须人工复核。" type="warning" show-icon :closable="false" />

      <section ref="workbenchRef" class="spatial-preview glass-card">
        <div class="preview-heading">
          <div><h3>空间复核工作台</h3><p>滚轮缩放、拖拽平移；切换证据图层并点击斑块进行人工纠错。</p></div>
          <el-tag v-if="result.spatial_metadata.alignment_applied" type="success">GeoTIFF 已自动对齐</el-tag>
          <el-tag v-if="result.spatial_metadata.fine_registration?.applied" type="success">精配准已校正 {{ result.spatial_metadata.fine_registration.shift_magnitude_pixels }} px</el-tag>
          <el-tag v-else-if="result.spatial_metadata.fine_registration" type="info">精配准诊断：{{ result.spatial_metadata.fine_registration.reason }}</el-tag>
        </div>
        <div class="map-toolbar">
          <el-select v-model="mapLayer" size="small" style="width: 180px">
            <el-option label="后期原始影像" value="after_original" />
            <el-option label="后期地类判读" value="after_interpretation" />
            <el-option label="语义变化斑块" value="semantic_change" />
            <el-option label="视觉差异热力图" value="visual_change" />
          </el-select>
          <el-checkbox v-model="showPatchLayer">显示斑块</el-checkbox>
          <el-checkbox-group v-model="riskFilters" size="small">
            <el-checkbox-button value="high">高风险</el-checkbox-button>
            <el-checkbox-button value="medium">中风险</el-checkbox-button>
            <el-checkbox-button value="low">低风险</el-checkbox-button>
          </el-checkbox-group>
          <span class="map-spacer" />
          <el-button size="small" @click="zoomMap(-0.25)">－</el-button>
          <span class="zoom-value">{{ Math.round(mapScale * 100) }}%</span>
          <el-button size="small" @click="zoomMap(0.25)">＋</el-button>
          <el-button size="small" @click="resetMapView">复位</el-button>
        </div>
        <div ref="previewStage" class="preview-stage" :class="{ dragging: mapDragging }" @wheel.prevent="onMapWheel" @pointerdown="startMapDrag" @pointermove="moveMapDrag" @pointerup="endMapDrag" @pointercancel="endMapDrag" @pointerleave="endMapDrag">
          <div class="map-content" :style="mapContentStyle">
            <img :src="mapImageUrl" alt="空间变化预览" draggable="false" />
            <svg ref="mapSvg" :viewBox="`0 0 ${result.spatial_metadata.width || 1} ${result.spatial_metadata.height || 1}`" preserveAspectRatio="xMidYMid meet" @pointermove="updateMapCoordinate" @click="handleMapClick">
              <g v-if="showPatchLayer"><rect v-for="patch in filteredPatches" :key="patch.id" :x="patch.pixel_bbox[0]" :y="patch.pixel_bbox[1]" :width="patch.pixel_bbox[2]" :height="patch.pixel_bbox[3]" :class="[patch.risk_level, { selected: selectedPatch?.id === patch.id, corrected: patch.corrected, dismissed: patch.dismissed }]" @pointerdown.stop @click.stop="selectPatch(patch)" /></g>
            </svg>
          </div>
          <div class="coordinate-readout">{{ mapCoordinateText }}</div>
        </div>
        <div v-if="selectedPatch" class="patch-inspector">
          <div><b>斑块 #{{ selectedPatch.id }}</b><el-tag v-if="selectedPatch.dismissed" type="info" size="small">已排除误报</el-tag><el-tag v-else-if="selectedPatch.corrected" type="success" size="small">已人工纠错</el-tag></div>
          <span>{{ selectedPatch.from_name_cn }} → {{ selectedPatch.to_name_cn }}</span><span>{{ formatArea(selectedPatch.area_m2) }}</span><span>{{ selectedPatch.risk_reason }}</span>
          <el-button v-if="canCorrect" size="small" type="primary" plain @click="openPatchCorrection">纠正判读</el-button>
        </div>
      </section>

      <section class="glass-card audit-log">
        <div class="preview-heading"><div><h3>复核与纠错记录</h3><p>所有操作均追加保存，原始判读和历史版本不会被覆盖。</p></div><el-tag type="info">{{ result.audit_timeline?.length || 0 }} 条</el-tag></div>
        <el-timeline v-if="result.audit_timeline?.length">
          <el-timeline-item v-for="event in result.audit_timeline" :key="event.id" :timestamp="formatDateTime(event.created_at)" :type="event.type === 'patch_correction' ? 'warning' : 'primary'">
            <b>{{ event.actor_name }}</b>
            <template v-if="event.type === 'patch_correction'">纠正斑块 #{{ event.patch_id }}（第 {{ event.version }} 版）：{{ event.corrected_values.from_name_cn }} → {{ event.corrected_values.to_name_cn }}，{{ riskLabel(event.corrected_values.risk_level) }}<p v-if="event.note">{{ event.note }}</p></template>
            <template v-else>将复核状态从“{{ reviewLabel(event.previous_status) }}”调整为“{{ reviewLabel(event.new_status) }}”<p v-if="event.comment">{{ event.comment }}</p></template>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="尚无人工操作记录" :image-size="64" />
      </section>

      <section class="tables-grid">
        <div class="glass-card table-card">
          <h3>{{ result.summary.statistics_basis === 'human_confirmed' ? '人工采用土地转移' : '主要土地转移' }}</h3>
          <el-table :data="changedMatrix" max-height="420" stripe>
            <el-table-column label="变化类型" min-width="190"><template #default="scope">{{ scope.row.from_name_cn }} <span class="arrow">→</span> {{ scope.row.to_name_cn }}</template></el-table-column>
            <el-table-column label="面积" width="125"><template #default="scope">{{ formatArea(scope.row.area_m2) }}</template></el-table-column>
            <el-table-column prop="pixel_count" label="像元数" width="100" />
          </el-table>
        </div>
        <div class="glass-card table-card">
          <h3>风险斑块清单</h3>
          <el-table :data="result.patches" max-height="420" stripe highlight-current-row @row-click="selectPatch">
            <el-table-column prop="id" label="#" width="52" />
            <el-table-column label="转移" min-width="170"><template #default="scope">{{ scope.row.from_name_cn }} → {{ scope.row.to_name_cn }}</template></el-table-column>
            <el-table-column label="面积" width="110"><template #default="scope">{{ formatArea(scope.row.area_m2) }}</template></el-table-column>
            <el-table-column label="风险" width="88"><template #default="scope"><el-tag :type="scope.row.risk_level === 'high' ? 'danger' : (scope.row.risk_level === 'medium' ? 'warning' : 'success')">{{ riskLabel(scope.row.risk_level) }}</el-tag></template></el-table-column>
            <el-table-column label="红线外" width="82"><template #default="scope">{{ scope.row.outside_boundary ? '是' : '否' }}</template></el-table-column>
            <el-table-column label="视觉支持" width="100"><template #default="scope">{{ pct(scope.row.visual_support_ratio) }}</template></el-table-column>
            <el-table-column label="人工状态" width="110"><template #default="scope"><el-tag :type="scope.row.dismissed ? 'info' : (scope.row.corrected ? 'success' : 'info')" size="small">{{ scope.row.dismissed ? '已排除' : (scope.row.corrected ? '已纠错' : '未纠错') }}</el-tag></template></el-table-column>
          </el-table>
        </div>
      </section>

      <section class="glass-card table-card">
        <h3>原始 9 类细分转移（补充证据）</h3>
        <el-table :data="detailedChangedMatrix" max-height="420" stripe>
          <el-table-column label="细分变化类型" min-width="240"><template #default="scope">{{ scope.row.from_name_cn }} <span class="arrow">→</span> {{ scope.row.to_name_cn }}</template></el-table-column>
          <el-table-column label="面积" width="140"><template #default="scope">{{ formatArea(scope.row.area_m2) }}</template></el-table-column>
          <el-table-column prop="pixel_count" label="像元数" width="120" />
        </el-table>
      </section>
    </template>

    <el-dialog v-model="createVisible" :title="editingProject ? '编辑审计项目' : '新建审计项目'" width="min(560px, 92vw)">
      <el-form label-position="top">
        <el-form-item label="项目名称（必填）"><el-input v-model="projectForm.name" placeholder="例如：东山矿区2026年度审计" /></el-form-item>
        <el-form-item label="地点"><el-input v-model="projectForm.location" placeholder="省 / 市 / 园区或矿区名称" /></el-form-item>
        <el-form-item label="项目说明"><el-input v-model="projectForm.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="项目红线 GeoJSON（可选）">
          <input class="geojson-file" type="file" accept=".json,.geojson" @change="loadBoundary" />
          <el-input v-model="projectForm.boundary" type="textarea" :rows="5" placeholder="可粘贴 FeatureCollection / Feature / Polygon；坐标需与 GeoTIFF 一致" />
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="createVisible = false">取消</el-button><el-button type="primary" :loading="creating" @click="saveProject">{{ editingProject ? '保存修改' : '创建项目' }}</el-button></template>
    </el-dialog>

    <el-dialog v-model="correctionVisible" title="人工纠正变化斑块" width="min(520px, 92vw)">
      <el-alert title="自动判读不会被删除；保存后会新增一条人工纠错版本，并将整份审计重新标记为待确认。" type="info" :closable="false" show-icon />
      <el-form label-position="top" class="correction-form">
        <el-form-item label="变化前地类"><el-select v-model="correctionForm.fromId" style="width: 100%"><el-option v-for="item in landClasses" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
        <el-form-item label="变化后地类"><el-select v-model="correctionForm.toId" style="width: 100%"><el-option v-for="item in landClasses" :key="item.id" :label="item.name" :value="item.id" /></el-select><small>若前后地类相同，该斑块会作为误报排除，但仍保留在历史记录中。</small></el-form-item>
        <el-form-item label="风险等级"><el-radio-group v-model="correctionForm.riskLevel"><el-radio-button value="high">高风险</el-radio-button><el-radio-button value="medium">中风险</el-radio-button><el-radio-button value="low">低风险</el-radio-button></el-radio-group></el-form-item>
        <el-form-item label="纠错依据"><el-input v-model="correctionForm.note" type="textarea" :rows="3" maxlength="2000" show-word-limit placeholder="说明观察到的影像依据或现场核实情况" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="correctionVisible = false">取消</el-button><el-button type="primary" :loading="savingCorrection" @click="savePatchCorrection">保存纠错版本</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Aim, ArrowRight, DataAnalysis, Document, Download, OfficeBuilding, Plus, Right, Tickets, UploadFilled } from '@element-plus/icons-vue'
import { cancelAnalysisJob, correctAnalysisPatch, createAuditProject, deleteAuditProject, downloadAuditPdf, downloadEvidence, getAnalysisJob, getAuditProject, listAuditProjects, retryAnalysisJob, reviewAnalysis, submitChangeAnalysis, updateAuditProject } from '../api/changeAudit'
import { ingestAnalysisSignals } from '../api/governance'
import { clampMapScale, panForZoomAnchor } from '../utils/mapViewport'
import { getErrorMessage } from '../utils/request'

const projects = ref([])
const selectedProject = ref(null)
const beforeFile = ref(null)
const afterFile = ref(null)
const running = ref(false)
const submitting = ref(false)
const retrying = ref(false)
const cancelling = ref(false)
const activeJob = ref(null)
let jobPollTimer = null
const result = ref(null)
const createVisible = ref(false)
const creating = ref(false)
const editingProject = ref(false)
const selectedPatch = ref(null)
const beforeImageView = ref('interpretation')
const afterImageView = ref('interpretation')
const reviewComment = ref('')
const correctionVisible = ref(false)
const savingCorrection = ref(false)
const mapSvg = ref(null)
const previewStage = ref(null)
const workbenchRef = ref(null)
const mapLayer = ref('after_original')
const showPatchLayer = ref(true)
const riskFilters = ref(['high', 'medium', 'low'])
const mapScale = ref(1)
const mapPan = reactive({ x: 0, y: 0 })
const mapDragging = ref(false)
const mapDidDrag = ref(false)
const mapDragStart = reactive({ x: 0, y: 0, panX: 0, panY: 0 })
const mapCoordinateText = ref('移动指针查看坐标')
const overview = reactive({ project_count: 0, analysis_count: 0, active_job_count: 0, pending_review_count: 0, high_risk_patch_count: 0, changed_area_m2: 0 })
const today = new Date()
const previous = new Date(today); previous.setFullYear(today.getFullYear() - 1)
const iso = (date) => date.toISOString().slice(0, 10)
const form = reactive({ beforeDate: iso(previous), afterDate: iso(today), pixelSize: 0.5, minPatchArea: 20 })
const projectForm = reactive({ name: '', location: '', description: '', boundary: '' })
const correctionForm = reactive({ fromId: 0, toId: 1, riskLevel: 'medium', note: '' })
const landClasses = [
  { id: 0, name: '其他与裸地' }, { id: 1, name: '人工建成区' }, { id: 2, name: '交通路网' },
  { id: 3, name: '农业与耕地' }, { id: 4, name: '自然植被' }, { id: 5, name: '水域与滩涂' },
]

const canRun = computed(() => selectedProject.value && beforeFile.value && afterFile.value && form.beforeDate && form.afterDate)
const projectRole = computed(() => selectedProject.value?.collaboration_role || 'viewer')
const canAnalyze = computed(() => ['owner', 'manager', 'analyst'].includes(projectRole.value))
const canReview = computed(() => ['owner', 'manager', 'reviewer'].includes(projectRole.value))
const canCorrect = computed(() => ['owner', 'manager', 'analyst', 'reviewer'].includes(projectRole.value))
const canManageProject = computed(() => ['owner', 'manager'].includes(projectRole.value))
const changedMatrix = computed(() => (result.value?.effective_change_matrix || result.value?.change_matrix || []).filter(row => row.from_id !== row.to_id).sort((a, b) => b.area_m2 - a.area_m2))
const detailedChangedMatrix = computed(() => (result.value?.detailed_change_matrix || []).filter(row => row.from_id !== row.to_id).sort((a, b) => b.area_m2 - a.area_m2))
const filteredPatches = computed(() => {
  const drawOrder = { low: 0, medium: 1, high: 2 }
  return (result.value?.patches || [])
    .filter(patch => riskFilters.value.includes(patch.risk_level))
    .slice()
    .sort((a, b) => {
      const selectedDifference = Number(selectedPatch.value?.id === a.id) - Number(selectedPatch.value?.id === b.id)
      if (selectedDifference) return selectedDifference
      return (drawOrder[a.risk_level] || 0) - (drawOrder[b.risk_level] || 0)
    })
})
const mapImageUrl = computed(() => ({
  after_original: result.value?.after_image_url,
  after_interpretation: result.value?.after_overlay_url,
  semantic_change: result.value?.change_overlay_url,
  visual_change: result.value?.visual_change_url,
}[mapLayer.value]))
const mapContentStyle = computed(() => ({
  transform: `translate(${mapPan.x}px, ${mapPan.y}px) scale(${mapScale.value})`,
  transformOrigin: '50% 50%',
}))
const pct = value => `${((value || 0) * 100).toFixed(2)}%`
const isSingleClassHeavy = value => Number(value || 0) >= 0.85
const formatArea = value => {
  const area = Number(value || 0)
  if (area >= 10000) return `${(area / 10000).toFixed(2)} 公顷`
  if (area >= 666.6667) return `${(area / 666.6667).toFixed(2)} 亩`
  return `${area.toFixed(2)} m²`
}
const reviewLabel = value => ({ pending: '待人工复核', approved: '复核通过', rejected: '退回整改' }[value || 'pending'])
const reviewTagType = value => ({ approved: 'success', rejected: 'danger', pending: 'warning' }[value || 'pending'])
const riskLabel = value => ({ high: '高风险', medium: '中风险', low: '低风险' }[value] || value)
const collaborationRoleLabel = value => ({ owner: '项目所有者', manager: '项目经理', analyst: '分析员', reviewer: '复核员', inspector: '巡查员', viewer: '只读成员' }[value] || '只读成员')
const formatDateTime = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : ''
const jobStatusLabel = value => ({ queued: '等待处理', running: '处理中', cancelling: '正在停止', cancelled: '已取消', completed: '已完成', failed: '处理失败' }[value] || value)
const jobTagType = value => ({ queued: 'info', running: 'primary', cancelling: 'warning', cancelled: 'info', completed: 'success', failed: 'danger' }[value] || 'info')

const stopJobPolling = () => {
  if (jobPollTimer) clearTimeout(jobPollTimer)
  jobPollTimer = null
}

const scheduleJobPoll = () => {
  stopJobPolling()
  jobPollTimer = setTimeout(pollJob, 1500)
}

const pollJob = async () => {
  if (!activeJob.value?.id) return
  const polledJobId = activeJob.value.id
  try {
    const res = await getAnalysisJob(polledJobId)
    if (activeJob.value?.id !== polledJobId) return
    activeJob.value = res.data
    if (res.data.status === 'completed') {
      running.value = false
      result.value = res.data.result
      reviewComment.value = ''
      resetMapView()
      const projectRes = await getAuditProject(res.data.project_id)
      selectedProject.value = projectRes.data
      await loadProjects()
      ElMessage.success('变化审计完成')
      return
    }
    if (res.data.status === 'failed') {
      running.value = false
      ElMessage.error(`审计失败：${res.data.error_message || '请查看任务详情'}`)
      return
    }
    if (res.data.status === 'cancelled') {
      running.value = false
      ElMessage.info('分析任务已安全取消，原始上传仍保留，可重新处理')
      return
    }
    running.value = true
    scheduleJobPoll()
  } catch (error) {
    running.value = false
    ElMessage.error(`无法获取任务状态：${getErrorMessage(error)}`)
  }
}

const restoreProjectJob = project => {
  stopJobPolling()
  const jobs = project.analysis_jobs || []
  const pending = jobs.find(job => ['queued', 'running', 'cancelling'].includes(job.status))
  const latestTerminal = ['failed', 'cancelled'].includes(jobs[0]?.status) ? jobs[0] : null
  activeJob.value = pending || latestTerminal
  running.value = Boolean(pending)
  if (pending) scheduleJobPoll()
}

const loadProjects = async () => {
  const res = await listAuditProjects()
  projects.value = res.items || []
  Object.assign(overview, res.overview || {})
  if (!selectedProject.value && projects.value.length) await selectProject(projects.value[0])
}
const selectProject = async item => {
  stopJobPolling()
  result.value = null
  selectedPatch.value = null
  const res = await getAuditProject(item.id)
  selectedProject.value = res.data
  restoreProjectJob(res.data)
}
const selectAnalysis = item => { result.value = item; reviewComment.value = item.review_comment || ''; selectedPatch.value = null; resetMapView() }
const setFile = (event, type) => {
  const file = event.target.files?.[0]
  if (!file) return
  if (file.size > 200 * 1024 * 1024) { event.target.value = ''; return ElMessage.error('单个影像不能超过 200MB') }
  if (type === 'before') beforeFile.value = file; else afterFile.value = file
}
const loadBoundary = async event => { const file = event.target.files?.[0]; if (file) projectForm.boundary = await file.text() }
const openCreateProject = () => {
  editingProject.value = false
  Object.assign(projectForm, { name: '', location: '', description: '', boundary: '' })
  createVisible.value = true
}

const saveProject = async () => {
  if (!projectForm.name.trim()) return ElMessage.warning('请填写项目名称')
  if (projectForm.boundary.trim()) { try { JSON.parse(projectForm.boundary) } catch { return ElMessage.error('红线文件不是有效的 GeoJSON') } }
  creating.value = true
  try {
    let res
    if (editingProject.value) {
      res = await updateAuditProject(selectedProject.value.id, {
        name: projectForm.name, location: projectForm.location, description: projectForm.description,
        boundary_geojson: projectForm.boundary.trim() ? JSON.parse(projectForm.boundary) : null,
      })
    } else {
      const data = new FormData()
      Object.entries({ name: projectForm.name, location: projectForm.location, description: projectForm.description, boundary_geojson: projectForm.boundary }).forEach(([key, value]) => data.append(key, value))
      res = await createAuditProject(data)
    }
    await loadProjects(); await selectProject(res.data); createVisible.value = false
    Object.assign(projectForm, { name: '', location: '', description: '', boundary: '' })
    editingProject.value = false
    ElMessage.success('审计项目已保存')
  } catch (error) { ElMessage.error(getErrorMessage(error)) } finally { creating.value = false }
}

const openEditProject = () => {
  editingProject.value = true
  Object.assign(projectForm, {
    name: selectedProject.value.name,
    location: selectedProject.value.location || '',
    description: selectedProject.value.description || '',
    boundary: selectedProject.value.boundary_geojson ? JSON.stringify(selectedProject.value.boundary_geojson, null, 2) : '',
  })
  createVisible.value = true
}

const removeProject = async () => {
  try {
    await ElMessageBox.confirm(`删除“${selectedProject.value.name}”及其全部审计记录？该操作不可撤销。`, '删除项目', { type: 'warning' })
    await deleteAuditProject(selectedProject.value.id)
    selectedProject.value = null; result.value = null
    await loadProjects()
    ElMessage.success('项目已删除')
  } catch (error) { if (error !== 'cancel') ElMessage.error(getErrorMessage(error)) }
}

const runAudit = async () => {
  if (submitting.value || running.value) return
  if (form.beforeDate >= form.afterDate) return ElMessage.warning('后期日期必须晚于前期日期')
  submitting.value = true; result.value = null
  try {
    const data = new FormData()
    data.append('before_file', beforeFile.value); data.append('after_file', afterFile.value)
    data.append('before_date', form.beforeDate); data.append('after_date', form.afterDate)
    data.append('pixel_size_m', form.pixelSize); data.append('min_patch_area_m2', form.minPatchArea)
    const res = await submitChangeAnalysis(selectedProject.value.id, data)
    activeJob.value = res.data
    running.value = true
    scheduleJobPoll()
    ElMessage.success('任务已提交，可以离开页面后稍后查看')
  } catch (error) { ElMessage.error(`提交失败：${getErrorMessage(error)}`) } finally { submitting.value = false }
}

const retryJob = async () => {
  if (!activeJob.value?.id) return
  retrying.value = true
  try {
    const res = await retryAnalysisJob(activeJob.value.id)
    activeJob.value = res.data
    running.value = true
    scheduleJobPoll()
    ElMessage.success('任务已重新提交')
  } catch (error) { ElMessage.error(`重试失败：${getErrorMessage(error)}`) } finally { retrying.value = false }
}

const cancelJob = async () => {
  if (!activeJob.value?.id || cancelling.value) return
  cancelling.value = true
  try {
    const res = await cancelAnalysisJob(activeJob.value.id)
    activeJob.value = res.data
    running.value = ['queued', 'running', 'cancelling'].includes(res.data.status)
    if (running.value) scheduleJobPoll()
    ElMessage.info(res.message)
  } catch (error) { ElMessage.error(`取消失败：${getErrorMessage(error)}`) } finally { cancelling.value = false }
}

const zoomMap = (delta, anchor = null) => {
  const stage = previewStage.value
  const oldScale = mapScale.value
  const newScale = clampMapScale(oldScale + delta)
  if (newScale === oldScale) return
  if (stage) {
    const rect = stage.getBoundingClientRect()
    const anchorX = anchor ? anchor.clientX - rect.left : rect.width / 2
    const anchorY = anchor ? anchor.clientY - rect.top : rect.height / 2
    const nextPan = panForZoomAnchor({
      panX: mapPan.x,
      panY: mapPan.y,
      oldScale,
      newScale,
      anchorX,
      anchorY,
      stageWidth: rect.width,
      stageHeight: rect.height,
    })
    if (nextPan) Object.assign(mapPan, nextPan)
  }
  mapScale.value = newScale
}
const resetMapView = () => {
  mapScale.value = 1; mapPan.x = 0; mapPan.y = 0
  mapCoordinateText.value = '移动指针查看坐标'
}
const onMapWheel = event => zoomMap(event.deltaY < 0 ? 0.2 : -0.2, event)
const startMapDrag = event => {
  if (event.button !== 0) return
  mapDragging.value = true
  mapDidDrag.value = false
  Object.assign(mapDragStart, { x: event.clientX, y: event.clientY, panX: mapPan.x, panY: mapPan.y })
  event.currentTarget.setPointerCapture?.(event.pointerId)
}
const moveMapDrag = event => {
  if (!mapDragging.value) return
  if (Math.abs(event.clientX - mapDragStart.x) + Math.abs(event.clientY - mapDragStart.y) > 5) mapDidDrag.value = true
  mapPan.x = mapDragStart.panX + event.clientX - mapDragStart.x
  mapPan.y = mapDragStart.panY + event.clientY - mapDragStart.y
}
const endMapDrag = () => { mapDragging.value = false }
const updateMapCoordinate = event => {
  const svg = mapSvg.value
  const matrix = svg?.getScreenCTM?.()
  if (!svg || !matrix) return
  const point = svg.createSVGPoint(); point.x = event.clientX; point.y = event.clientY
  const pixel = point.matrixTransform(matrix.inverse())
  const width = result.value?.spatial_metadata?.width || 1
  const height = result.value?.spatial_metadata?.height || 1
  if (pixel.x < 0 || pixel.y < 0 || pixel.x > width || pixel.y > height) return
  const transform = result.value?.spatial_metadata?.transform
  if (Array.isArray(transform) && transform.length === 6) {
    const [a, b, c, d, e, f] = transform
    const x = a * pixel.x + b * pixel.y + c
    const y = d * pixel.x + e * pixel.y + f
    mapCoordinateText.value = `${result.value.spatial_metadata.crs || '地图坐标'} · X ${x.toFixed(2)} · Y ${y.toFixed(2)}`
  } else mapCoordinateText.value = `像素 X ${pixel.x.toFixed(0)} · Y ${pixel.y.toFixed(0)}`
}
const patchAtPixel = (pixelX, pixelY) => {
  const imageWidth = result.value?.spatial_metadata?.width || 1
  const imageHeight = result.value?.spatial_metadata?.height || 1
  const tolerance = Math.max(5, Math.min(imageWidth, imageHeight) * 0.012 / Math.max(mapScale.value, 1))
  const candidates = (result.value?.patches || []).filter(patch => {
    const [x, y, width, height] = patch.pixel_bbox
    return pixelX >= x - tolerance && pixelX <= x + width + tolerance && pixelY >= y - tolerance && pixelY <= y + height + tolerance
  })
  const riskPriority = { high: 0, medium: 1, low: 2 }
  return candidates.sort((a, b) => {
    const riskDifference = (riskPriority[a.risk_level] ?? 3) - (riskPriority[b.risk_level] ?? 3)
    if (riskDifference) return riskDifference
    return (a.pixel_bbox[2] * a.pixel_bbox[3]) - (b.pixel_bbox[2] * b.pixel_bbox[3])
  })[0] || null
}
const handleMapClick = event => {
  const svg = mapSvg.value
  const matrix = svg?.getScreenCTM?.()
  if (!svg || !matrix || mapDragging.value) return
  if (mapDidDrag.value) { mapDidDrag.value = false; return }
  const point = svg.createSVGPoint(); point.x = event.clientX; point.y = event.clientY
  const pixel = point.matrixTransform(matrix.inverse())
  const patch = patchAtPixel(pixel.x, pixel.y)
  if (patch) selectPatch(patch)
}
const imagePixelFromClick = (image, event) => {
  const rect = image.getBoundingClientRect()
  const sourceWidth = result.value?.spatial_metadata?.width || image.naturalWidth || 1
  const sourceHeight = result.value?.spatial_metadata?.height || image.naturalHeight || 1
  const scale = Math.min(rect.width / sourceWidth, rect.height / sourceHeight)
  const renderedWidth = sourceWidth * scale
  const renderedHeight = sourceHeight * scale
  const offsetX = (rect.width - renderedWidth) / 2
  const offsetY = (rect.height - renderedHeight) / 2
  const x = (event.clientX - rect.left - offsetX) / scale
  const y = (event.clientY - rect.top - offsetY) / scale
  if (x < 0 || y < 0 || x > sourceWidth || y > sourceHeight) return null
  return { x, y }
}
const handleRiskImageClick = event => {
  const pixel = imagePixelFromClick(event.currentTarget, event)
  const patch = pixel ? patchAtPixel(pixel.x, pixel.y) : null
  if (!patch) return ElMessage.info('该位置没有可复核的变化斑块，请点击红色或橙色框内')
  mapLayer.value = 'semantic_change'
  showPatchLayer.value = true
  if (!riskFilters.value.includes(patch.risk_level)) riskFilters.value.push(patch.risk_level)
  selectPatch(patch, true)
}
const selectPatch = async (patch, scrollToWorkbench = false) => {
  selectedPatch.value = patch
  showPatchLayer.value = true
  if (!riskFilters.value.includes(patch.risk_level)) riskFilters.value.push(patch.risk_level)
  // 选择只更新高亮和详情，保留用户当前的缩放中心与平移位置。
  if (scrollToWorkbench) {
    await nextTick()
    workbenchRef.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}
const openPatchCorrection = () => {
  if (!selectedPatch.value) return
  Object.assign(correctionForm, {
    fromId: selectedPatch.value.from_id,
    toId: selectedPatch.value.to_id,
    riskLevel: selectedPatch.value.risk_level,
    note: selectedPatch.value.correction?.note || '',
  })
  correctionVisible.value = true
}
const savePatchCorrection = async () => {
  if (!selectedPatch.value) return
  if (!correctionForm.note.trim()) return ElMessage.warning('请填写纠错依据')
  savingCorrection.value = true
  const patchId = selectedPatch.value.id
  try {
    const res = await correctAnalysisPatch(result.value.id, patchId, {
      from_id: correctionForm.fromId, to_id: correctionForm.toId,
      risk_level: correctionForm.riskLevel, note: correctionForm.note,
    })
    result.value = res.data
    selectedPatch.value = result.value.patches.find(patch => patch.id === patchId) || null
    reviewComment.value = result.value.review_comment || ''
    correctionVisible.value = false
    const projectRes = await getAuditProject(selectedProject.value.id)
    selectedProject.value = projectRes.data
    await loadProjects()
    ElMessage.success('纠错版本已保存，审计已重新标记为待确认')
  } catch (error) { ElMessage.error(`纠错失败：${getErrorMessage(error)}`) } finally { savingCorrection.value = false }
}

const exportEvidence = async () => {
  try {
    const blob = await downloadEvidence(result.value.id)
    const url = URL.createObjectURL(blob); const link = document.createElement('a')
    link.href = url; link.download = `${selectedProject.value.name}_${result.value.before_date}_${result.value.after_date}_审计证据.zip`; link.click()
    URL.revokeObjectURL(url)
  } catch (error) { ElMessage.error(`导出失败：${getErrorMessage(error)}`) }
}

const exportPdf = async () => {
  try {
    const blob = await downloadAuditPdf(result.value.id)
    const url = URL.createObjectURL(blob); const link = document.createElement('a')
    link.href = url; link.download = `${selectedProject.value.name}_${result.value.before_date}_${result.value.after_date}_审计报告.pdf`; link.click()
    URL.revokeObjectURL(url)
  } catch (error) { ElMessage.error(`PDF 导出失败：${getErrorMessage(error)}`) }
}

const sendToGovernance = async () => {
  try {
    const response = await ingestAnalysisSignals(result.value.id)
    const count = response.data?.created_cases?.length || 0
    ElMessage.success(count ? `规则研判完成，已新建 ${count} 个治理案件` : '规则研判完成，没有新增重复案件')
  } catch (error) {
    ElMessage.error(getErrorMessage(error))
  }
}

const saveReview = async status => {
  try {
    const res = await reviewAnalysis(result.value.id, { status, comment: reviewComment.value })
    result.value = res.data
    await loadProjects()
    const projectRes = await getAuditProject(selectedProject.value.id)
    selectedProject.value = projectRes.data
    ElMessage.success('复核意见已保存')
  } catch (error) { ElMessage.error(getErrorMessage(error)) }
}

onMounted(() => loadProjects().catch(error => ElMessage.error(getErrorMessage(error))))
onBeforeUnmount(stopJobPolling)
</script>

<style scoped lang="scss">
.audit-page { max-width: 1440px; margin: 0 auto; display: flex; flex-direction: column; gap: 24px; padding-bottom: 48px; }
.hero { display: flex; justify-content: space-between; align-items: center; gap: 24px; padding: 12px 4px; h1 { font-size: 32px; margin: 5px 0 10px; } p { max-width: 850px; } }
.eyebrow { color: var(--cyan-start); font-size: 12px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
.hero-badge { flex-shrink: 0; display: flex; gap: 12px; align-items: center; padding: 14px 18px; border: 1px solid var(--accent-border); border-radius: 16px; background: var(--accent-soft); color: var(--accent-mid); b { color: var(--text-primary); } }
.glass-card { background: var(--glass-bg); border: 1px solid var(--glass-border); border-radius: 20px; box-shadow: var(--shadow-card); backdrop-filter: blur(16px); }
.overview-cards { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; article { padding: 16px 18px; border-radius: 16px; background: var(--glass-bg); border: 1px solid var(--glass-border); display: flex; flex-direction: column; gap: 5px; } span, small { color: var(--text-tertiary); font-size: 11px; } strong { font-size: 23px; } .warning strong { color: var(--color-warning); } .danger strong { color: var(--color-error); } }
.workspace { display: grid; grid-template-columns: 320px 1fr; gap: 20px; }
.project-panel, .analysis-panel { padding: 22px; }
.section-title { display: flex; align-items: center; justify-content: space-between; margin-bottom: 20px; > div { display: flex; align-items: center; gap: 10px; } h2 { font-size: 18px; } }
.step { font: 700 11px var(--font-mono); color: var(--accent-mid); background: var(--accent-soft); padding: 5px 7px; border-radius: 7px; }
.project-list { display: flex; flex-direction: column; gap: 8px; }
.project-item { width: 100%; border: 1px solid var(--border-subtle); background: var(--bg-surface); padding: 12px; border-radius: 12px; cursor: pointer; display: flex; align-items: center; gap: 10px; text-align: left; transition: .2s; span:nth-child(2) { flex: 1; display: flex; flex-direction: column; gap: 4px; } small { color: var(--text-tertiary); } &.active { border-color: var(--accent-mid); background: var(--accent-soft); } }
.project-icon { width: 34px; height: 34px; display: grid; place-items: center; border-radius: 9px; background: var(--cyan-soft); color: var(--cyan-start); }
.chevron { color: var(--text-tertiary); }.project-summary { margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--border-subtle); p { font-size: 12px; margin-bottom: 10px; } }
.project-actions { display: flex; gap: 6px; margin-top: 10px; }
.analysis-history { display: flex; flex-direction: column; gap: 6px; margin-top: 16px; > b { font-size: 12px; color: var(--text-secondary); } button { display: flex; justify-content: space-between; border: 0; padding: 8px; border-radius: 8px; background: var(--bg-surface); cursor: pointer; font-size: 11px; small { color: var(--text-tertiary); } &:hover { background: var(--accent-soft); } } }
.upload-grid { display: grid; grid-template-columns: 1fr 70px 1fr; align-items: center; }
.upload-box { position: relative; min-height: 210px; border: 1px dashed var(--border-strong); border-radius: 16px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; cursor: pointer; background: var(--bg-surface); transition: .2s; overflow: hidden; > input[type=file] { position: absolute; inset: 0; opacity: 0; cursor: pointer; } > span { color: var(--text-tertiary); font-size: 12px; max-width: 85%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } > .el-icon { color: var(--text-tertiary); } &.ready { border-color: var(--color-success); background: var(--color-success-soft); > .el-icon { color: var(--color-success); } } }
.date-input { position: relative !important; opacity: 1 !important; inset: auto !important; cursor: pointer !important; width: 145px; padding: 7px 9px; margin-top: 8px; border-radius: 8px; border: 1px solid var(--border-default); background: var(--bg-elevated); color: var(--text-primary); color-scheme: dark; }
.timeline-arrow { display: flex; flex-direction: column; align-items: center; color: var(--accent-mid); font-size: 11px; gap: 5px; }
.parameters { display: flex; gap: 32px; margin: 20px 0; padding: 16px; border-radius: 12px; background: var(--bg-surface); label { display: grid; grid-template-columns: auto auto; gap: 7px 14px; align-items: center; } small { grid-column: 1 / 3; color: var(--text-tertiary); } }
.run-button { width: 100%; height: 48px; }
.job-status { display: flex; flex-direction: column; gap: 10px; margin-top: 14px; padding: 14px; border: 1px solid var(--border-subtle); border-radius: 12px; background: var(--bg-surface); > small { color: var(--text-tertiary); } &.failed { border-color: color-mix(in srgb, var(--color-error) 45%, transparent); } }
.job-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; > div { min-width: 0; display: flex; flex-direction: column; gap: 4px; } small { overflow: hidden; color: var(--text-tertiary); text-overflow: ellipsis; white-space: nowrap; } }
.job-error { color: var(--color-error); font-size: 12px; line-height: 1.6; }
.result-header { display: flex; align-items: center; justify-content: space-between; padding-top: 8px; > div { display: flex; align-items: center; gap: 10px; } h2 { font-size: 22px; } p { font-size: 12px; } }.result-actions { display: flex; align-items: center; gap: 8px; }
.review-bar { display: grid; grid-template-columns: minmax(220px, .7fr) minmax(280px, 1.3fr) auto auto; align-items: center; gap: 12px; padding: 16px 18px; > div { display: flex; flex-direction: column; gap: 3px; } span { color: var(--text-tertiary); font-size: 11px; } }
.metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; article { padding: 18px; border: 1px solid var(--border-subtle); background: var(--glass-bg); border-radius: 16px; display: flex; flex-direction: column; gap: 7px; } span, small { color: var(--text-tertiary); font-size: 12px; } strong { font-size: 24px; } .danger strong { color: var(--color-error); } .warning strong { color: var(--color-warning); } .visual strong { color: var(--cyan-start); } }
.images { display: grid; grid-template-columns: repeat(2, 1fr); gap: 1px; overflow: hidden; > div { padding: 16px; border-right: 1px solid var(--border-subtle); border-bottom: 1px solid var(--border-subtle); } h3 { font-size: 14px; } img { width: 100%; aspect-ratio: 1.35; object-fit: contain; border-radius: 10px; background: #09090b; } }
.risk-image-card img { cursor: crosshair; transition: filter .2s, transform .2s; &:hover { filter: brightness(1.08); transform: translateY(-1px); } }
.image-heading { min-height: 32px; display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; > div { min-width: 0; } small { display: block; max-width: 360px; margin-top: 3px; overflow: hidden; color: var(--text-tertiary); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; } }
.class-summary { margin-top: 10px; color: var(--text-secondary); font-size: 12px; b { color: var(--text-primary); } }
.class-warning { margin-top: 7px; padding: 8px 10px; border-radius: 8px; color: var(--color-warning); background: var(--color-warning-soft); font-size: 12px; }
.spatial-preview { padding: 18px; }.preview-heading { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; h3 { font-size: 16px; } p { font-size: 12px; } }
.map-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 12px; padding: 10px; border-radius: 10px; background: var(--bg-surface); }.map-spacer { flex: 1; }.zoom-value { min-width: 48px; color: var(--text-secondary); font: 12px var(--font-mono); text-align: center; }
.preview-stage { position: relative; width: 100%; height: min(62vh, 650px); min-height: 420px; display: grid; place-items: center; background: #09090b; border-radius: 12px; overflow: hidden; cursor: grab; touch-action: none; user-select: none; &.dragging { cursor: grabbing; } }
.map-content { position: relative; width: 100%; height: 100%; display: grid; place-items: center; transition: transform .08s linear; will-change: transform; img, svg { grid-area: 1 / 1; width: 100%; height: 100%; object-fit: contain; pointer-events: none; } svg { z-index: 2; pointer-events: auto; } rect { fill: rgba(245, 158, 11, .12); stroke: #f59e0b; stroke-width: 2; vector-effect: non-scaling-stroke; cursor: pointer; transition: .15s; &.high { fill: rgba(239, 68, 68, .14); stroke: #ef4444; } &.low { fill: rgba(34, 197, 94, .12); stroke: #22c55e; } &.corrected { stroke-dasharray: 7 4; } &.dismissed { fill: rgba(148, 163, 184, .08); stroke: #94a3b8; opacity: .55; } &:hover { fill-opacity: .65; stroke-width: 4; opacity: 1; } &.selected { fill-opacity: .72; stroke: #fff; stroke-width: 5; opacity: 1; filter: drop-shadow(0 0 5px #ef4444); } } }
.coordinate-readout { position: absolute; right: 10px; bottom: 10px; z-index: 4; padding: 6px 9px; border-radius: 7px; background: rgba(9, 9, 11, .78); color: #e5e7eb; font: 11px var(--font-mono); pointer-events: none; }
.patch-inspector { display: flex; flex-wrap: wrap; gap: 12px 24px; align-items: center; margin-top: 12px; padding: 12px; border-radius: 10px; background: var(--bg-surface); > div { display: flex; align-items: center; gap: 8px; } span { color: var(--text-secondary); font-size: 12px; } }
.audit-log { padding: 18px; p { margin-top: 5px; color: var(--text-secondary); font-size: 12px; } }.correction-form { margin-top: 16px; }
.tables-grid { display: grid; grid-template-columns: .85fr 1.15fr; gap: 18px; }.table-card { padding: 18px; overflow: hidden; h3 { font-size: 16px; margin-bottom: 14px; } }.arrow { color: var(--accent-mid); }.geojson-file { margin-bottom: 10px; }
@media (max-width: 1000px) { .workspace, .tables-grid { grid-template-columns: 1fr; } .project-list { max-height: 240px; overflow: auto; } .metrics, .overview-cards { grid-template-columns: repeat(2, 1fr); }.review-bar { grid-template-columns: 1fr 1fr; } }
@media (max-width: 700px) { .hero { align-items: flex-start; flex-direction: column; }.upload-grid { grid-template-columns: 1fr; gap: 10px; }.timeline-arrow { transform: rotate(90deg); }.parameters { flex-direction: column; }.images, .metrics, .overview-cards, .review-bar { grid-template-columns: 1fr; }.result-header { align-items: flex-start; flex-direction: column; }.result-actions { flex-wrap: wrap; } }
</style>
