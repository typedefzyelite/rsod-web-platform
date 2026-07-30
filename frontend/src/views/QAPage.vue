<template>
  <div class="qa-page">
    <div class="page-header">
      <h1 class="page-title">AI 智能问答</h1>
      <p class="page-subtitle">关于土地利用分类、遥感影像判读与结果理解的问题，都可以问我</p>
    </div>

    <!-- AI配置面板 -->
    <div class="config-section">
      <div class="config-toggle" @click="showConfig = !showConfig">
        <el-icon><Setting /></el-icon>
        <span>AI对话配置</span>
        <span class="config-status" :class="aiStatus.class">
          <span class="status-dot"></span>
          {{ aiStatus.text }}
        </span>
        <el-icon class="toggle-arrow" :class="{ expanded: showConfig }"><ArrowDown /></el-icon>
      </div>

      <transition name="config-slide">
        <div class="config-panel" v-show="showConfig">
          <el-form :model="aiConfig" label-position="top" class="config-form" size="small">
            <div class="config-row">
              <el-form-item label="AI模型" class="form-item">
                <el-input v-model="aiConfig.model" placeholder="输入模型名称，如 qwen-plus、deepseek-chat" class="full-width" />
              </el-form-item>

              <el-form-item label="API密钥" class="form-item">
                <el-input v-model="aiConfig.apiKey" type="password" placeholder="sk-..." show-password class="full-width" />
              </el-form-item>

              <el-form-item label="API地址" class="form-item">
                <el-input v-model="aiConfig.apiBaseUrl" placeholder="如 https://dashscope.aliyuncs.com/compatible-mode/v1" class="full-width" />
              </el-form-item>
            </div>

            <div class="config-row">
              <el-form-item label="温度 (0-2)" class="form-item">
                <el-slider
                  v-model="aiConfig.temperature"
                  :min="0"
                  :max="2"
                  :step="0.1"
                  :marks="{ 0: '精确', 1: '平衡', 2: '创意' }"
                  show-input
                  input-size="small"
                />
              </el-form-item>

              <el-form-item label="系统提示词" class="form-item">
                <el-input
                  v-model="aiConfig.systemPrompt"
                  type="textarea"
                  :rows="2"
                  placeholder="你是一个土地利用分类专家..."
                />
              </el-form-item>
            </div>

            <div class="config-actions-row">
              <el-button type="primary" size="small" @click="saveAiConfig">
                <el-icon><Check /></el-icon>
                保存
              </el-button>
              <el-button size="small" @click="testConnection" :loading="testing">
                <el-icon><Connection /></el-icon>
                测试连接
              </el-button>
              <el-button size="small" @click="resetConfig">
                <el-icon><RefreshLeft /></el-icon>
                重置
              </el-button>
            </div>
          </el-form>
        </div>
      </transition>
    </div>

    <div class="chat-container">
      <!-- 快捷问题 -->
      <div class="quick-questions" v-if="messages.length <= 1">
        <p class="quick-title">你可以问我：</p>
        <div class="quick-list">
          <el-button
            v-for="q in quickQuestions"
            :key="q"
            size="small"
            class="quick-btn"
            @click="sendQuickQuestion(q)"
          >
            {{ q }}
          </el-button>
        </div>
      </div>

      <!-- 消息列表 -->
      <div class="chat-messages" ref="messagesContainer">
        <div
          v-for="(msg, index) in messages"
          :key="index"
          class="message"
          :class="msg.role + '-message'"
        >
          <div class="message-avatar">
            <el-icon v-if="msg.role === 'ai'"><ChatDotRound /></el-icon>
            <el-icon v-else><User /></el-icon>
          </div>
          <div class="message-content">
            <div class="message-text" v-html="formatMessage(msg.content)"></div>
            <div class="message-time">{{ msg.time }}</div>
          </div>
        </div>

        <!-- 加载中 -->
        <div v-if="streaming" class="message ai-message">
          <div class="message-avatar">
            <el-icon><ChatDotRound /></el-icon>
          </div>
          <div class="message-content">
            <div class="typing-indicator">
              <span></span>
              <span></span>
              <span></span>
            </div>
          </div>
        </div>
      </div>

      <!-- 输入区 -->
      <div class="chat-input">
        <div class="input-wrapper">
          <el-input
            v-model="question"
            type="textarea"
            :placeholder="streaming ? 'AI正在回答中...' : '请输入你关于土地利用分类的问题...'"
            :rows="2"
            :disabled="streaming"
            @keydown.enter.exact.prevent="handleSend"
            resize="none"
            class="modern-input"
          />
          <div class="input-actions">
            <span class="input-tip">按 Enter 发送</span>
            <el-button
              type="primary"
              class="send-btn"
              :loading="streaming"
              :disabled="!question.trim() || streaming"
              @click="handleSend"
            >
              <el-icon v-if="!streaming"><Promotion /></el-icon>
              <span v-else>回答中</span>
            </el-button>
          </div>
        </div>
      </div>
    </div>

    <!-- 清空对话 -->
    <div class="page-actions">
      <el-button size="small" @click="clearChat" :disabled="messages.length <= 1">
        <el-icon><Delete /></el-icon>
        清空对话
      </el-button>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, nextTick, onMounted } from "vue";
