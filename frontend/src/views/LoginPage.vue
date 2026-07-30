<template>
  <div class="login-container">
    <div class="login-card">
      <div class="login-header">
        <div class="logo-icon">
          <el-icon :size="32"><Monitor /></el-icon>
        </div>
        <h1 class="login-title">LandScope</h1>
        <p class="login-subtitle">土地利用分类智能分析平台</p>
      </div>

      <el-form ref="loginFormRef" :model="loginForm" :rules="loginRules" class="login-form" @submit.prevent="handleLogin">
        <el-form-item prop="username">
          <el-input v-model="loginForm.username" placeholder="用户名或邮箱" size="large" :prefix-icon="User" />
        </el-form-item>

        <el-form-item prop="password">
          <el-input v-model="loginForm.password" type="password" placeholder="请输入密码" size="large" :prefix-icon="Lock" show-password />
        </el-form-item>

        <div class="form-actions">
          <el-checkbox v-model="loginForm.remember">记住我</el-checkbox>
          <router-link to="/forgot-password" class="forgot-password">忘记密码？</router-link>
        </div>

        <el-form-item>
          <el-button type="primary" size="large" class="login-btn" :loading="loading" @click="handleLogin">登录</el-button>
        </el-form-item>

        <el-form-item>
          <el-button size="large" class="guest-btn" :loading="loading" @click="handleGuestLogin">
            <el-icon><User /></el-icon>
            游客登录
          </el-button>
        </el-form-item>
      </el-form>

      <div class="register-link">
        <span>还没有账号？</span>
        <router-link to="/register" class="register-text">立即注册</router-link>
      </div>

      <div class="theme-toggle" @click="themeStore.toggleTheme">
        <el-icon :size="18"><Sunny v-if="themeStore.isDark" /><Moon v-else /></el-icon>
      </div>
    </div>

    <div class="login-bg">
      <div class="bg-circle bg-circle-1"></div>
      <div class="bg-circle bg-circle-2"></div>
      <div class="bg-circle bg-circle-3"></div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { Monitor, User, Lock, Sunny, Moon } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { useThemeStore } from '../stores/theme'
import { ElMessage } from 'element-plus'
import { login } from '../api/auth'
import { getErrorMessage } from '../utils/request'

const router = useRouter()
const route = useRoute()
const themeStore = useThemeStore()
const loading = ref(false)

const loginForm = reactive({ username: '', password: '', remember: false })
const loginRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }, { min: 3, max: 20, message: '用户名长度在3到20个字符', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }, { min: 6, max: 30, message: '密码长度在6到30个字符', trigger: 'blur' }],
}
const loginFormRef = ref(null)

onMounted(() => {
  const fromRegister = route.query.username
  if (typeof fromRegister === 'string' && fromRegister) {
    loginForm.username = fromRegister
  }
})

const handleGuestLogin = () => {
  const guestUser = { username: '锐神', email: 'guest@localhost', role: 'guest' }
  localStorage.setItem('token', 'guest-token')
  localStorage.setItem('user', JSON.stringify(guestUser))
  ElMessage.success('欢迎，锐神！')
  router.push('/home')
}

const handleLogin = async () => {
  const valid = await loginFormRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    const res = await login({
      username: loginForm.username.trim(),
      password: loginForm.password,
    })
    if (res.success || res.token) {
      localStorage.setItem('token', res.token || res.data?.token)
      if (res.user) localStorage.setItem('user', JSON.stringify(res.user))
      ElMessage.success('登录成功')
      router.push('/home')
    } else {
      ElMessage.error(res.message || '登录失败')
    }
  } catch (error) {
    ElMessage.error('登录失败：' + getErrorMessage(error))
  } finally {
    loading.value = false
  }
}
</script>

