<template>
  <div class="history-page">
    <!-- 页面头部 -->
    <div class="page-header">
      <h1 class="page-title">检测历史记录</h1>
      <p class="page-subtitle">查看和管理您的所有检测记录</p>
    </div>

    <!-- 搜索和筛选 -->
    <div class="search-bar">
      <el-input
        v-model="searchQuery"
        placeholder="搜索检测记录..."
        size="default"
        class="search-input"
        @input="handleSearch"
      >
        <template #prefix>
          <el-icon><Search /></el-icon>
        </template>
      </el-input>

      <el-select
        v-model="filterStatus"
        placeholder="状态筛选"
        size="default"
        class="filter-select"
        @change="handleFilter"
      >
        <el-option label="全部" value="" />
        <el-option label="检测完成" value="completed" />
        <el-option label="检测中" value="processing" />
        <el-option label="失败" value="failed" />
      </el-select>

      <el-select
        v-model="filterType"
        placeholder="类型筛选"
        size="default"
        class="filter-select"
        @change="handleFilter"
      >
        <el-option label="全部" value="" />
        <el-option label="单图检测" value="single" />
      </el-select>

      <el-button
        v-if="selectedIds.length > 0"
        type="danger"
        size="default"
        @click="handleBatchDelete"
      >
        <el-icon><Delete /></el-icon>
        批量删除 ({{ selectedIds.length }})
      </el-button>
    </div>

    <!-- 记录列表 -->
    <div class="history-list" v-loading="loading">
      <div
        v-for="record in paginatedRecords"
        :key="record.id"
        class="history-card"
        :class="{ selected: selectedIds.includes(record.id) }"
        @click="toggleSelect(record)"
      >
        <div class="record-checkbox" @click.stop="toggleSelect(record)">
          <el-checkbox
            :model-value="selectedIds.includes(record.id)"
            @change="toggleSelect(record)"
          />
        </div>

        <div class="record-preview" @click="viewRecord(record)">
          <img
            :src="record.image || defaultImage"
            :alt="record.filename"
            class="preview-image"
          />
          <div class="status-badge" :class="record.status">
            <el-icon><component :is="getStatusIcon(record.status)" /></el-icon>
            {{ getStatusText(record.status) }}
          </div>
        </div>

        <div class="record-info">
          <div class="record-header">
            <span class="record-filename">{{ record.filename }}</span>
            <span class="record-type">{{ getTypeText(record.type) }}</span>
          </div>
          <div class="record-meta">
            <span class="meta-item">
              <el-icon><Clock /></el-icon>
              {{ formatTime(record.created_at) }}
            </span>
            <span class="meta-item">
              <el-icon><Timer /></el-icon>
              {{ record.detection_time || 0 }}s
            </span>
            <span class="meta-item">
              <el-icon><Aim /></el-icon>
              {{ record.class_stats?.length || 0 }} 个类别
            </span>
          </div>
          <div class="record-tags">
            <span
              v-for="tag in (record.class_stats || []).slice(0, 5)"
              :key="tag.class_name"
              class="detected-tag"
              :style="{ borderColor: tag.color }"
            >
              {{ tag.class_name_cn || tag.class_name }}
            </span>
            <span
              v-if="(record.class_stats || []).length > 5"
              class="more-tag"
            >
              +{{ (record.class_stats || []).length - 5 }}
            </span>
          </div>
        </div>

        <div class="record-actions">
          <el-button
            size="small"
            type="primary"
            @click.stop="viewRecord(record)"
          >
            <el-icon><Monitor /></el-icon>
            查看
          </el-button>
          <el-button
            size="small"
            @click.stop="downloadRecord(record)"
            :disabled="record.status !== 'completed'"
          >
            <el-icon><Download /></el-icon>
            下载
          </el-button>
          <el-button
            size="small"
            type="danger"
            @click.stop="deleteRecord(record)"
          >
            <el-icon><Delete /></el-icon>
            删除
          </el-button>
        </div>
      </div>
    </div>

    <!-- 空状态 -->
    <div v-if="!loading && filteredRecords.length === 0" class="empty-state">
      <el-icon :size="64" class="empty-icon"><Document /></el-icon>
      <p class="empty-text">暂无检测记录</p>
      <el-button type="primary" @click="goToDetection">
        <el-icon><Picture /></el-icon>
        开始检测
      </el-button>
    </div>

    <!-- 分页 -->
    <div class="pagination-wrapper">
      <el-pagination
        v-if="totalRecords > 0"
        :total="totalRecords"
        :page-size="pageSize"
        :current-page="currentPage"
        @current-change="handlePageChange"
        layout="total, prev, pager, next, jumper"
        class="modern-pagination"
      />
    </div>

    <!-- 详情对话框 -->
    <el-dialog
      v-model="detailVisible"
      title="检测详情"
      width="800px"
      class="detail-dialog"
    >
      <div v-if="currentRecord" class="detail-content">
        <div class="detail-images">
          <div class="image-box">
            <p class="image-label">原始影像</p>
            <img :src="currentRecord.image || defaultImage" alt="原始" />
          </div>
          <div class="image-box" v-if="currentRecord.result_image_url">
            <p class="image-label">分类结果</p>
            <img :src="buildImageUrl(currentRecord.result_image_url)" alt="结果" />
          </div>
        </div>
        <div class="detail-stats">
          <h4>地类统计</h4>
          <div
            v-for="stat in currentRecord.class_stats || []"
            :key="stat.class_id"
            class="stat-row"
          >
            <span
              class="stat-color"
              :style="{ backgroundColor: stat.color }"
            ></span>
            <span class="stat-name">{{ stat.class_name_cn || stat.class_name }}</span>
            <span class="stat-ratio">{{ (stat.ratio * 100).toFixed(2) }}%</span>
          </div>
        </div>
        <div class="detail-meta">
          <p><strong>分析方式:</strong> 自动地类判读</p>
          <p><strong>耗时:</strong> {{ currentRecord.detection_time || 0 }}s</p>
          <p><strong>时间:</strong> {{ formatTime(currentRecord.created_at) }}</p>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from "vue";
