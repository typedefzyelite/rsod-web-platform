<template>
  <div class="register-container">
    <div class="register-card">
      <div class="register-header">
        <div class="logo-icon"><el-icon :size="32"><UserFilled /></el-icon></div>
        <h1 class="register-title">创建账号</h1>
        <p class="register-subtitle">加入土地利用分类智能分析平台</p>
      </div>

      <el-form ref="registerFormRef" :model="registerForm" :rules="registerRules" class="register-form" @submit.prevent="handleRegister">
        <el-form-item prop="username">
          <el-input v-model="registerForm.username" placeholder="请输入用户名" size="large" :prefix-icon="User" />
        </el-form-item>
        <el-form-item prop="email">
          <el-input v-model="registerForm.email" placeholder="请输入邮箱" size="large" :prefix-icon="Message" />
        </el-form-item>
        <el-form-item prop="password">
          <el-input v-model="registerForm.password" type="password" placeholder="请输入密码" size="large" :prefix-icon="Lock" show-password />
        </el-form-item>
        <el-form-item prop="confirmPassword">
          <el-input v-model="registerForm.confirmPassword" type="password" placeholder="请确认密码" size="large" :prefix-icon="Lock" show-password />
        </el-form-item>
        <el-form-item prop="agree">
          <el-checkbox v-model="registerForm.agree">我已阅读并同意 <a href="#" class="link">服务条款</a> 和 <a href="#" class="link">隐私政策</a></el-checkbox>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" size="large" class="register-btn" :loading="loading" @click="handleRegister">注册</el-button>
        </el-form-item>
      </el-form>

      <div class="login-link">
        <span>已有账号？</span>
        <router-link to="/login" class="login-text">立即登录</router-link>
      </div>

      <div class="theme-toggle" @click="themeStore.toggleTheme">
        <el-icon :size="18"><Sunny v-if="themeStore.isDark" /><Moon v-else /></el-icon>
      </div>
    </div>
    <div class="register-bg">
      <div class="bg-circle bg-circle-1"></div>
      <div class="bg-circle bg-circle-2"></div>
      <div class="bg-circle bg-circle-3"></div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { UserFilled, User, Message, Lock, Sunny, Moon } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { useThemeStore } from '../stores/theme'
import { ElMessage } from 'element-plus'
import { register } from '../api/auth'
import { getErrorMessage } from '../utils/request'

const router = useRouter()
const themeStore = useThemeStore()
const loading = ref(false)

const registerForm = reactive({ username: "", email: "", password: "", confirmPassword: "", agree: false });
const registerRules = {
  username: [{ required: true, message: "请输入用户名", trigger: "blur" }, { min: 3, max: 20, message: "用户名长度在3到20个字符", trigger: "blur" }, { pattern: /^[a-zA-Z0-9_]+$/, message: "用户名只能包含字母、数字和下划线", trigger: "blur" }],
  email: [{ required: true, message: "请输入邮箱", trigger: "blur" }, { type: "email", message: "请输入正确的邮箱格式", trigger: "blur" }],
  password: [{ required: true, message: "请输入密码", trigger: "blur" }, { min: 6, max: 30, message: "密码长度在6到30个字符", trigger: "blur" }, { pattern: /^(?=.*[a-zA-Z])(?=.*\d)/, message: "密码需包含字母和数字", trigger: "blur" }],
  confirmPassword: [{ required: true, message: "请确认密码", trigger: "blur" }, { validator: (rule, value, callback) => { if (value !== registerForm.password) { callback(new Error("两次输入的密码不一致")); } else { callback(); } }, trigger: "blur" }],
  agree: [{ validator: (rule, value, callback) => { if (!value) { callback(new Error("请同意服务条款和隐私政策")); } else { callback(); } }, trigger: "change" }],
};
const registerFormRef = ref(null);

