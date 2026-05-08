<script setup>
import { ref, computed, shallowRef, markRaw } from 'vue'
import MoiiChatView from './MoiiChatView.vue'
import MoiiStatsView from './MoiiStatsView.vue'
import MoiiMapView from './MoiiMapView.vue'
import MoiiConciergeView from './MoiiConciergeView.vue'
import MoiiOrderView from './MoiiOrderView.vue'
import MoiiProfileView from './MoiiProfileView.vue'
import { useQtBridge } from '../composables/useQtBridge.js'

const { qtBridge } = useQtBridge()
const tab = ref('chat')
let tabSwitchable = true

function switchTab(k) {
  if (!tabSwitchable || tab.value === k) return
  tab.value = k
  tabSwitchable = false
  setTimeout(() => { tabSwitchable = true }, 500)
}

const TAB_COMPONENTS = {
  chat: markRaw(MoiiChatView),
  stats: markRaw(MoiiStatsView),
  map: markRaw(MoiiMapView),
  concierge: markRaw(MoiiConciergeView),
  order: markRaw(MoiiOrderView),
  me: markRaw(MoiiProfileView),
}
const currentComponent = computed(() => TAB_COMPONENTS[tab.value])

function onMaximize() {
  if (qtBridge.value?.triggerAction) {
    qtBridge.value.triggerAction('maximize')
  }
}

function onClose() {
  if (qtBridge.value?.triggerAction) {
    qtBridge.value.triggerAction('close')
  }
}

const TABS = [
  { k: 'chat', l: '对话', icon: 'chat' },
  // 以下 tab 暂时屏蔽，数据为假数据
  // { k: 'stats', l: '战绩', icon: 'stats' },
  // { k: 'map', l: '场内', icon: 'map' },
  // { k: 'concierge', l: '管家', icon: 'bell' },
  // { k: 'order', l: '点单', icon: 'order', ext: '8+' },
  // { k: 'me', l: '我的', icon: 'user', ext: '8+' },
]

// SVG icon paths
const icons = {
  chat: 'M4 5h16v11H9l-5 4V5z',
  stats: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  map: 'M9 4L3 6v14l6-2 6 2 6-2V4l-6 2-6-2z',
  bell: 'M6 17V11a6 6 0 1112 0v6l2 2H4l2-2z',
  order: 'M6 7h12l-1 13H7L6 7z',
  user: 'M12 12a4 4 0 100-8 4 4 0 000 8z',
}
const icons2 = {
  map: 'M9 4v14M15 6v14',
  bell: 'M10 21h4',
  order: 'M9 7V5a3 3 0 016 0v2',
  user: 'M4 21v-1a6 6 0 016-6h4a6 6 0 016 6v1',
}
</script>

<template>
  <div class="moii-shell">
    <!-- Ambient glow -->
    <div class="ambient-glow" />

    <!-- Title bar -->
    <div class="title-bar">
      <div class="title-left">
        <div class="logo-box">
          <img src="/moii_logo.png" alt="MOII" class="logo-img" />
        </div>
        <span class="title-name">MOII</span>
        <span class="title-mode">管家模式</span>
        <span class="online-badge">
          <span class="online-dot" />
          ONLINE
        </span>
      </div>
      <div class="title-actions">
        <button class="title-btn" title="放大" @click="onMaximize">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 4h7v2H6v5H4V4zm16 0v7h-2V6h-5V4h7zM4 20v-7h2v5h5v2H4zm16 0h-7v-2h5v-5h2v7z" />
          </svg>
        </button>
        <button class="title-btn" title="关闭" @click="onClose">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>
    </div>

    <!-- Body -->
    <div class="body">
      <!-- Sidebar -->
      <div class="sidebar">
        <button
          v-for="t in TABS"
          :key="t.k"
          class="tab-btn"
          :class="{ active: tab === t.k }"
          @click="switchTab(t.k)"
          :title="t.l"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path :d="icons[t.icon]" />
            <path v-if="icons2[t.icon]" :d="icons2[t.icon]" />
          </svg>
          <span class="tab-label">{{ t.l }}</span>
          <span v-if="t.ext" class="tab-ext">{{ t.ext }}</span>
        </button>
      </div>

      <!-- Content -->
      <div class="content">
        <KeepAlive>
          <component :is="currentComponent" :key="tab" />
        </KeepAlive>
      </div>
    </div>

    <!-- Footer -->
    <div class="footer">
      <span>MOII · 成都太古里 · 会员 #0284</span>
      <span>账单充值由 8+ 处理 · ⌘K</span>
    </div>
  </div>
</template>

<style scoped>
.moii-shell {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  background: var(--moii-bg0);
  border: 1px solid var(--moii-line-strong);
  border-radius: 14px;
  overflow: hidden;
  position: relative;
  font-family: var(--moii-font-ui);
  color: var(--moii-text0);
}

.ambient-glow {
  position: absolute;
  top: -80px;
  right: -80px;
  width: 200px;
  height: 200px;
  background: radial-gradient(circle, color-mix(in oklch, var(--moii-accent) 18%, transparent), transparent 70%);
  pointer-events: none;
  z-index: 0;
}

/* Title bar */
.title-bar {
  padding: 10px 14px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--moii-line);
  background: linear-gradient(180deg, var(--moii-bg1), var(--moii-bg0));
  position: relative;
  z-index: 1;
  flex-shrink: 0;
}

.title-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.logo-box {
  width: 22px;
  height: 22px;
  border-radius: 5px;
  background: #1F6BFF;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 3px;
}

.logo-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  filter: brightness(0) invert(1);
}

.title-name {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.16em;
  color: var(--moii-text0);
}

.title-mode {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.12em;
}

.online-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-accent);
  padding: 2px 6px;
  margin-left: 6px;
  background: color-mix(in oklch, var(--moii-accent) 10%, transparent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 25%, transparent);
  border-radius: 3px;
  letter-spacing: 0.08em;
}

.online-dot {
  width: 4px;
  height: 4px;
  background: var(--moii-accent);
  border-radius: 99px;
  box-shadow: 0 0 6px var(--moii-accent);
}

.title-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.title-btn {
  background: transparent;
  border: none;
  cursor: pointer;
  color: var(--moii-text1);
  padding: 6px;
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.title-btn:hover {
  background: var(--moii-bg2);
  color: var(--moii-text0);
}

/* Body */
.body {
  flex: 1;
  display: flex;
  overflow: hidden;
  position: relative;
  z-index: 1;
}

/* Sidebar */
.sidebar {
  width: 56px;
  border-right: 1px solid var(--moii-line);
  padding: 10px 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
  background: var(--moii-bg1);
  flex-shrink: 0;
}

.tab-btn {
  width: 100%;
  padding: 10px 0;
  background: transparent;
  border: none;
  border-left: 2px solid transparent;
  color: var(--moii-text1);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  position: relative;
  font-family: var(--moii-font-ui);
}

.tab-btn.active {
  border-left-color: var(--moii-accent);
  color: var(--moii-accent);
}

.tab-label {
  font-size: 15px;
  letter-spacing: 0.08em;
}

.tab-ext {
  position: absolute;
  top: 6px;
  right: 6px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.06em;
  padding: 1px 3px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--moii-line);
  border-radius: 2px;
}

/* Content */
.content {
  flex: 1;
  position: relative;
  overflow: hidden;
}

/* Footer */
.footer {
  padding: 6px 14px;
  border-top: 1px solid var(--moii-line);
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.08em;
  background: var(--moii-bg1);
  position: relative;
  z-index: 1;
  flex-shrink: 0;
}
</style>
