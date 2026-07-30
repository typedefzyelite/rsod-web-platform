<template>
  <div class="targets-page">
    <div class="page-header">
      <h1 class="page-title">土地利用分类体系</h1>
      <p class="page-subtitle">基于当前已激活模型的土地利用类别与像素级语义分割体系</p>
    </div>

    <div class="search-container">
      <el-input
        v-model="searchQuery"
        placeholder="搜索分类类别、中英文名称或说明..."
        size="default"
        class="search-input"
      >
        <template #prefix>
          <el-icon><Search /></el-icon>
        </template>
      </el-input>
    </div>

    <div class="stats-cards">
      <div class="stat-card">
        <div class="stat-icon target-icon">
          <el-icon><Aim /></el-icon>
        </div>
        <div class="stat-info">
          <div class="stat-value">{{ totalTargets }}</div>
          <div class="stat-label">当前支持类别数</div>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-icon category-icon">
          <el-icon><Grid /></el-icon>
        </div>
        <div class="stat-info">
          <div class="stat-value">{{ groupedCategories.length }}</div>
          <div class="stat-label">展示分组数</div>
        </div>
      </div>
    </div>

    <div class="target-categories">
      <div
        v-for="category in filteredCategories"
        :key="category.id"
        class="category-card"
      >
        <div class="category-header">
          <div
            class="category-icon"
            :style="{ background: category.gradient }"
          >
            <component :is="category.icon" />
          </div>
          <div class="category-info">
            <div class="category-name">{{ category.name }}</div>
            <div class="category-count">{{ category.targets.length }} 个类别</div>
            <div class="category-desc">{{ category.description }}</div>
          </div>
        </div>

        <div class="target-list">
          <div
            v-for="target in category.targets"
            :key="target.id"
            class="target-item"
            @click="showTargetDetail(target)"
          >
            <div class="target-item-main">
              <el-icon :size="14" class="target-item-icon"><CircleCheck /></el-icon>
              <div class="target-item-texts">
                <span class="target-name">{{ target.chinese_name || target.name }}</span>
                <span class="target-subname">{{ target.name }}</span>
              </div>
            </div>
            <span class="target-status">{{ target.accuracy }}</span>
          </div>
        </div>
      </div>
    </div>

    <div v-if="filteredCategories.length === 0" class="empty-state">
      <el-icon :size="64" class="empty-icon"><Help /></el-icon>
      <p class="empty-text">未找到匹配的分类类别</p>
    </div>

    <el-dialog
      v-if="selectedTarget"
      v-model="showDialog"
      :title="selectedTarget.chinese_name || selectedTarget.name"
      width="480px"
    >
      <div class="target-detail">
        <div
          class="detail-icon"
          :style="{
            background: getCategoryGradient(selectedTarget.categoryId),
          }"
        >
          <el-icon :size="44">
            <component :is="getCategoryIcon(selectedTarget.categoryId)" />
          </el-icon>
        </div>

        <div class="detail-info">
          <div class="detail-item">
            <span class="detail-label">英文类别</span>
            <span class="detail-value mono">{{ selectedTarget.name }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">所属分组</span>
            <span class="detail-value">{{ getCategoryName(selectedTarget.categoryId) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">类别说明</span>
            <span class="detail-value">{{ selectedTarget.description }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">模型状态</span>
            <span class="detail-value">{{ selectedTarget.accuracy }}</span>
          </div>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from "vue";
import { getTargetList } from "../api/detection";
import {
  Search,
  Aim,
  Grid,
  CircleCheck,
  Help,
  Crop,
  House,
  Van,
  Ship,
  Football,
} from "@element-plus/icons-vue";

const searchQuery = ref("");
const showDialog = ref(false);
const selectedTarget = ref(null);
const targets = ref([]);

const CATEGORY_META = {
  natural: {
    id: 1,
    name: "自然地表与植被",
    description: "裸地、草地、树木及其他自然覆盖地表",
    icon: Crop,
    gradient: "linear-gradient(135deg, #65a30d, #15803d)",
  },
  agricultural: {
    id: 2,
    name: "农业用地",
    description: "农田、耕地及农业生产相关土地覆盖",
    icon: Crop,
    gradient: "linear-gradient(135deg, #22c55e, #10b981)",
  },
  residential: {
    id: 3,
    name: "建筑与人工地表",
    description: "建筑、居民区和人工开发或硬化地表",
    icon: House,
    gradient: "linear-gradient(135deg, #8b5cf6, #6366f1)",
  },
  transportation: {
    id: 4,
    name: "交通与基础设施",
    description: "以道路、桥梁、停车和交通运行设施为主的场景",
    icon: Van,
    gradient: "linear-gradient(135deg, #06b6d4, #3b82f6)",
  },
  waterfront: {
    id: 5,
    name: "水域与滨海设施",
    description: "与河流、港湾、海滩等水域边界相关的土地利用场景",
    icon: Ship,
    gradient: "linear-gradient(135deg, #0ea5e9, #14b8a6)",
  },
  special: {
    id: 6,
    name: "专项功能场地",
    description: "机场、运动场和储罐等专门功能明确的人工场景",
    icon: Football,
    gradient: "linear-gradient(135deg, #f59e0b, #f97316)",
  },
};

const classifyTargetGroup = (name) => {
  if (["background", "bareland", "rangeland", "tree", "chaparral", "forest"].includes(name)) {
    return "natural";
  }
  if (["agriculture", "agricultural", "golf_course"].includes(name)) return "agricultural";
  if (
    ["building", "buildings", "developed_space", "dense_residential", "medium_residential", "mobile_home_park", "sparse_residential"].includes(name)
  ) {
    return "residential";
  }
  if (["road", "freeway", "intersection", "overpass", "parking_lot", "runway"].includes(name)) {
    return "transportation";
  }
  if (["water", "beach", "harbor", "river"].includes(name)) {
    return "waterfront";
  }
  return "special";
};

const groupedCategories = computed(() => {
  const map = new Map();

  Object.values(CATEGORY_META).forEach((meta) => {
    map.set(meta.id, {
      ...meta,
      targets: [],
    });
  });

  targets.value.forEach((target) => {
    const groupKey = classifyTargetGroup(target.name);
    const meta = CATEGORY_META[groupKey];
    map.get(meta.id).targets.push({
      ...target,
      categoryId: meta.id,
      accuracy: "已接入当前模型",
    });
  });

  return Array.from(map.values()).filter((category) => category.targets.length > 0);
});

const filteredCategories = computed(() => {
  if (!searchQuery.value) {
    return groupedCategories.value;
  }
  const query = searchQuery.value.toLowerCase();

  return groupedCategories.value
    .map((category) => ({
      ...category,
      targets: category.targets.filter((target) => {
        const cn = (target.chinese_name || "").toLowerCase();
        const en = (target.name || "").toLowerCase();
        const desc = (target.description || "").toLowerCase();
        return cn.includes(query) || en.includes(query) || desc.includes(query);
      }),
    }))
    .filter(
      (category) =>
        category.name.toLowerCase().includes(query) ||
        category.description.toLowerCase().includes(query) ||
        category.targets.length > 0,
    );
});

const totalTargets = computed(() => targets.value.length);

const getCategoryGradient = (categoryId) => {
  const category = groupedCategories.value.find((c) => c.id === categoryId);
  return category?.gradient || "linear-gradient(135deg, #64748b, #475569)";
};

const getCategoryIcon = (categoryId) => {
  const category = groupedCategories.value.find((c) => c.id === categoryId);
  return category?.icon || Grid;
};

const getCategoryName = (categoryId) => {
  const category = groupedCategories.value.find((c) => c.id === categoryId);
  return category?.name || "未知分组";
};

const showTargetDetail = (target) => {
  selectedTarget.value = target;
  showDialog.value = true;
};

onMounted(async () => {
  try {
    const res = await getTargetList();
    if (res.success && res.data?.length) {
      targets.value = res.data;
      return;
    }
  } catch (e) {
    console.warn("加载类别列表失败，使用页面内置兜底数据", e);
  }

  targets.value = [
    { id: 0, name: "agricultural", chinese_name: "耕地/农业用地", description: "农田、耕作区等" },
    { id: 1, name: "airplane", chinese_name: "飞机", description: "机场停放飞机等" },
    { id: 2, name: "baseball_diamond", chinese_name: "棒球场", description: "棒球钻石场地" },
    { id: 3, name: "beach", chinese_name: "海滩", description: "沙滩与滨海区域" },
    { id: 4, name: "buildings", chinese_name: "建筑物", description: "城市或乡村建筑群" },
    { id: 5, name: "chaparral", chinese_name: "灌木林地", description: "低矮灌木覆盖区域" },
    { id: 6, name: "dense_residential", chinese_name: "密集住宅区", description: "高密度居住区" },
    { id: 7, name: "forest", chinese_name: "林地", description: "树木密集覆盖区域" },
    { id: 8, name: "freeway", chinese_name: "高速公路", description: "快速交通干道" },
    { id: 9, name: "golf_course", chinese_name: "高尔夫球场", description: "高尔夫场地" },
    { id: 10, name: "harbor", chinese_name: "港口", description: "港湾及码头区域" },
    { id: 11, name: "intersection", chinese_name: "十字路口", description: "道路交叉区域" },
    { id: 12, name: "medium_residential", chinese_name: "中等密度住宅", description: "中等密度居住区" },
    { id: 13, name: "mobile_home_park", chinese_name: "活动房屋区", description: "活动房屋或营地区域" },
    { id: 14, name: "overpass", chinese_name: "立交桥", description: "高架与跨线桥区域" },
    { id: 15, name: "parking_lot", chinese_name: "停车场", description: "停车设施区域" },
    { id: 16, name: "river", chinese_name: "河流", description: "河道及沿线水域" },
    { id: 17, name: "runway", chinese_name: "跑道", description: "机场跑道区域" },
    { id: 18, name: "sparse_residential", chinese_name: "稀疏住宅区", description: "低密度住宅区" },
    { id: 19, name: "storage_tanks", chinese_name: "储罐", description: "油罐或储罐设施" },
    { id: 20, name: "tennis_court", chinese_name: "网球场", description: "网球运动场地" },
  ];
});
</script>

<style scoped lang="scss">
.targets-page {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  position: relative;
  z-index: 1;
}

.search-container {
  .search-input {
    max-width: 360px;
  }
}

.stats-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-4);
}

.stat-card {
  background: var(--glass-bg);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-lg);
  padding: var(--space-5);
  display: flex;
  align-items: center;
  gap: var(--space-4);
  transition: all var(--transition-base);

  &:hover {
    transform: translateY(-4px);
    box-shadow: var(--shadow-card-hover);
    border-color: var(--accent-border);
  }
}

.stat-icon {
  width: 48px;
  height: 48px;
  border-radius: var(--radius-md);
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
  font-size: 20px;
  flex-shrink: 0;

  &.target-icon {
    background: linear-gradient(135deg, var(--accent-start), var(--accent-mid));
    box-shadow: 0 4px 16px var(--accent-glow);
  }

  &.category-icon {
    background: linear-gradient(135deg, var(--cyan-start), var(--cyan-end));
    box-shadow: 0 4px 16px var(--cyan-glow);
  }
}

.stat-info {
  .stat-value {
    font-size: var(--text-2xl);
    font-weight: var(--font-bold);
    font-family: var(--font-mono);
    line-height: var(--leading-tight);
  }

  .stat-label {
    font-size: var(--text-xs);
    color: var(--text-tertiary);
    margin-top: 2px;
  }
}

.target-categories {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
  gap: var(--space-5);
}

.category-card {
  background: var(--glass-bg);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-xl);
  padding: var(--space-5);
  transition: all var(--transition-base);

  &:hover {
    box-shadow: var(--shadow-card-hover);
    border-color: var(--accent-border);
  }
}