import { useRouter } from "vue-router";
import {
  Search,
  Clock,
  Timer,
  Aim,
  Monitor,
  Download,
  Delete,
  Picture,
  Document,
  CircleCheck,
  Loading,
  CircleClose,
} from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { getInferenceHistory, deleteHistory, batchDeleteHistory, downloadHistory } from "../api/history";
import { buildStaticUrl } from "../utils/staticUrl";
import { getErrorMessage } from "../utils/request";

const router = useRouter();

const searchQuery = ref("");
const filterStatus = ref("");
const filterType = ref("");
const currentPage = ref(1);
const pageSize = ref(10);
const loading = ref(false);
const selectedIds = ref([]);
const detailVisible = ref(false);
const currentRecord = ref(null);
const historyRecords = ref([]);

const defaultImage = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='300'%3E%3Crect width='400' height='300' fill='%23333'/%3E%3Ctext x='50%25' y='50%25' dominant-baseline='middle' text-anchor='middle' fill='%23999' font-size='20'%3E暂无影像%3C/text%3E%3C/svg%3E";

const buildImageUrl = buildStaticUrl;

const filteredRecords = computed(() => {
  return historyRecords.value.filter((record) => {
    const matchesSearch =
      !searchQuery.value ||
      record.filename.toLowerCase().includes(searchQuery.value.toLowerCase());
    const matchesStatus =
      !filterStatus.value || record.status === filterStatus.value;
    const matchesType = !filterType.value || record.type === filterType.value;
    return matchesSearch && matchesStatus && matchesType;
  });
});

const paginatedRecords = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value;
  return filteredRecords.value.slice(start, start + pageSize.value);
});

const totalRecords = computed(() => filteredRecords.value.length);

const formatTime = (time) => {
  if (!time) return "未知";
  const date = new Date(time);
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
};

const getStatusIcon = (status) => {
  const icons = {
    completed: CircleCheck,
    processing: Loading,
    failed: CircleClose,
  };
  return icons[status] || CircleCheck;
};

const getStatusText = (status) => {
  const texts = {
    completed: "检测完成",
    processing: "检测中",
    failed: "失败",
  };
  return texts[status] || status;
};

const getTypeText = (type) => {
  const texts = {
    single: "单图检测",
    batch: "批量检测",
    folder: "文件夹",
    video: "视频检测",
  };
  return texts[type] || "单图检测";
};

const fetchHistory = async () => {
  loading.value = true;
  try {
    const res = await getInferenceHistory({
      page: currentPage.value,
      page_size: pageSize.value,
    });
    if (res.items) {
      historyRecords.value = res.items.map((item) => ({
        ...item,
        status: item.status || "completed",
        type: item.type || "single",
      }));
    }
  } catch (error) {
    console.error("获取历史记录失败:", error);
    historyRecords.value = [];
  } finally {
    loading.value = false;
  }
};

const handleSearch = () => {
  currentPage.value = 1;
};

const handleFilter = () => {
  currentPage.value = 1;
};

