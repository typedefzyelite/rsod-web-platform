<template>
  <aside class="dock" :class="{ expanded: isExpanded }" @mouseenter="isExpanded = true" @mouseleave="isExpanded = false">
    <!-- Logo -->
    <div class="dock-logo">
      <div class="logo-icon">
        <Monitor />
      </div>
      <transition name="fade">
        <span class="logo-text" v-if="isExpanded">LandScope</span>
      </transition>
    </div>

    <!-- 分隔线 -->
    <div class="dock-divider" />

    <!-- 导航图标 -->
    <nav class="dock-nav">
      <button
        v-for="item in menuList"
        :key="item.path"
        class="dock-item"
        :class="{ active: currentPath === item.path }"
        @click="handleMenuClick(item)"
      >
        <el-icon :size="20" class="dock-icon">
          <component :is="item.icon" />
        </el-icon>
        <transition name="slide-fade">
          <span class="dock-label" v-if="isExpanded">{{ item.name }}</span>
        </transition>
        <!-- 激活指示点 -->
        <span class="active-dot" v-if="currentPath === item.path" />
      </button>
    </nav>

    <!-- 底部用户信息 -->
    <div class="dock-user" @click="router.push('/profile')">
      <el-avatar :size="32" class="user-avatar">
        <el-icon :size="18"><User /></el-icon>
      </el-avatar>
      <transition name="slide-fade">
        <div class="user-info" v-if="isExpanded">
          <span class="user-name">{{ currentUser.username }}</span>
          <span class="user-role" v-if="currentUser.role === 'guest'">游客</span>
        </div>
      </transition>
    </div>

    <!-- 底部空间 -->
    <div class="dock-spacer" />
  </aside>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { Monitor, Picture, Clock, ChatDotRound, DataLine, User, DataAnalysis, OfficeBuilding } from '@element-plus/icons-vue'

const router = useRouter()
const route = useRoute()
const isExpanded = ref(false)

const currentUser = computed(() => {
  const user = localStorage.getItem('user')
  return user ? JSON.parse(user) : { username: '锐神', role: 'guest' }
})

const menuList = [
  { name: '导航首页', icon: Monitor, path: '/home' },
  { name: '国土治理中心', icon: OfficeBuilding, path: '/governance' },
  { name: '变化审计', icon: DataAnalysis, path: '/change-audit' },
  { name: '土地利用判别', icon: Picture, path: '/detection' },
  { name: '历史记录', icon: Clock, path: '/history' },
  { name: 'AI 问答', icon: ChatDotRound, path: '/qa' },
  { name: '分类体系', icon: DataLine, path: '/targets' },
  { name: '个人中心', icon: User, path: '/profile' },
]

const currentPath = computed(() => route.path)

const handleMenuClick = (item) => {
  router.push(item.path)
}
</script>

<style scoped lang="scss">
.dock {
  grid-column: 1;
  grid-row: 1 / 3;
  width: var(--sidebar-width);
  background: var(--dock-bg);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border-right: 1px solid var(--dock-border);
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: var(--space-4) var(--space-2);
  z-index: 30;
  position: relative;
  transition: width var(--transition-slow);
  overflow: hidden;

  &::after {
    content: '';
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    width: 1px;
    background: linear-gradient(to bottom, var(--accent-border), transparent 50%, var(--accent-border));
    pointer-events: none;
  }

  &.expanded {
    width: var(--sidebar-expanded);
  }
}

.dock-logo {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) 0;
  margin-bottom: var(--space-2);
  width: 100%;
  justify-content: center;
}

.logo-icon {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, var(--accent-start), var(--accent-end));
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: white;
  box-shadow: 0 2px 12px var(--accent-glow);
  transition: all var(--transition-base);

  .dock:hover & {
    box-shadow: 0 4px 20px var(--accent-glow);
  }
}

.logo-text {
  font-size: var(--text-lg);
  font-weight: var(--font-bold);
  background: linear-gradient(135deg, var(--accent-start), var(--accent-mid));
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
  white-space: nowrap;
}

.dock-divider {
  width: 28px;
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--border-strong), transparent);
  margin: var(--space-3) 0;
}

.dock-nav {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  width: 100%;
  padding: 0 var(--space-1);
}

.dock-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  padding: var(--space-3);
  border-radius: var(--radius-md);
  border: 1px solid transparent;
  background: transparent;
  cursor: pointer;
  transition: all var(--transition-base);
  justify-content: center;

  .dock.expanded & {
    justify-content: flex-start;
    padding: var(--space-3) var(--space-3);
  }

  &:hover {
    background: var(--bg-surface-hover);
    border-color: var(--border-subtle);

    .dock-icon {
      color: var(--accent-mid);
    }
  }

  &.active {
    background: var(--accent-soft);
    border-color: var(--accent-border);

    .dock-icon {
      color: var(--accent-mid);
      filter: drop-shadow(0 0 8px var(--accent-glow));
    }

    .dock-label {
      color: var(--text-primary);
    }
  }
}

.dock-icon {
  flex-shrink: 0;
  color: var(--text-tertiary);
  transition: all var(--transition-base);
}

.dock-label {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  white-space: nowrap;
  font-weight: var(--font-medium);
  transition: color var(--transition-base);
}

.active-dot {
  position: absolute;
  right: 8px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent-mid);
  box-shadow: 0 0 8px var(--accent-glow);

  .dock.expanded & {
    display: none;
  }
}

.dock-spacer {
  height: var(--space-4);
  flex-shrink: 0;
}

.dock-user {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  padding: var(--space-3);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: all var(--transition-base);
  justify-content: center;
  margin-bottom: var(--space-2);

  .dock.expanded & {
    justify-content: flex-start;
    padding: var(--space-3);
  }

  &:hover {
    background: var(--bg-surface-hover);

    .user-avatar {
      box-shadow: 0 2px 12px var(--accent-glow);
    }

    .user-name {
      color: var(--accent-mid);
    }
  }

  .user-avatar {
    flex-shrink: 0;
    border: 2px solid var(--accent-border);
    background: var(--accent-soft);
    color: var(--accent-mid);
    transition: all var(--transition-base);
  }

  .user-info {
    display: flex;
    flex-direction: column;
    gap: 2px;
    overflow: hidden;
  }

  .user-name {
    font-size: var(--text-sm);
    font-weight: var(--font-semibold);
    color: var(--text-primary);
    white-space: nowrap;
    transition: color var(--transition-base);
  }

  .user-role {
    font-size: 10px;
    color: var(--text-tertiary);
    background: var(--bg-surface-hover);
    padding: 1px 6px;
    border-radius: var(--radius-sm);
    display: inline-block;
  }
}

/* 动画 */
.fade-enter-active,
.fade-leave-active {
  transition: opacity var(--transition-base);
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

.slide-fade-enter-active {
  transition: all var(--transition-base);
}
.slide-fade-leave-active {
  transition: all var(--transition-fast);
}
.slide-fade-enter-from {
  opacity: 0;
  transform: translateX(-8px);
}
.slide-fade-leave-to {
  opacity: 0;
  transform: translateX(-8px);
}
</style>