const handleRegister = async () => {
  const valid = await registerFormRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  const username = registerForm.username.trim()
  const email = registerForm.email.trim()
  const password = registerForm.password
  try {
    const res = await register({ username, email, password })
    if (res.success) {
      ElMessage.success('注册成功，请使用刚注册的账号登录')
      router.push({ path: '/login', query: { username } })
    } else {
      ElMessage.error(res.message || '注册失败')
    }
  } catch (error) {
    ElMessage.error('注册失败：' + getErrorMessage(error))
  } finally {
    loading.value = false
  }
};
</script>

<style scoped lang="scss">
.register-container { min-height: 100vh; min-height: 100dvh; display: flex; align-items: center; justify-content: center; background: var(--bg-canvas); padding: var(--space-6); position: relative; overflow: hidden; }
.register-card { width: 100%; max-width: 420px; padding: var(--space-8); background: var(--glass-bg); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); border: 1px solid var(--glass-border); border-radius: var(--radius-2xl); box-shadow: var(--shadow-card); position: relative; z-index: 2; animation: slideInUp 0.6s ease-out; }
.register-header { text-align: center; margin-bottom: var(--space-6); }
.logo-icon { width: 56px; height: 56px; margin: 0 auto var(--space-3); background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); border-radius: var(--radius-lg); display: flex; align-items: center; justify-content: center; color: white; box-shadow: 0 4px 20px var(--accent-glow); }
.register-title { font-size: var(--text-xl); font-weight: var(--font-bold); margin-bottom: var(--space-2); background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
.register-subtitle { font-size: var(--text-sm); color: var(--text-tertiary); }
.register-form { margin-bottom: var(--space-5); :deep(.el-form-item) { margin-bottom: var(--space-4); } :deep(.el-input__wrapper) { border-radius: var(--radius-md); padding: var(--space-3) var(--space-4); box-shadow: none; border: 1px solid var(--border-default); background: var(--bg-surface); transition: all var(--transition-base); &:hover { border-color: var(--accent-mid); } &.is-focus { border-color: var(--accent-mid); box-shadow: 0 0 0 3px var(--accent-soft); } } :deep(.el-checkbox) { font-size: var(--text-sm); color: var(--text-secondary); } .link { color: var(--accent-mid); text-decoration: none; &:hover { text-decoration: underline; } } }
.register-btn { width: 100%; height: 48px; border-radius: var(--radius-md); font-size: var(--text-base); font-weight: var(--font-semibold); background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); border: none; color: #fff; transition: all var(--transition-base); &:hover { box-shadow: 0 4px 20px var(--accent-glow); transform: translateY(-1px); } }
.login-link { text-align: center; font-size: var(--text-sm); color: var(--text-tertiary); a { color: var(--accent-mid); font-weight: var(--font-medium); margin-left: var(--space-1); transition: color var(--transition-base); &:hover { color: var(--accent-end); } } }
.theme-toggle { position: absolute; top: var(--space-4); right: var(--space-4); width: 36px; height: 36px; border-radius: var(--radius-full); background: var(--bg-surface); border: 1px solid var(--border-default); display: flex; align-items: center; justify-content: center; cursor: pointer; transition: all var(--transition-base); color: var(--text-secondary); &:hover { border-color: var(--accent-border); color: var(--accent-mid); } }
.register-bg { position: absolute; inset: 0; z-index: 1; overflow: hidden; }
.bg-circle { position: absolute; border-radius: 50%; filter: blur(80px); opacity: 0.15; animation: float 20s ease-in-out infinite; }
.bg-circle-1 { width: 400px; height: 400px; background: var(--accent-mid); top: -100px; left: -100px; animation-delay: 0s; }
.bg-circle-2 { width: 300px; height: 300px; background: var(--cyan-mid); bottom: -50px; right: -50px; animation-delay: -5s; }
.bg-circle-3 { width: 250px; height: 250px; background: var(--accent-end); top: 50%; left: 50%; animation-delay: -10s; }
@keyframes slideInUp { from { opacity: 0; transform: translateY(30px); } to { opacity: 1; transform: translateY(0); } }
@keyframes float { 0%, 100% { transform: translate(0, 0) scale(1); } 33% { transform: translate(30px, -30px) scale(1.05); } 66% { transform: translate(-20px, 20px) scale(0.95); } }
</style>