.category-header {
  display: flex;
  align-items: flex-start;
  gap: var(--space-4);
  margin-bottom: var(--space-4);
  padding-bottom: var(--space-4);
  border-bottom: 1px solid var(--border-subtle);
}

.category-icon {
  width: 46px;
  height: 46px;
  border-radius: var(--radius-md);
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
  font-size: 20px;
  flex-shrink: 0;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.18);
}

.category-info {
  .category-name {
    font-size: var(--text-lg);
    font-weight: var(--font-semibold);
    color: var(--text-primary);
  }

  .category-count {
    font-size: var(--text-xs);
    color: var(--accent-mid);
    margin-top: 4px;
    font-weight: var(--font-medium);
  }

  .category-desc {
    font-size: var(--text-xs);
    color: var(--text-secondary);
    margin-top: 6px;
    line-height: 1.6;
  }
}

.target-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.target-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-3);
  background: var(--bg-surface);
  border-radius: var(--radius-lg);
  font-size: var(--text-sm);
  color: var(--text-secondary);
  cursor: pointer;
  transition: all var(--transition-base);
  border: 1px solid var(--border-subtle);

  &:hover {
    background: var(--accent-soft);
    color: var(--accent-mid);
    border-color: var(--accent-border);
    transform: translateY(-1px);
  }
}

