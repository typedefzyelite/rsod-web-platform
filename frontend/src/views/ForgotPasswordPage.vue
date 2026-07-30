<template>
  <div class="forgot-container">
    <div class="forgot-card">
      <div class="forgot-header">
        <div class="logo-icon"><el-icon :size="32"><Lock /></el-icon></div>
        <h1 class="forgot-title">忘记密码</h1>
        <p class="forgot-subtitle">输入您的邮箱，我们将发送重置链接</p>
      </div>

      <el-form ref="forgotFormRef" :model="forgotForm" :rules="forgotRules" class="forgot-form" @submit.prevent="handleSubmit">
        <el-form-item prop="email">
          <el-input v-model="forgotForm.email" placeholder="请输入注册邮箱" size="large" :prefix-icon="Message" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" size="large" class="submit-btn" :loading="loading" @click="handleSubmit">发送重置链接</el-button>
        </el-form-item>
      </el-form>

      <div class="back-link">
        <router-link to="/login" class="back-text">
          <el-icon><ArrowLeft /></el-icon>
          返回登录
        </router-link>
      </div>

      <div class="theme-toggle" @click="themeStore.toggleTheme">
        <el-icon :size="18"><Sunny v-if="themeStore.isDark" /><Moon v-else /></el-icon>
      </div>
    </div>
    <div class="forgot-bg">
      <div class="bg-circle bg-circle-1"></div>
      <div class="bg-circle bg-circle-2"></div>
      <div class="bg-circle bg-circle-3"></div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { Lock, Message, ArrowLeft, Sunny, Moon } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { useThemeStore } from '../stores/theme'
import { ElMessage } from 'element-plus'
import { forgotPassword } from '../api/auth'

const router = useRouter()
const themeStore = useThemeStore()
const loading = ref(false)
const forgotForm = reactive({ email: "" });
const forgotRules = {
  email: [{ required: true, message: "请输入邮箱", trigger: "blur" }, { type: "email", message: "请输入正确的邮箱格式", trigger: "blur" }],
};
const forgotFormRef = ref(null);

const handleSubmit = async () => {
  const valid = await forgotFormRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    const res = await forgotPassword({ email: forgotForm.email })
    if (res.success || res.message) { ElMessage.success('重置链接已发送到您的邮箱'); setTimeout(() => { router.push("/login"); }, 1500); }
  } catch (error) { ElMessage.error('重置请求发送失败，请确认后端和邮件服务配置'); } finally { loading.value = false }
};
</script>

<style scoped lang="scss">
.forgot-container { min-height: 100vh; min-height: 100dvh; display: flex; align-items: center; justify-content: center; background: var(--bg-canvas); padding: var(--space-6); position: relative; overflow: hidden; }
.forgot-card { width: 100%; max-width: 420px; padding: var(--space-10); background: var(--glass-bg); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); border: 1px solid var(--glass-border); border-radius: var(--radius-2xl); box-shadow: var(--shadow-card); position: relative; z-index: 2; animation: slideInUp 0.6s ease-out; }
.forgot-header { text-align: center; margin-bottom: var(--space-8); }
.logo-icon { width: 64px; height: 64px; margin: 0 auto var(--space-4); background: linear-gradient(135deg, var(--color-warning-600), var(--color-warning)); border-radius: var(--radius-xl); display: flex; align-items: center; justify-content: center; color: white; box-shadow: 0 4px 20px rgba(245, 158, 11, 0.3); }
.forgot-title { font-size: var(--text-2xl); font-weight: var(--font-bold); margin-bottom: var(--space-2); }
.forgot-subtitle { font-size: var(--text-sm); color: var(--text-tertiary); }
.forgot-form { margin-bottom: var(--space-6); :deep(.el-form-item) { margin-bottom: var(--space-5); } :deep(.el-input__wrapper) { border-radius: var(--radius-md); padding: var(--space-3) var(--space-4); box-shadow: none; border: 1px solid var(--border-default); background: var(--bg-surface); transition: all var(--transition-base); &:hover { border-color: var(--accent-mid); } &.is-focus { border-color: var(--accent-mid); box-shadow: 0 0 0 3px var(--accent-soft); } } }
.submit-btn { width: 100%; height: 48px; border-radius: var(--radius-md); font-size: var(--text-base); font-weight: var(--font-semibold); background: linear-gradient(135deg, var(--color-warning-600), var(--color-warning)); border: none; color: white; transition: all var(--transition-base); &:hover { box-shadow: 0 4px 20px rgba(245, 158, 11, 0.3); transform: translateY(-1px); } }
.back-link { text-align: center; .back-text { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--accent-mid); font-size: var(--text-sm); text-decoration: none; transition: color var(--transition-base); &:hover { color: var(--accent-end); } } }
.theme-toggle { position: absolute; top: var(--space-4); right: var(--space-4); width: 36px; height: 36px; border-radius: var(--radius-full); background: var(--bg-surface); border: 1px solid var(--border-default); display: flex; align-items: center; justify-content: center; cursor: pointer; transition: all var(--transition-base); color: var(--text-secondary); &:hover { border-color: var(--accent-border); color: var(--accent-mid); } }
.forgot-bg { position: absolute; inset: 0; z-index: 1; overflow: hidden; }
.bg-circle { position: absolute; border-radius: 50%; filter: blur(80px); opacity: 0.15; animation: float 20s ease-in-out infinite; }
.bg-circle-1 { width: 400px; height: 400px; background: var(--accent-mid); top: -100px; left: -100px; animation-delay: 0s; }
.bg-circle-2 { width: 300px; height: 300px; background: var(--cyan-mid); bottom: -50px; right: -50px; animation-delay: -5s; }
.bg-circle-3 { width: 250px; height: 250px; background: var(--accent-end); top: 50%; left: 50%; animation-delay: -10s; }
@keyframes slideInUp { from { opacity: 0; transform: translateY(30px); } to { opacity: 1; transform: translateY(0); } }
@keyframes float { 0%, 100% { transform: translate(0, 0) scale(1); } 33% { transform: translate(30px, -30px) scale(1.05); } 66% { transform: translate(-20px, 20px) scale(0.95); } }
</style>
