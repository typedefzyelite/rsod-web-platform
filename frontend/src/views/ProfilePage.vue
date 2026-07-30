<template>
  <div class="profile-page">
    <div class="page-header">
      <h1 class="page-title">个人中心</h1>
      <p class="page-subtitle">管理你的账户和集成</p>
    </div>

    <div class="profile-content">
      <!-- 用户信息卡片 -->
      <div class="user-info-card">
        <div class="user-avatar-section">
          <el-upload class="avatar-uploader" action="" :show-file-list="false" :before-upload="handleAvatarUpload">
            <el-avatar :size="100" class="user-avatar">
              <img v-if="profileForm.avatar" :src="profileForm.avatar" alt="头像" />
              <el-icon v-else :size="40"><UserFilled /></el-icon>
            </el-avatar>
            <div class="avatar-overlay">
              <el-icon :size="24"><Camera /></el-icon>
              <span>更换头像</span>
            </div>
          </el-upload>

          <div class="user-basic-info">
            <h2 class="user-name">
              {{ profileForm.username || '未设置用户名' }}
              <el-tag v-if="isGuest" size="small" type="info" class="guest-badge">游客模式</el-tag>
            </h2>
            <p class="user-email">{{ profileForm.email || '未设置邮箱' }}</p>
            <div class="user-tags">
              <el-tag size="small" :type="profileForm.role === 'guest' ? 'info' : 'success'" class="role-tag">
                {{ profileForm.role === 'guest' ? '游客' : (profileForm.role || '普通用户') }}
              </el-tag>
              <el-tag size="small" type="primary" v-if="profileForm.last_login">
                <el-icon><Clock /></el-icon>
                上次登录: {{ formatTime(profileForm.last_login) }}
              </el-tag>
            </div>
          </div>
        </div>
      </div>

      <!-- 编辑表单 -->
      <div class="profile-grid">
        <div class="edit-card">
          <h3 class="card-title">
            <el-icon><Edit /></el-icon>
            编辑资料
            <el-tag v-if="isGuest" size="small" type="warning" class="disabled-tag">游客不可编辑</el-tag>
          </h3>

          <el-form ref="profileFormRef" :model="profileForm" :rules="profileRules" label-position="top" class="profile-form" :disabled="isGuest">
            <el-form-item label="用户名" prop="username">
              <el-input v-model="profileForm.username" placeholder="请输入用户名">
                <template #prefix><el-icon><User /></el-icon></template>
              </el-input>
            </el-form-item>

            <el-form-item label="邮箱" prop="email">
              <el-input v-model="profileForm.email" placeholder="请输入邮箱" disabled>
                <template #prefix><el-icon><Message /></el-icon></template>
              </el-input>
            </el-form-item>

            <el-form-item label="个人简介">
              <el-input v-model="profileForm.bio" type="textarea" :rows="3" placeholder="介绍一下自己..." maxlength="200" show-word-limit />
            </el-form-item>

            <el-form-item>
              <el-button type="primary" class="save-btn" :loading="saving" @click="handleSaveProfile">
                <el-icon><Check /></el-icon>
                保存修改
              </el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="password-card">
          <h3 class="card-title">
            <el-icon><Lock /></el-icon>
            安全设置
            <el-tag v-if="isGuest" size="small" type="warning" class="disabled-tag">游客不可修改</el-tag>
          </h3>

          <el-form ref="passwordFormRef" :model="passwordForm" :rules="passwordRules" label-position="top" class="password-form" :disabled="isGuest">
            <el-form-item label="当前密码" prop="oldPassword">
              <el-input v-model="passwordForm.oldPassword" type="password" placeholder="请输入当前密码" show-password>
                <template #prefix><el-icon><Lock /></el-icon></template>
              </el-input>
            </el-form-item>

            <el-form-item label="新密码" prop="newPassword">
              <el-input v-model="passwordForm.newPassword" type="password" placeholder="请输入新密码" show-password>
                <template #prefix><el-icon><Lock /></el-icon></template>
              </el-input>
            </el-form-item>

            <el-form-item label="确认新密码" prop="confirmPassword">
              <el-input v-model="passwordForm.confirmPassword" type="password" placeholder="请再次输入新密码" show-password>
                <template #prefix><el-icon><Lock /></el-icon></template>
              </el-input>
            </el-form-item>

            <el-form-item>
              <el-button type="warning" class="password-btn" :loading="changingPassword" @click="handleChangePassword">
                <el-icon><Refresh /></el-icon>
                修改密码
              </el-button>
            </el-form-item>
          </el-form>
        </div>
      </div>

      <!-- 快捷操作 -->
      <div class="quick-actions-section">
        <h3 class="section-title"><el-icon><Operation /></el-icon>快捷操作</h3>

        <div class="quick-actions-grid">
          <div class="action-card" @click="router.push('/detection')">
            <div class="action-icon detect"><el-icon :size="28"><Picture /></el-icon></div>
            <span class="action-name">新建检测</span>
            <span class="action-desc">开始一次新的地类分析</span>
          </div>

          <div class="action-card" @click="router.push('/history')">
            <div class="action-icon history"><el-icon :size="28"><Clock /></el-icon></div>
            <span class="action-name">查看历史</span>
            <span class="action-desc">浏览检测记录</span>
          </div>

          <div class="action-card" @click="router.push('/qa')">
            <div class="action-icon qa"><el-icon :size="28"><ChatDotRound /></el-icon></div>
            <span class="action-name">AI问答</span>
            <span class="action-desc">获取智能帮助</span>
          </div>

          <div class="action-card" @click="exportData">
            <div class="action-icon export"><el-icon :size="28"><Download /></el-icon></div>
            <span class="action-name">导出数据</span>
            <span class="action-desc">导出个人数据</span>
          </div>

          <div class="action-card" @click="clearCache">
            <div class="action-icon cache"><el-icon :size="28"><Delete /></el-icon></div>
            <span class="action-name">清除缓存</span>
            <span class="action-desc">清理本地缓存</span>
          </div>

          <div class="action-card" @click="showApiDialog = true">
            <div class="action-icon api"><el-icon :size="28"><Connection /></el-icon></div>
            <span class="action-name">API密钥</span>
            <span class="action-desc">管理API访问</span>
          </div>
        </div>
      </div>

      <!-- API密钥对话框 -->
      <el-dialog v-model="showApiDialog" title="API密钥管理" width="600px">
        <div class="api-dialog-content">
          <el-alert type="info" :closable="false" show-icon class="api-alert">API密钥可用于访问后端服务，请妥善保管</el-alert>

          <div class="api-key-list">
            <div v-for="key in apiKeys" :key="key.id" class="api-key-item">
              <div class="api-key-info">
                <span class="api-key-name">{{ key.name }}</span>
                <span class="api-key-value">{{ maskApiKey(key.key) }}</span>
              </div>
              <div class="api-key-actions">
                <el-tag :type="key.active ? 'success' : 'info'" size="small">{{ key.active ? '激活' : '已禁用' }}</el-tag>
                <el-button size="small" @click="toggleKey(key)" :disabled="isGuest">{{ key.active ? '禁用' : '启用' }}</el-button>
                <el-button size="small" type="danger" @click="deleteKey(key.id)" :disabled="isGuest">删除</el-button>
              </div>
            </div>
          </div>

          <el-divider />

          <el-form @submit.prevent="createApiKey">
            <el-form-item label="密钥名称">
              <el-input v-model="newKeyName" placeholder="例如: 生产环境密钥" />
            </el-form-item>
            <el-button type="primary" :disabled="isGuest || !newKeyName" @click="createApiKey">
              <el-icon><Plus /></el-icon>
              生成新密钥
            </el-button>
          </el-form>
        </div>
      </el-dialog>

      <!-- 账户操作 -->
      <div class="account-actions">
        <el-button type="danger" plain @click="handleLogout">
          <el-icon><SwitchButton /></el-icon>
          退出登录
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, computed } from 'vue';
import { UserFilled, User, Message, Lock, Edit, Check, Refresh, Camera, Picture, Clock, ChatDotRound, SwitchButton, Operation, Download, Delete, Connection, Plus } from '@element-plus/icons-vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { useRouter } from 'vue-router';
import { getProfile, updateProfile, changePassword, uploadAvatar, exportUserData, getApiKeys, createApiKey as createApiKeyApi, deleteApiKey, toggleApiKey as toggleKeyApi } from '../api/profile';
import { logout } from '../api/auth';