import { ChatDotRound, User, Promotion, Delete, Setting, ArrowDown, Check, Connection, RefreshLeft } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";

const question = ref("");
const streaming = ref(false);
const messagesContainer = ref(null);
const showConfig = ref(false);
const testing = ref(false);
const messageHistory = ref([]);

const aiConfig = reactive({
  model: '',
  apiKey: '',
  apiBaseUrl: '',
  temperature: 0.7,
  systemPrompt: '你是一个土地利用分类专家，擅长基于遥感影像特征识别和分类地物类型。请为用户提供专业、准确的分析建议。',
});

const aiStatus = computed(() => {
  if (!aiConfig.model || !aiConfig.apiKey || !aiConfig.apiBaseUrl) {
    return { text: '未配置', class: 'inactive' };
  }
  return { text: '已配置', class: 'active' };
});

const messages = ref([
  {
    role: "ai",
    content:
      "你好！我是土地利用分类 AI 助手。有任何关于地类识别、遥感影像判读的问题都可以问我。\n\n💡 提示：点击上方「AI对话配置」可自定义 API 信息，支持通义千问、DeepSeek、Ollama 等所有兼容 OpenAI 格式的 API。",
    time: getCurrentTime(),
  },
]);

const quickQuestions = [
  "什么是耕地？如何识别？",
  "林地和草地有什么区别？",
  "建设用地包含哪些类型？",
  "如何提高分类准确率？",
  "分类结果中的颜色代表什么？",
];

function getCurrentTime() {
  const now = new Date();
  return now.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

function formatMessage(content) {
  return content
    .replace(/```([\s\S]*?)```/g, "<pre><code>$1</code></pre>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\n/g, "<br>");
}

function scrollToBottom() {
  nextTick(() => {
    if (messagesContainer.value) {
      messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight;
    }
  });
}

function sendQuickQuestion(q) {
  question.value = q;
  handleSend();
}

async function handleSend() {
  if (!question.value.trim() || streaming.value) return;

  const userText = question.value.trim();
  messages.value.push({ role: "user", content: userText, time: getCurrentTime() });
  messageHistory.value.push({ role: "user", content: userText });
  question.value = "";
  scrollToBottom();

  streaming.value = true;

  const aiMsgIndex = messages.value.length;
  messages.value.push({ role: "ai", content: "", time: getCurrentTime() });

  try {
    if (!aiConfig.model || !aiConfig.apiKey || !aiConfig.apiBaseUrl) {
      throw new Error("请先配置 API 信息：点击顶部的「AI对话配置」填写模型、密钥和地址");
    }
    const baseUrl = aiConfig.apiBaseUrl.replace(/\/+$/, '');
    const url = `${baseUrl}/chat/completions`;

    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${aiConfig.apiKey}`,
      },
      body: JSON.stringify({
        model: aiConfig.model,
        messages: [
          { role: "system", content: aiConfig.systemPrompt },
          ...messageHistory.value.slice(-10),
        ],
        temperature: aiConfig.temperature,
        stream: true,
      }),
    });

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(errData.error?.message || errData.message || `HTTP ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let fullContent = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";

      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed || trimmed === "data: [DONE]") continue;
        if (!trimmed.startsWith("data: ")) continue;

        try {
          const json = JSON.parse(trimmed.slice(6));
          const delta = json.choices?.[0]?.delta?.content;
          if (delta) {
            fullContent += delta;
            messages.value[aiMsgIndex].content = fullContent;
            scrollToBottom();
          }
        } catch { /* ignore */ }
      }
    }

    messageHistory.value.push({ role: "assistant", content: fullContent });
    if (!fullContent) {
      messages.value[aiMsgIndex].content = "AI 返回了空回复";
    } else {
      ElMessage.success("回答完成");
    }
  } catch (error) {
    console.error("AI对话错误:", error);
    streaming.value = false;
    let hint = error.message;
    if (error.message.includes('Failed to fetch')) {
      hint = '网络连接失败，请检查 API 地址是否正确';
    } else if (error.message.includes('401') || error.message.includes('Unauthorized')) {
      hint = 'API 密钥无效，请检查密钥是否正确';
    } else if (error.message.includes('404')) {
      hint = '模型不存在或 API 地址错误\n\n常见API地址：\n• 通义千问: https://dashscope.aliyuncs.com/compatible-mode/v1\n• DeepSeek: https://api.deepseek.com/v1\n• Ollama本地: http://localhost:11434/v1';
    }
    messages.value[aiMsgIndex].content = `❌ 请求失败：${hint}`;
  } finally {
    streaming.value = false;
    scrollToBottom();
  }
}

