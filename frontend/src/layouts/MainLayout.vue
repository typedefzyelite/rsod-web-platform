<template>
  <div class="space-layout">
    <!-- 悬浮 Dock 侧栏 -->
    <DockSidebar>
      <slot name="sidebar"></slot>
    </DockSidebar>

    <!-- 顶部浮动导航条 -->
    <TopBar>
      <slot name="header"></slot>
    </TopBar>

    <!-- 主内容区 -->
    <main class="content-area">
      <slot name="content"></slot>
    </main>
  </div>
</template>

<script setup>
import DockSidebar from '../components/DockSidebar.vue'
import TopBar from '../components/TopBar.vue'
</script>

<style scoped lang="scss">
.space-layout {
  display: grid;
  grid-template-columns: auto 1fr;
  grid-template-rows: auto 1fr;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  position: relative;
}

.content-area {
  grid-column: 2;
  grid-row: 2;
  padding: calc(var(--topbar-height) + var(--space-4)) var(--space-6) var(--space-6);
  overflow-y: auto;
  overflow-x: hidden;
  position: relative;
  z-index: 1;

  @media (max-width: 768px) {
    padding-left: var(--space-4);
    padding-right: var(--space-4);
  }
}
</style>
