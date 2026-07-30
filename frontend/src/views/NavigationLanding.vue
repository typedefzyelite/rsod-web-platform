<template>
  <div class="nav-landing">
    <!-- 欢迎区 -->
    <section class="welcome-section">
      <h1 class="welcome-title">
        <span class="greeting">欢迎回来，</span>
        <span class="gradient-text">{{ currentUser.username }}</span>
      </h1>
      <p class="welcome-sub">选择一个模块开始工作</p>
    </section>

    <!-- 模块卡片网格 -->
    <section class="modules-grid">
      <div v-for="mod in modules" :key="mod.path" class="module-card" @click="router.push(mod.path)">
        <div class="card-bg" :style="{ background: mod.gradient }" />
        <div class="card-glow" :style="{ boxShadow: mod.glow }" />

        <div class="card-content">
          <div class="card-icon-wrap" :style="{ background: mod.gradient }">
            <el-icon :size="24" color="#fff"><component :is="mod.icon" /></el-icon>
          </div>

          <div class="card-text">
            <h3 class="card-title">{{ mod.name }}</h3>
            <p class="card-desc">{{ mod.desc }}</p>
          </div>

          <div class="card-arrow">
            <el-icon :size="16"><ArrowRight /></el-icon>
          </div>
        </div>

        <div class="card-footer">
          <span class="tag" v-for="tag in mod.tags" :key="tag">{{ tag }}</span>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { Picture, Clock, ChatDotRound, DataLine, User, ArrowRight, DataAnalysis, OfficeBuilding } from '@element-plus/icons-vue'

const router = useRouter()

const currentUser = computed(() => {
  const user = localStorage.getItem('user')
  return user ? JSON.parse(user) : { username: '锐神', role: 'guest' }
})

const modules = [
  { name: '国土治理中心', desc: '空间资产、风险规则、案件工单、现场巡查与可信证据链', icon: OfficeBuilding, path: '/governance', gradient: 'linear-gradient(135deg, #0f766e, #0891b2)', glow: '0 4px 24px rgba(8, 145, 178, 0.3)', tags: ['案件闭环', '巡查工单', '哈希证据链'] },
  { name: '变化审计', desc: '双时相变化矩阵、真实面积、风险斑块与红线核验', icon: DataAnalysis, path: '/change-audit', gradient: 'linear-gradient(135deg, #10b981, #06b6d4)', glow: '0 4px 24px rgba(16, 185, 129, 0.3)', tags: ['双时相', '变化斑块', '证据包'] },
  { name: '单图土地判别', desc: '上传一张遥感影像，生成土地利用语义分割结果', icon: Picture, path: '/detection', gradient: 'linear-gradient(135deg, #6366f1, #8b5cf6)', glow: '0 4px 24px rgba(99, 102, 241, 0.3)', tags: ['单图分割', '类别占比'] },
  { name: '历史记录', desc: '查看、下载和管理已有单图分析结果', icon: Clock, path: '/history', gradient: 'linear-gradient(135deg, #06b6d4, #3b82f6)', glow: '0 4px 24px rgba(6, 182, 212, 0.3)', tags: ['结果回看', '证据下载'] },
  { name: 'AI 问答', desc: '关于土地利用分类的智能问答助手', icon: ChatDotRound, path: '/qa', gradient: 'linear-gradient(135deg, #a855f7, #ec4899)', glow: '0 4px 24px rgba(168, 85, 247, 0.3)', tags: ['智能对话', '结果解释', '知识查询'] },
  { name: '分类体系', desc: '平台土地利用分类类别与说明', icon: DataLine, path: '/targets', gradient: 'linear-gradient(135deg, #f59e0b, #ef4444)', glow: '0 4px 24px rgba(245, 158, 11, 0.3)', tags: ['类别浏览', '详情查询', '模型状态'] },
  { name: '个人中心', desc: '管理账户信息和 API 密钥', icon: User, path: '/profile', gradient: 'linear-gradient(135deg, #10b981, #06b6d4)', glow: '0 4px 24px rgba(16, 185, 129, 0.3)', tags: ['账户设置', 'API 密钥'] },
]
</script>

<style scoped lang="scss">
.nav-landing { max-width: 1100px; margin: 0 auto; position: relative; z-index: 1; display: flex; flex-direction: column; gap: var(--space-10); }

/* 欢迎区 */
.welcome-section { text-align: center; padding: var(--space-10) 0 var(--space-6); }
.welcome-title { font-size: var(--text-3xl); font-weight: var(--font-bold); margin-bottom: var(--space-2); }
.greeting { color: var(--text-secondary); font-weight: var(--font-normal); }
.gradient-text { background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
.welcome-sub { font-size: var(--text-base); color: var(--text-tertiary); margin-bottom: var(--space-8); }

/* 模块卡片网格 */
.modules-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: var(--space-5); }

.module-card { position: relative; border-radius: var(--radius-xl); overflow: hidden; cursor: pointer; transition: all var(--transition-base); background: var(--glass-bg); backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px); border: 1px solid var(--glass-border);
  &:hover { transform: translateY(-4px); box-shadow: var(--shadow-card-hover);
    .card-arrow { transform: translateX(4px); }
    .card-glow { opacity: 1; }
  }
}

.card-bg { position: absolute; top: 0; left: 0; right: 0; height: 3px; }
.card-glow { position: absolute; inset: 0; opacity: 0; transition: opacity var(--transition-base); pointer-events: none; }

.card-content { display: flex; align-items: center; gap: var(--space-4); padding: var(--space-5); position: relative; z-index: 1; }

.card-icon-wrap { width: 48px; height: 48px; border-radius: var(--radius-md); display: flex; align-items: center; justify-content: center; flex-shrink: 0; box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2); }

.card-text { flex: 1; min-width: 0; }
.card-title { font-size: var(--text-lg); font-weight: var(--font-semibold); margin-bottom: var(--space-1); }
.card-desc { font-size: var(--text-sm); color: var(--text-secondary); line-height: var(--leading-normal); }
.card-arrow { color: var(--text-tertiary); transition: transform var(--transition-base); flex-shrink: 0; }

.card-footer { display: flex; gap: var(--space-2); padding: 0 var(--space-5) var(--space-4); position: relative; z-index: 1; flex-wrap: wrap; }
.tag { font-size: 11px; padding: 2px var(--space-2); border-radius: var(--radius-full); background: var(--bg-surface); border: 1px solid var(--border-subtle); color: var(--text-tertiary); }

@media (max-width: 768px) {
  .welcome-title { font-size: var(--text-2xl); }
  .modules-grid { grid-template-columns: 1fr; }
}
</style>