.target-item-main {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}

.target-item-icon {
  color: var(--color-success);
  font-size: 14px;
  flex-shrink: 0;
}

.target-item-texts {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.target-name {
  color: var(--text-primary);
  font-weight: var(--font-medium);
}

.target-subname {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.target-status {
  flex-shrink: 0;
  font-size: var(--text-xs);
  color: var(--accent-mid);
  font-weight: var(--font-medium);
}

.empty-state {
  min-height: 240px;
  display: grid;
  place-items: center;
  text-align: center;
}

.empty-icon {
  color: var(--text-tertiary);
  opacity: 0.5;
}

.empty-text {
  margin-top: var(--space-3);
  font-size: var(--text-sm);
  color: var(--text-tertiary);
}

.target-detail {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: var(--space-4) 0;
  gap: var(--space-5);
}

.detail-icon {
  width: 76px;
  height: 76px;
  border-radius: var(--radius-xl);
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
  box-shadow: 0 6px 20px var(--accent-glow);
}

.detail-info {
  width: 100%;
}

.detail-item {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: var(--space-4);
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--border-subtle);

  &:last-child {
    border-bottom: none;
  }
}

.detail-label {
  font-size: var(--text-sm);
  color: var(--text-tertiary);
  flex-shrink: 0;
}

.detail-value {
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  color: var(--text-primary);
  text-align: right;
  line-height: 1.7;

  &.mono {
    font-family: var(--font-mono);
  }
}

@media (max-width: 640px) {
  .search-container .search-input {
    max-width: 100%;
  }

  .target-item,
  .detail-item {
    flex-direction: column;
    align-items: flex-start;
  }

  .detail-value {
    text-align: left;
  }
}
</style>