const router = useRouter();
const saving = ref(false);
const changingPassword = ref(false);
const showApiDialog = ref(false);
const newKeyName = ref('');
const profileFormRef = ref(null);
const passwordFormRef = ref(null);

const profileForm = reactive({ username: '', email: '', bio: '', avatar: '', role: '', last_login: '' });
const passwordForm = reactive({ oldPassword: '', newPassword: '', confirmPassword: '' });
const apiKeys = ref([]);

const profileRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }, { min: 3, max: 20, message: '用户名长度在3到20个字符', trigger: 'blur' }],
  email: [{ required: true, message: '请输入邮箱', trigger: 'blur' }, { type: 'email', message: '请输入正确的邮箱格式', trigger: 'blur' }],
};

const passwordRules = {
  oldPassword: [{ required: true, message: '请输入当前密码', trigger: 'blur' }],
  newPassword: [{ required: true, message: '请输入新密码', trigger: 'blur' }, { min: 6, max: 30, message: '密码长度在6到30个字符', trigger: 'blur' }, { pattern: /^(?=.*[a-zA-Z])(?=.*\d)/, message: '密码需包含字母和数字', trigger: 'blur' }],
  confirmPassword: [{ required: true, message: '请确认新密码', trigger: 'blur' }, { validator: (rule, value, callback) => { if (value !== passwordForm.newPassword) { callback(new Error('两次输入的密码不一致')); } else { callback(); } }, trigger: 'blur' }],
};