function clearChat() {
  messages.value = [messages.value[0]];
  messageHistory.value = [];
  ElMessage.success("对话已清空");
}

function saveAiConfig() {
  if (!aiConfig.model || !aiConfig.apiKey || !aiConfig.apiBaseUrl) {
    ElMessage.warning("请填写完整的配置（模型+密钥+地址）");
    return;
  }
  localStorage.setItem("aiConfig", JSON.stringify(aiConfig));
  ElMessage.success("配置已保存");
}

async function testConnection() {
  if (!aiConfig.apiKey || !aiConfig.apiBaseUrl) {
    ElMessage.warning("请先填写 API 密钥和地址");
    return;
  }
  testing.value = true;
  try {
    const baseUrl = aiConfig.apiBaseUrl.replace(/\/+$/, '');
    const response = await fetch(`${baseUrl}/chat/completions`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": `Bearer ${aiConfig.apiKey}` },
      body: JSON.stringify({ model: aiConfig.model || "gpt-3.5-turbo", messages: [{ role: "user", content: "你好" }], max_tokens: 5 }),
    });
    if (response.ok) { ElMessage.success("连接成功！"); }
    else { const err = await response.json().catch(() => ({})); ElMessage.error("失败：" + (err.error?.message || `HTTP ${response.status}`)); }
  } catch (error) { ElMessage.error("连接失败：" + error.message); } finally { testing.value = false; }
}

function resetConfig() {
  aiConfig.model = '';
  aiConfig.apiKey = '';
  aiConfig.apiBaseUrl = '';
  aiConfig.temperature = 0.7;
  aiConfig.systemPrompt = '你是一个土地利用分类专家，擅长基于遥感影像特征识别和分类地物类型。请为用户提供专业、准确的分析建议。';
  ElMessage.success("已重置");
}

function loadAiConfig() {
  const cached = localStorage.getItem("aiConfig");
  if (cached) {
    try { Object.assign(aiConfig, JSON.parse(cached)); } catch (e) { /* ignore */ }
  }
}

onMounted(() => { scrollToBottom(); loadAiConfig(); });
</script>