const toggleSelect = (record) => {
  const index = selectedIds.value.indexOf(record.id);
  if (index > -1) {
    selectedIds.value.splice(index, 1);
  } else {
    selectedIds.value.push(record.id);
  }
};

const viewRecord = (record) => {
  currentRecord.value = record;
  detailVisible.value = true;
};

const downloadRecord = async (record) => {
  try {
    ElMessage.info("正在打包下载...");
    const blob = await downloadHistory(record.id);
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${(record.filename || "record").replace(/\.[^.]+$/, "")}_result.zip`;
    link.click();
    window.URL.revokeObjectURL(url);
    ElMessage.success("下载已开始");
  } catch (error) {
    ElMessage.error("下载失败：" + getErrorMessage(error));
  }
};

const deleteRecord = async (record) => {
  try {
    await ElMessageBox.confirm(
      `确定要删除记录 "${record.filename}" 吗？`,
      "确认删除",
      { type: "warning" }
    );
    await deleteHistory(record.id);
    ElMessage.success("删除成功");
    await fetchHistory();
  } catch (error) {
    if (error !== 'cancel') {
      console.error('删除失败:', error);
      ElMessage.error('删除失败，请检查后端服务后重试');
    }
  }
};

const handleBatchDelete = async () => {
  try {
    await ElMessageBox.confirm(
      `确定要删除选中的 ${selectedIds.value.length} 条记录吗？`,
      "确认批量删除",
      { type: "warning" }
    );
    await batchDeleteHistory(selectedIds.value);
    ElMessage.success("批量删除成功");
    selectedIds.value = [];
    await fetchHistory();
  } catch (error) {
    if (error !== "cancel") {
      console.error("批量删除失败:", error);
      ElMessage.error('批量删除失败，记录未被改动');
    }
  }
};

const goToDetection = () => {
  router.push("/detection");
};

const handlePageChange = (page) => {
  currentPage.value = page;
  fetchHistory();
};

onMounted(() => {
  fetchHistory();
});
</script>

<style scoped lang="scss">
.history-page {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  position: relative;
  z-index: 1;
  animation: fadeInUp 0.5s ease-out;

  .page-header {
    margin-bottom: var(--space-2);

    .page-title {
      font-size: var(--text-2xl);
      font-weight: var(--font-bold);
      background: linear-gradient(135deg, var(--accent-mid), var(--cyan-end));
      -webkit-background-clip: text;
      background-clip: text;
      -webkit-text-fill-color: transparent;
      margin-bottom: var(--space-2);
    }

    .page-subtitle {
      font-size: var(--text-sm);
      color: var(--text-tertiary);
    }
  }

  .search-bar {
    display: flex;
    gap: var(--space-3);
    align-items: center;
    flex-wrap: wrap;
    padding: var(--space-4);
    background: var(--glass-bg);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid var(--glass-border);
    border-radius: var(--radius-lg);

    .search-input {
      flex: 1;
      min-width: 200px;
      max-width: 360px;
    }
    .filter-select {
      width: 140px;
    }
  }

  .history-list {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    min-height: 200px;
  }

  .history-card {
    background: var(--glass-bg);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid var(--glass-border);
    border-radius: var(--radius-lg);
    padding: var(--space-5);
    display: flex;
    align-items: center;
    gap: var(--space-4);
    cursor: pointer;
    transition: all var(--transition-base);
    position: relative;

    &.selected {
      border-color: var(--accent-border);
      background: var(--accent-soft);
    }

    &:hover {
      box-shadow: var(--shadow-card-hover);
      transform: translateY(-2px);
      border-color: var(--accent-border);
    }

    .record-checkbox {
      flex-shrink: 0;
    }

    .record-preview {
      position: relative;
      width: 140px;
      height: 90px;
      border-radius: var(--radius-md);
      overflow: hidden;
      flex-shrink: 0;
      background: var(--bg-surface);

      .preview-image {
        width: 100%;
        height: 100%;
        object-fit: cover;
        transition: transform var(--transition-base);
      }

      &:hover .preview-image {
        transform: scale(1.05);
      }

      .status-badge {
        position: absolute;
        bottom: var(--space-2);
        left: var(--space-2);
        padding: var(--space-1) var(--space-2);
        border-radius: var(--radius-full);
        font-size: var(--text-xs);
        display: flex;
        align-items: center;
        gap: var(--space-1);
        backdrop-filter: blur(4px);
        font-weight: var(--font-medium);

        &.completed {
          background: rgba(16, 185, 129, 0.9);
          color: white;
        }
        &.processing {
          background: rgba(59, 130, 246, 0.9);
          color: white;
        }
        &.failed {
          background: rgba(239, 68, 68, 0.9);
          color: white;
        }
      }
    }

    .record-info {
      flex: 1;
      min-width: 0;

      .record-header {
        display: flex;
        align-items: center;
        gap: var(--space-3);
        margin-bottom: var(--space-2);

        .record-filename {
          font-size: var(--text-base);
          font-weight: var(--font-semibold);
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }

        .record-type {
          padding: 2px var(--space-2);
          background: var(--bg-surface-hover);
          border-radius: var(--radius-sm);
          font-size: var(--text-xs);
          color: var(--text-tertiary);
          flex-shrink: 0;
        }
      }

      .record-meta {
        display: flex;
        gap: var(--space-5);
        margin-bottom: var(--space-2);

        .meta-item {
          display: flex;
          align-items: center;
          gap: var(--space-1);
          font-size: var(--text-xs);
          color: var(--text-tertiary);

          :deep(.el-icon) {
            font-size: 14px;
          }
        }
      }

      .record-tags {
        display: flex;
        flex-wrap: wrap;
        gap: var(--space-2);

        .detected-tag {
          padding: 2px var(--space-2);
          background: var(--accent-soft);
          color: var(--accent-mid);
          border-radius: var(--radius-sm);
          font-size: var(--text-xs);
          font-weight: var(--font-medium);
          border: 1px solid;
        }

        .more-tag {
          padding: 2px var(--space-2);
          background: var(--bg-surface-hover);
          color: var(--text-tertiary);
          border-radius: var(--radius-sm);
          font-size: var(--text-xs);
        }
      }
    }

    .record-actions {
      display: flex;
      gap: var(--space-2);
      flex-shrink: 0;

      .el-button {
        border-radius: var(--radius-md);
        font-size: var(--text-xs);
      }
    }
  }

  .empty-state {
    text-align: center;
    padding: var(--space-16) var(--space-5);
    background: var(--glass-bg);
    backdrop-filter: blur(12px);
    border: 1px solid var(--glass-border);
    border-radius: var(--radius-xl);

    .empty-icon {
      color: var(--text-tertiary);
      opacity: 0.4;
      margin-bottom: var(--space-4);
    }

    .empty-text {
      font-size: var(--text-lg);
      color: var(--text-secondary);
      margin-bottom: var(--space-6);
    }
  }

  .pagination-wrapper {
    display: flex;
    justify-content: center;
    padding: var(--space-4) 0;
  }
}

.detail-dialog {
  :deep(.el-dialog__body) {
    padding: var(--space-6);
  }

  .detail-content {
    display: flex;
    flex-direction: column;
    gap: var(--space-6);

    .detail-images {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
      gap: var(--space-4);

      .image-box {
        border-radius: var(--radius-lg);
        overflow: hidden;
        border: 1px solid var(--glass-border);

        .image-label {
          padding: var(--space-2) var(--space-3);
          background: var(--bg-surface);
          font-size: var(--text-sm);
          font-weight: var(--font-medium);
          color: var(--text-secondary);
        }

        img {
          width: 100%;
          height: auto;
          display: block;
        }
      }
    }

    .detail-stats {
      h4 {
        font-size: var(--text-base);
        font-weight: var(--font-semibold);
        margin-bottom: var(--space-3);
        color: var(--text-primary);
      }

      .stat-row {
        display: flex;
        align-items: center;
        gap: var(--space-3);
        padding: var(--space-2) 0;
        border-bottom: 1px solid var(--border-subtle);

        .stat-color {
          width: 12px;
          height: 12px;
          border-radius: 50%;
          flex-shrink: 0;
        }

        .stat-name {
          flex: 1;
          font-size: var(--text-sm);
          color: var(--text-primary);
        }

        .stat-ratio {
          font-size: var(--text-sm);
          font-weight: var(--font-semibold);
          font-family: var(--font-mono);
          color: var(--accent-mid);
        }
      }
    }

    .detail-meta {
      padding: var(--space-4);
      background: var(--bg-surface);
      border-radius: var(--radius-lg);

      p {
        margin: var(--space-2) 0;
        font-size: var(--text-sm);
        color: var(--text-secondary);

        strong {
          color: var(--text-primary);
          margin-right: var(--space-2);
        }
      }
    }
  }
}

@keyframes fadeInUp {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (max-width: 768px) {
  .history-page {
    .history-card {
      flex-wrap: wrap;

      .record-preview {
        width: 100%;
        height: 150px;
      }

      .record-actions {
        width: 100%;
        justify-content: stretch;

        .el-button {
          flex: 1;
        }
      }
    }
  }
}
</style>