const isGuest = computed(() => profileForm.role === 'guest');

const formatTime = (time) => {
  if (!time) return '未知';
  const date = new Date(time);
  const now = new Date();
  const diff = now - date;
  if (diff < 60 * 1000) return '刚刚';
  if (diff < 60 * 60 * 1000) return `${Math.floor(diff / 60000)}分钟前`;
  if (diff < 24 * 60 * 60 * 1000) return `${Math.floor(diff / 3600000)}小时前`;
  if (diff < 7 * 24 * 60 * 60 * 1000) return `${Math.floor(diff / 86400000)}天前`;
  return date.toLocaleDateString('zh-CN');
};

const maskApiKey = (key) => { if (!key || key.length < 10) return 'sk-***'; return key.substring(0, 8) + '***' + key.substring(key.length - 4); };

const handleAvatarUpload = async (file) => {
  const isImage = file.type.startsWith('image/');
  const isLt2M = file.size / 1024 / 1024 < 2;
  if (!isImage) { ElMessage.error('只能上传图片文件！'); return false; }
  if (!isLt2M) { ElMessage.error('图片大小不能超过 2MB！'); return false; }
  try {
    const formData = new FormData();
    formData.append('avatar', file);
    const res = await uploadAvatar(formData);
    if (res.success || res.avatar_url) { profileForm.avatar = res.avatar_url || URL.createObjectURL(file); ElMessage.success('头像上传成功'); }
  } catch (error) {
    ElMessage.error('头像上传失败，资料未被改动');
  }
  return false;
};

const handleSaveProfile = async () => {
  if (isGuest.value) { ElMessage.warning('游客模式无法修改资料'); return; }
  const valid = await profileFormRef.value.validate().catch(() => false);
  if (!valid) return;
  saving.value = true;
  try {
    const res = await updateProfile({ username: profileForm.username, bio: profileForm.bio });
    if (res.success) ElMessage.success('资料保存成功');
  } catch (error) { ElMessage.error('资料保存失败'); } finally { saving.value = false; }
};

const handleChangePassword = async () => {
  if (isGuest.value) { ElMessage.warning('游客模式无法修改密码'); return; }
  const valid = await passwordFormRef.value.validate().catch(() => false);
  if (!valid) return;
  changingPassword.value = true;
  try {
    const res = await changePassword({ old_password: passwordForm.oldPassword, new_password: passwordForm.newPassword });
    if (res.success) { ElMessage.success('密码修改成功'); passwordForm.oldPassword = ''; passwordForm.newPassword = ''; passwordForm.confirmPassword = ''; }
  } catch (error) { ElMessage.error('密码修改失败'); } finally { changingPassword.value = false; }
};

const exportData = async () => {
  try {
    ElMessage.info('正在准备导出数据...');
    const res = await exportUserData();
    if (res.download_url) { const link = document.createElement('a'); link.href = res.download_url; link.download = 'user_data_export.zip'; link.click(); ElMessage.success('导出成功'); }
  } catch (error) { ElMessage.error('数据导出失败'); }
};

const clearCache = () => {
  ElMessageBox.confirm('确定要清除本地缓存吗？', '确认清除', { type: 'warning' }).then(() => { localStorage.clear(); ElMessage.success('缓存已清除，请重新登录'); router.push('/login'); }).catch(() => {});
};

const createApiKey = async () => {
  if (!newKeyName.value) return;
  try {
    const res = await createApiKeyApi({ name: newKeyName.value });
    if (res.success && res.key) { apiKeys.value.push(res.key); ElMessage.success('API密钥创建成功'); ElMessage.info(`完整密钥: ${res.key.key}`); newKeyName.value = ''; }
  } catch (error) {
    ElMessage.error('API 密钥创建失败');
  }
};