<style scoped lang="scss">
.qa-page {
  width: 100%;
  height: calc(100vh - var(--header-height) - var(--space-6) * 2);
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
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

  // AI配置区域
  .config-section {
    .config-toggle {
      display: flex;
      align-items: center;
      gap: var(--space-3);
      padding: var(--space-3) var(--space-4);
      background: var(--glass-bg);
      backdrop-filter: blur(12px);
      border: 1px solid var(--glass-border);
      border-radius: var(--radius-lg);
      cursor: pointer;
      transition: all var(--transition-base);
      font-size: var(--text-sm);
      font-weight: var(--font-medium);
      color: var(--text-primary);

      &:hover {
        border-color: var(--accent-border);
        background: var(--accent-soft);
      }

      .config-status {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        font-size: var(--text-xs);
        padding: 2px var(--space-2);
        border-radius: var(--radius-full);

        .status-dot {
          width: 6px;
          height: 6px;
          border-radius: 50%;
        }

        &.active {
          background: rgba(16, 185, 129, 0.1);
          color: #10b981;
          .status-dot { background: #10b981; }
        }

        &.inactive {
          background: rgba(239, 68, 68, 0.1);
          color: #ef4444;
          .status-dot { background: #ef4444; }
        }
      }

      .toggle-arrow {
        margin-left: auto;
        transition: transform var(--transition-base);

        &.expanded {
          transform: rotate(180deg);
        }
      }
    }

    .config-panel {
      margin-top: var(--space-2);
      padding: var(--space-5);
      background: var(--glass-bg);
      backdrop-filter: blur(12px);
      border: 1px solid var(--glass-border);
      border-radius: var(--radius-lg);

      .config-form {
        .config-row {
          display: grid;
          grid-template-columns: repeat(3, 1fr);
          gap: var(--space-4);

          .form-item { margin-bottom: var(--space-4); }
          .full-width { width: 100%; }
        }

        .form-hint { font-size: var(--text-xs); color: var(--text-tertiary); margin-top: var(--space-1); display: block;
          &.warning { color: var(--color-warning); }
        }

        .config-actions-row {
          display: flex;
          gap: var(--space-3);
          margin-top: var(--space-2);
        }

        :deep(.el-input__wrapper) {
          border-radius: var(--radius-md);
          transition: all var(--transition-base);

          &:hover {
            border-color: var(--accent-border);
          }

          &.is-focus {
            border-color: var(--accent-mid);
            box-shadow: 0 0 0 3px var(--accent-soft);
          }
        }

        :deep(.el-slider__runway) {
          margin-right: 20px;
        }
      }
    }
  }

  .chat-container {
    flex: 1;
    background: var(--glass-bg);
    backdrop-filter: blur(var(--glass-blur));
    -webkit-backdrop-filter: blur(var(--glass-blur));
    border: 1px solid var(--glass-border);
    border-radius: var(--radius-xl);
    box-shadow: var(--shadow-card);
    display: flex;
    flex-direction: column;
    overflow: hidden;
    min-height: 0;
    position: relative;

    .quick-questions {
      padding: var(--space-5);
      border-bottom: 1px solid var(--border-subtle);

      .quick-title {
        font-size: var(--text-sm);
        color: var(--text-secondary);
        margin-bottom: var(--space-3);
      }

      .quick-list {
        display: flex;
        flex-wrap: wrap;
        gap: var(--space-2);

        .quick-btn {
          border-radius: var(--radius-full);
          background: var(--accent-soft);
          border: 1px solid var(--accent-border);
          color: var(--accent-mid);
          transition: all var(--transition-base);

          &:hover {
            background: var(--accent-mid);
            color: white;
            transform: translateY(-2px);
            box-shadow: 0 4px 12px var(--accent-glow);
          }
        }
      }
    }

    .chat-messages {
      flex: 1;
      padding: var(--space-5);
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: var(--space-4);
      scroll-behavior: smooth;

      &::-webkit-scrollbar {
        width: 6px;
      }

      &::-webkit-scrollbar-track {
        background: transparent;
      }

      &::-webkit-scrollbar-thumb {
        background: var(--border-default);
        border-radius: var(--radius-full);

        &:hover {
          background: var(--border-strong);
        }
      }

      .message {
        display: flex;
        gap: var(--space-3);
        max-width: 85%;
        animation: messageSlide 0.3s ease-out;

        .message-avatar {
          width: 36px;
          height: 36px;
          border-radius: var(--radius-full);
          display: flex;
          align-items: center;
          justify-content: center;
          flex-shrink: 0;
          font-size: 18px;
        }

        .message-content {
          background: var(--bg-surface);
          padding: var(--space-3) var(--space-4);
          border-radius: var(--radius-lg) var(--radius-lg) var(--radius-lg) var(--radius-sm);
          line-height: var(--leading-relaxed);
          font-size: var(--text-sm);
          border: 1px solid var(--border-subtle);
          max-width: 100%;
          word-wrap: break-word;

          .message-text {
            margin-bottom: var(--space-2);

            :deep(pre) {
              background: var(--bg-canvas);
              padding: var(--space-3);
              border-radius: var(--radius-md);
              overflow-x: auto;
              margin: var(--space-2) 0;

              code {
                font-family: var(--font-mono);
                font-size: var(--text-xs);
              }
            }

            :deep(code) {
              font-family: var(--font-mono);
              padding: 1px 6px;
              border-radius: var(--radius-sm);
              background: var(--bg-canvas);
              font-size: var(--text-xs);
            }
          }

          .message-time {
            font-size: var(--text-xs);
            color: var(--text-tertiary);
            text-align: right;
          }
        }

        &.ai-message {
          align-self: flex-start;

          .message-avatar {
            background: linear-gradient(135deg, var(--accent-start), var(--accent-end));
            color: white;
            box-shadow: 0 2px 12px var(--accent-glow);
          }
        }

        &.user-message {
          flex-direction: row-reverse;
          align-self: flex-end;

          .message-avatar {
            background: linear-gradient(135deg, var(--cyan-start), var(--cyan-end));
            color: white;
            box-shadow: 0 2px 12px var(--cyan-glow);
          }

          .message-content {
            background: var(--cyan-soft);
            border-radius: var(--radius-lg) var(--radius-lg) var(--radius-sm) var(--radius-lg);
            border-color: rgba(6, 182, 212, 0.2);
          }
        }
      }

      .typing-indicator {
        display: flex;
        gap: 6px;
        padding: var(--space-2) 0;

        span {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: var(--accent-mid);
          animation: typing 1.4s infinite;

          &:nth-child(2) {
            animation-delay: 0.2s;
          }

          &:nth-child(3) {
            animation-delay: 0.4s;
          }
        }
      }
    }

    .chat-input {
      padding: var(--space-4) var(--space-5);
      border-top: 1px solid var(--border-subtle);
      background: rgba(255, 255, 255, 0.02);

      .input-wrapper {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
      }

      .modern-input {
        :deep(.el-textarea__inner) {
          border-radius: var(--radius-lg);
          padding: var(--space-3) var(--space-4);
          border: 1px solid var(--border-default);
          background: var(--bg-surface);
          transition: all var(--transition-base);
          font-size: var(--text-sm);

          &:focus {
            border-color: var(--accent-mid);
            box-shadow: 0 0 0 3px var(--accent-soft);
          }
        }
      }

      .input-actions {
        display: flex;
        justify-content: space-between;
        align-items: center;

        .input-tip {
          font-size: var(--text-xs);
          color: var(--text-tertiary);
        }

        .send-btn {
          border-radius: var(--radius-md);
          background: linear-gradient(135deg, var(--accent-start), var(--accent-end));
          border: none;
          color: #fff;
          font-weight: var(--font-semibold);
          padding: var(--space-2) var(--space-5);
          transition: all var(--transition-base);

          &:hover:not(:disabled) {
            box-shadow: 0 4px 16px var(--accent-glow);
            transform: translateY(-1px);
          }

          &:disabled {
            opacity: 0.5;
            cursor: not-allowed;
          }
        }
      }
    }
  }

  .page-actions {
    display: flex;
    justify-content: flex-end;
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

@keyframes messageSlide {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes typing {
  0%, 60%, 100% {
    transform: translateY(0);
    opacity: 0.4;
  }
  30% {
    transform: translateY(-8px);
    opacity: 1;
  }
}

@media (max-width: 768px) {
  .qa-page {
    height: auto;
    min-height: 600px;

    .chat-container {
      .chat-messages {
        .message {
          max-width: 95%;
        }
      }
    }

    .config-section {
      .config-panel {
        .config-form {
          .config-row {
            grid-template-columns: 1fr;
          }
        }
      }
    }
  }

  .input-tip.warning {
    color: var(--color-warning);
  }
}

// 配置面板动画
.config-slide-enter-active,
.config-slide-leave-active {
  transition: all 0.3s ease;
}

.config-slide-enter-from,
.config-slide-leave-to {
  opacity: 0;
  transform: translateY(-10px);
}
</style>
