<!--
  TextInputPanel.vue — 指令输入面板 (/chat)

  布局：宽 800px，高度自适应内容
  挂载 & 内容变化时，通过 sendData 上报实际高度给 Qt
-->
<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { useQtBridge } from '@/composables/useQtBridge'

const { sendDataToQt } = useQtBridge()

// ── 输入 ───────────────────────────────────────────────
const inputText = ref('')
const inputRef  = ref(null)
const panelRef  = ref(null)

// ── 快捷指令 ───────────────────────────────────────────
const quickActions = [
  { icon: '🎮', label: '开CS2' },
  { icon: '🎬', label: '看电影' },
  { icon: '🌐', label: '搜攻略' },
  { icon: '🍜', label: '点外卖' },
  { icon: '💰', label: '查余额' },
  { icon: '🔒', label: '锁屏' },
]
const activeAction = ref(null)

// ── 高度上报 ───────────────────────────────────────────
let ro = null

function reportHeight() {
  const h = panelRef.value?.offsetHeight ?? 0
  sendDataToQt({ type: 2, data: { status: 'keyboard', height: h } })
}

onMounted(() => {
  nextTick(reportHeight)
  ro = new ResizeObserver(reportHeight)
  ro.observe(panelRef.value)
})

onBeforeUnmount(() => ro?.disconnect())

// ── 操作 ───────────────────────────────────────────────
function selectAction(item) {
  activeAction.value = item.label === activeAction.value ? null : item.label
  sendDataToQt({ type: 1, data: { action: item.label } })
}

function send() {
  const content = inputText.value.trim()
  if (!content) return
  sendDataToQt({ type: 1, data: { action: content } })
  inputText.value = ''
}

function handleKeydown(e) {
  if (e.key === 'Enter') {
    e.preventDefault()
    send()
  }
}

function close() {
  sendDataToQt({ type: 2, data: { status: 'voice' } })
}
</script>

<template>
  <div class="wrapper">
    <div class="panel" ref="panelRef">

      <!-- ── 输入行 ── -->
      <div class="input-row">
        <span class="cmd-icon">⌘</span>

        <input
          ref="inputRef"
          v-model="inputText"
          class="cmd-input"
          placeholder="告诉 MOII 你想做什么..."
          @keydown="handleKeydown"
          autofocus
        />

        <!-- 麦克风按钮 -->
        <button class="mic-btn" @click="close">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
            <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm-1-9c0-.55.45-1 1-1s1 .45 1 1v6c0 .55-.45 1-1 1s-1-.45-1-1V5zm6 6c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
          </svg>
        </button>

        <!-- 关闭按钮 -->
        <button class="esc-btn" @click="close">Esc 关闭</button>
      </div>

      <!-- ── 分隔线 ── -->
      <div class="divider"></div>

      <!-- ── 快捷指令 ── -->
      <div class="actions">
        <button
          v-for="item in quickActions"
          :key="item.label"
          class="action-btn"
          :class="{ active: activeAction === item.label }"
          @click="selectAction(item)"
        >
          <span class="action-icon">{{ item.icon }}</span>
          <span class="action-label">{{ item.label }}</span>
        </button>
      </div>

    </div>
  </div>
</template>

<style scoped>
/* 整体居中，背景透明交给 Qt */
.wrapper {
  width: 800px;
  margin: 0 auto;
  padding: 20px 0;
}

/* 主卡片 */
.panel {
  background: rgba(13, 11, 30, 0.96);
  border: 1.5px solid rgba(108, 99, 255, 0.55);
  border-radius: 16px;
  box-shadow:
    0 0 0 1px rgba(108, 99, 255, 0.1),
    0 8px 40px rgba(0, 0, 0, 0.5),
    0 0 60px rgba(108, 99, 255, 0.08);
  overflow: hidden;
}

/* ── 输入行 ── */
.input-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 18px 20px;
}

.cmd-icon {
  font-size: 22px;
  color: #7c6dff;
  flex-shrink: 0;
  line-height: 1;
}

.cmd-input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  font-size: 18px;
  color: rgba(220, 215, 255, 0.85);
  font-family: inherit;
  caret-color: #7c6dff;
}

.cmd-input::placeholder {
  color: rgba(180, 175, 220, 0.35);
}

/* 麦克风圆形按钮 */
.mic-btn {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: 2px solid rgba(108, 99, 255, 0.55);
  background: rgba(108, 99, 255, 0.12);
  color: #7c6dff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s;
}

.mic-btn:hover {
  background: rgba(108, 99, 255, 0.25);
  border-color: #7c6dff;
}

/* Esc 关闭胶囊 */
.esc-btn {
  padding: 7px 14px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(255, 255, 255, 0.04);
  color: rgba(200, 195, 230, 0.6);
  font-size: 13px;
  font-family: inherit;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s;
  white-space: nowrap;
}

.esc-btn:hover {
  background: rgba(255, 255, 255, 0.08);
  color: rgba(220, 215, 255, 0.85);
}

/* ── 分隔线 ── */
.divider {
  height: 1px;
  background: rgba(255, 255, 255, 0.06);
  margin: 0 20px;
}

/* ── 快捷指令区 ── */
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 16px 20px;
}

.action-btn {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 10px 18px;
  border-radius: 10px;
  border: 1px solid rgba(255, 255, 255, 0.07);
  background: rgba(255, 255, 255, 0.04);
  color: rgba(210, 205, 240, 0.8);
  font-size: 15px;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.18s;
}

.action-btn:hover {
  background: rgba(108, 99, 255, 0.12);
  border-color: rgba(108, 99, 255, 0.25);
  color: rgba(220, 215, 255, 0.95);
}

.action-btn.active {
  background: rgba(108, 99, 255, 0.22);
  border-color: rgba(108, 99, 255, 0.5);
  color: #fff;
}

.action-icon {
  font-size: 17px;
  line-height: 1;
}

.action-label {
  font-weight: 500;
}
</style>