const toggleKey = async (key) => {
  try { await toggleKeyApi(key.id); key.active = !key.active; ElMessage.success(key.active ? '密钥已启用' : '密钥已禁用'); } catch (error) { ElMessage.error('密钥状态修改失败'); }
};

const deleteKey = async (id) => {
  try { await ElMessageBox.confirm('确定要删除此密钥吗？', '确认删除', { type: 'warning' }); await deleteApiKey(id); apiKeys.value = apiKeys.value.filter(k => k.id !== id); ElMessage.success('密钥已删除'); } catch (error) { if (error !== 'cancel') ElMessage.error('密钥删除失败'); }
};

const handleLogout = async () => {
  try { await ElMessageBox.confirm('确定要退出登录吗？', '确认退出', { type: 'warning' }); await logout(); } catch (error) { if (error !== 'cancel') { console.error('退出登录错误:', error); } else { return; } } finally { localStorage.removeItem('token'); localStorage.removeItem('user'); ElMessage.success('已退出登录'); router.push('/login'); }
};

const fetchProfile = async () => {
  try {
    const res = await getProfile();
    if (res) { Object.assign(profileForm, { username: res.username || '', email: res.email || '', bio: res.bio || '', avatar: res.avatar || '', role: res.role || '普通用户', last_login: res.last_login || '' }); }
  } catch (error) {
    const localUser = JSON.parse(localStorage.getItem('user') || '{}');
    profileForm.username = localUser.username || '示例用户';
    profileForm.email = localUser.email || 'example@email.com';
    profileForm.role = localUser.role || '普通用户';
    profileForm.last_login = new Date().toISOString();
  }
};

const fetchApiKeys = async () => {
  try { const res = await getApiKeys(); if (res && res.keys) { apiKeys.value = res.keys; } } catch (error) { apiKeys.value = [{ id: 1, name: '默认密钥', key: 'sk-' + Math.random().toString(36).substring(2, 20), active: true, created_at: new Date(Date.now() - 7 * 24 * 3600000).toISOString() }]; }
};

onMounted(() => { fetchProfile(); fetchApiKeys(); });
</script>

