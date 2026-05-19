<template>
  <div class="qa-page">
    <div class="page-header">
      <h1 class="page-title">AI 智能问答</h1>
      <p class="page-subtitle">关于遥感目标检测的任何问题，都可以问我</p>
    </div>

    <div class="chat-container">
      <div ref="messagesRef" class="chat-messages">
        <div
          v-for="(msg, index) in messages"
          :key="index"
          class="message"
          :class="msg.role === 'user' ? 'user-message' : 'ai-message'"
        >
          <div class="message-avatar">
            <el-icon v-if="msg.role === 'ai'"><ChatDotRound /></el-icon>
            <el-icon v-else><User /></el-icon>
          </div>
          <div class="message-content">{{ msg.content }}</div>
        </div>
      </div>

      <div class="chat-input">
        <el-input
          v-model="question"
          type="textarea"
          placeholder="请输入你的问题..."
          :rows="3"
          @keydown.enter.exact.prevent="sendMessage"
        />
        <el-button type="primary" class="send-btn" :loading="sending" @click="sendMessage">
          发送
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, nextTick, onMounted } from 'vue'
import { ChatDotRound, User } from '@element-plus/icons-vue'

const question = ref('')
const sending = ref(false)
const messagesRef = ref(null)

const messages = ref([
  {
    role: 'ai',
    content:
      '你好！我是遥感目标检测 AI 助手。我可以帮你解答关于飞机、油罐、操场、立交桥、农业病虫害等遥感目标检测的相关问题，也可以为你提供检测结果的详细分析。',
  },
])

const scrollToBottom = async () => {
  await nextTick()
  if (messagesRef.value) {
    messagesRef.value.scrollTop = messagesRef.value.scrollHeight
  }
}

const sendMessage = async () => {
  const text = question.value.trim()
  if (!text || sending.value) return

  messages.value.push({ role: 'user', content: text })
  question.value = ''
  await scrollToBottom()

  sending.value = true
  setTimeout(async () => {
    messages.value.push({
      role: 'ai',
      content: `关于「${text}」：这是演示回复。实际项目中可对接大模型 API 获取专业解答。`,
    })
    sending.value = false
    await scrollToBottom()
  }, 800)
}

onMounted(scrollToBottom)
</script>

<style scoped lang="scss">
.qa-page {
  width: 100%;
  height: calc(100vh - 112px);
  display: flex;
  flex-direction: column;

  .page-header {
    margin-bottom: 24px;
    flex-shrink: 0;

    .page-title {
      font-size: 24px;
      font-weight: 600;
      color: var(--text-primary);
      margin-bottom: 8px;
    }

    .page-subtitle {
      font-size: 14px;
      color: var(--text-secondary);
    }
  }

  .chat-container {
    flex: 1;
    min-height: 0;
    background-color: #ffffff;
    border-radius: 10px;
    box-shadow: var(--card-shadow);
    display: flex;
    flex-direction: column;

    .chat-messages {
      flex: 1;
      padding: 20px;
      overflow-y: auto;

      .message {
        display: flex;
        margin-bottom: 20px;

        .message-avatar {
          width: 36px;
          height: 36px;
          border-radius: 50%;
          background-color: var(--primary-color);
          color: white;
          display: flex;
          align-items: center;
          justify-content: center;
          margin-right: 12px;
          flex-shrink: 0;
        }

        .message-content {
          background-color: #f3f4f6;
          padding: 12px 16px;
          border-radius: 0 12px 12px 12px;
          max-width: 70%;
          line-height: 1.6;
          font-size: 14px;
          white-space: pre-wrap;
        }

        &.user-message {
          flex-direction: row-reverse;

          .message-avatar {
            margin-right: 0;
            margin-left: 12px;
            background-color: #60a5fa;
          }

          .message-content {
            background-color: var(--primary-light);
            border-radius: 12px 0 12px 12px;
          }
        }
      }
    }

    .chat-input {
      padding: 20px;
      border-top: 1px solid var(--border-color);
      display: flex;
      gap: 12px;
      flex-shrink: 0;

      .el-input {
        flex: 1;
      }

      .send-btn {
        width: 100px;
        align-self: flex-end;
      }
    }
  }
}
</style>