<style scoped lang="scss">
.login-container { min-height: 100vh; min-height: 100dvh; display: flex; align-items: center; justify-content: center; background: var(--bg-canvas); padding: var(--space-6); position: relative; overflow: hidden; }
.login-card { width: 100%; max-width: 420px; padding: var(--space-10); background: var(--glass-bg); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); border: 1px solid var(--glass-border); border-radius: var(--radius-2xl); box-shadow: var(--shadow-card); position: relative; z-index: 2; animation: slideInUp 0.6s ease-out; }
.login-header { text-align: center; margin-bottom: var(--space-8); }
.logo-icon { width: 64px; height: 64px; margin: 0 auto var(--space-4); background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); border-radius: var(--radius-xl); display: flex; align-items: center; justify-content: center; color: white; box-shadow: 0 4px 20px var(--accent-glow); }
.login-title { font-size: var(--text-2xl); font-weight: var(--font-bold); margin-bottom: var(--space-2); background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
.login-subtitle { font-size: var(--text-sm); color: var(--text-tertiary); }
.login-form { margin-bottom: var(--space-6); :deep(.el-form-item) { margin-bottom: var(--space-5); } :deep(.el-input__wrapper) { border-radius: var(--radius-md); padding: var(--space-3) var(--space-4); box-shadow: none; border: 1px solid var(--border-default); background: var(--bg-surface); transition: all var(--transition-base); &:hover { border-color: var(--accent-mid); } &.is-focus { border-color: var(--accent-mid); box-shadow: 0 0 0 3px var(--accent-soft); } } }
.form-actions { display: flex; justify-content: space-between; align-items: center; margin-bottom: var(--space-6); .forgot-password { font-size: var(--text-sm); color: var(--accent-mid); cursor: pointer; transition: color var(--transition-base); &:hover { color: var(--accent-end); text-decoration: underline; } } }
.login-btn { width: 100%; height: 48px; border-radius: var(--radius-md); font-size: var(--text-base); font-weight: var(--font-semibold); background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); border: none; color: #fff; transition: all var(--transition-base); &:hover { box-shadow: 0 4px 20px var(--accent-glow); transform: translateY(-1px); } }
.guest-btn { width: 100%; height: 48px; border-radius: var(--radius-md); font-size: var(--text-base); font-weight: var(--font-semibold); background: linear-gradient(135deg, #8b5cf6, #a78bfa); border: none; color: #fff; transition: all var(--transition-base); &:hover { box-shadow: 0 4px 20px rgba(139, 92, 246, 0.4); transform: translateY(-1px); } }
.register-link { text-align: center; font-size: var(--text-sm); color: var(--text-tertiary); a { color: var(--accent-mid); font-weight: var(--font-medium); margin-left: var(--space-1); transition: color var(--transition-base); &:hover { color: var(--accent-end); } } }
.theme-toggle { position: absolute; top: var(--space-4); right: var(--space-4); width: 36px; height: 36px; border-radius: var(--radius-full); background: var(--bg-surface); border: 1px solid var(--border-default); display: flex; align-items: center; justify-content: center; cursor: pointer; transition: all var(--transition-base); color: var(--text-secondary); &:hover { border-color: var(--accent-border); color: var(--accent-mid); } }
.login-bg { position: absolute; inset: 0; z-index: 1; overflow: hidden; }
.bg-circle { position: absolute; border-radius: 50%; filter: blur(80px); opacity: 0.15; animation: float 20s ease-in-out infinite; }
.bg-circle-1 { width: 400px; height: 400px; background: var(--accent-mid); top: -100px; left: -100px; animation-delay: 0s; }
.bg-circle-2 { width: 300px; height: 300px; background: var(--cyan-mid); bottom: -50px; right: -50px; animation-delay: -5s; }
.bg-circle-3 { width: 250px; height: 250px; background: var(--accent-end); top: 50%; left: 50%; animation-delay: -10s; }
@keyframes slideInUp { from { opacity: 0; transform: translateY(30px); } to { opacity: 1; transform: translateY(0); } }
@keyframes float { 0%, 100% { transform: translate(0, 0) scale(1); } 33% { transform: translate(30px, -30px) scale(1.05); } 66% { transform: translate(-20px, 20px) scale(0.95); } }
</style>