<style scoped lang="scss">
.profile-page { width: 100%; display: flex; flex-direction: column; gap: var(--space-6); max-width: 1200px; margin: 0 auto; position: relative; z-index: 1; animation: fadeInUp 0.5s ease-out;

  .page-header { margin-bottom: var(--space-2);
    .page-title { font-size: var(--text-2xl); font-weight: var(--font-bold); background: linear-gradient(135deg, var(--accent-mid), var(--cyan-end)); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; margin-bottom: var(--space-2); }
    .page-subtitle { font-size: var(--text-sm); color: var(--text-tertiary); }
  }

  .profile-content { display: flex; flex-direction: column; gap: var(--space-6);

    .user-info-card { background: var(--glass-bg); backdrop-filter: blur(var(--glass-blur)); -webkit-backdrop-filter: blur(var(--glass-blur)); border: 1px solid var(--glass-border); border-radius: var(--radius-xl); padding: var(--space-6); box-shadow: var(--shadow-card);
      .user-avatar-section { display: flex; align-items: center; gap: var(--space-6);
        .avatar-uploader { position: relative; cursor: pointer;
          .user-avatar { border: 3px solid var(--accent-border); box-shadow: 0 4px 16px var(--accent-glow); transition: all var(--transition-base); }
          .avatar-overlay { position: absolute; top: 0; left: 0; right: 0; bottom: 0; border-radius: 50%; background: rgba(0, 0, 0, 0.6); display: flex; flex-direction: column; align-items: center; justify-content: center; opacity: 0; transition: all var(--transition-base); color: white; gap: var(--space-1); font-size: var(--text-xs); span { font-size: var(--text-xs); } }
          &:hover .avatar-overlay { opacity: 1; }
        }
        .user-basic-info { .user-name { font-size: var(--text-2xl); font-weight: var(--font-bold); margin-bottom: var(--space-2); color: var(--text-primary); display: flex; align-items: center; gap: var(--space-3); .guest-badge { border-radius: var(--radius-full); } }
          .user-email { font-size: var(--text-sm); color: var(--text-tertiary); margin-bottom: var(--space-3); }
          .user-tags { display: flex; flex-wrap: wrap; gap: var(--space-2); .role-tag { border-radius: var(--radius-full); } }
        }
      }
    }

    .profile-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: var(--space-5);
      .edit-card, .password-card { background: var(--glass-bg); backdrop-filter: blur(var(--glass-blur)); -webkit-backdrop-filter: blur(var(--glass-blur)); border: 1px solid var(--glass-border); border-radius: var(--radius-xl); padding: var(--space-6); box-shadow: var(--shadow-card);
        .card-title { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-lg); font-weight: var(--font-semibold); color: var(--text-primary); margin-bottom: var(--space-5); padding-bottom: var(--space-3); border-bottom: 1px solid var(--border-subtle); .disabled-tag { margin-left: auto; border-radius: var(--radius-full); } }
        .profile-form, .password-form { :deep(.el-form-item__label) { font-size: var(--text-sm); font-weight: var(--font-medium); color: var(--text-secondary); }
          :deep(.el-input__wrapper) { border-radius: var(--radius-md); padding: var(--space-3) var(--space-4); border: 1px solid var(--border-default); background: var(--bg-surface); transition: all var(--transition-base); &:hover { border-color: var(--accent-border); } &.is-focus { border-color: var(--accent-mid); box-shadow: 0 0 0 3px var(--accent-soft); } }
        }
        .save-btn, .password-btn { width: 100%; border-radius: var(--radius-md); font-weight: var(--font-semibold); padding: var(--space-3) var(--space-5);
          &.save-btn { background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); border: none; color: white; &:hover { box-shadow: 0 4px 16px var(--accent-glow); } }
          &.password-btn { background: linear-gradient(135deg, var(--color-warning-600), var(--color-warning)); border: none; color: white; &:hover { box-shadow: 0 4px 16px rgba(245, 158, 11, 0.3); } }
        }
      }
    }

    .section-title { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-lg); font-weight: var(--font-semibold); color: var(--text-primary); margin-bottom: var(--space-4); }

    .quick-actions-section { .quick-actions-grid { display: grid; grid-template-columns: repeat(6, 1fr); gap: var(--space-4);
      .action-card { background: var(--glass-bg); backdrop-filter: blur(12px); border: 1px solid var(--glass-border); border-radius: var(--radius-lg); padding: var(--space-5); display: flex; flex-direction: column; align-items: center; gap: var(--space-3); cursor: pointer; transition: all var(--transition-base); text-align: center;
        &:hover { transform: translateY(-4px); box-shadow: var(--shadow-card-hover); border-color: var(--accent-border); .action-icon { box-shadow: 0 6px 20px currentColor; } }
        .action-icon { width: 56px; height: 56px; border-radius: var(--radius-lg); display: flex; align-items: center; justify-content: center; color: white; transition: all var(--transition-base); &.detect { background: linear-gradient(135deg, var(--accent-start), var(--accent-end)); } &.history { background: linear-gradient(135deg, var(--cyan-start), var(--cyan-end)); } &.qa { background: linear-gradient(135deg, #8b5cf6, #a78bfa); } &.export { background: linear-gradient(135deg, #10b981, #34d399); } &.cache { background: linear-gradient(135deg, #ef4444, #f87171); } &.api { background: linear-gradient(135deg, #f59e0b, #fbbf24); } }
        .action-name { font-size: var(--text-sm); font-weight: var(--font-semibold); color: var(--text-primary); }
        .action-desc { font-size: var(--text-xs); color: var(--text-tertiary); }
      }
      @media (max-width: 1024px) { grid-template-columns: repeat(3, 1fr); }
      @media (max-width: 640px) { grid-template-columns: repeat(2, 1fr); }
    }}

    .api-dialog-content { .api-alert { margin-bottom: var(--space-5); }
      .api-key-list { display: flex; flex-direction: column; gap: var(--space-3); margin-bottom: var(--space-5); max-height: 300px; overflow-y: auto;
        .api-key-item { display: flex; justify-content: space-between; align-items: center; padding: var(--space-3) var(--space-4); background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md);
          .api-key-info { display: flex; flex-direction: column; gap: var(--space-1); .api-key-name { font-size: var(--text-sm); font-weight: var(--font-semibold); color: var(--text-primary); } .api-key-value { font-size: var(--text-xs); font-family: var(--font-mono); color: var(--text-tertiary); } }
          .api-key-actions { display: flex; gap: var(--space-2); align-items: center; }
        }
      }
    }

    .account-actions { display: flex; justify-content: flex-end; padding-top: var(--space-4); border-top: 1px solid var(--border-subtle); }
  }
}

@keyframes fadeInUp { from { opacity: 0; transform: translateY(20px); } to { opacity: 1; transform: translateY(0); } }

@media (max-width: 768px) { .profile-page { .profile-content { .user-info-card { .user-avatar-section { flex-direction: column; text-align: center; } } .profile-grid { grid-template-columns: 1fr; } } } }
</style>
