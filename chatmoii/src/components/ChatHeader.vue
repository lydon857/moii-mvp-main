<!--
  ChatHeader.vue — 顶部状态栏

  Props:
    stats  { tokens, latency, queries, ctx } — 实时统计数据
  Emits:
    clear  — 点击关闭按钮时，通知父组件清空消息列表
-->
<script setup>
defineProps({
  stats: {
    type: Object,
    required: true,
  },
})

const emit = defineEmits(['clear', 'open-config'])
</script>

<template>
  <header class="chat-header">
    <!-- 主行：Agent 名称 + 关闭按钮 -->
    <div class="header-main">
      <div class="header-left">
        <span class="status-dot"></span>
        <span class="agent-name">MOII Agent</span>
        <span class="version-badge">v0.3</span>
        <span class="header-sep">·</span>
        <span class="agent-status">自主守护中</span>
      </div>
      <div class="header-actions">
        <button class="icon-btn" title="服务配置" @click="emit('open-config')">⚙</button>
        <button class="close-btn" @click="emit('clear')">×</button>
      </div>
    </div>

    <!-- 统计栏：token 数、延迟、查询次数、上下文长度 -->
    <div class="stats-bar">
      <span>tokens:{{ stats.tokens }}</span>
      <span>latency:{{ stats.latency }}ms</span>
      <span>queries:{{ stats.queries }}</span>
      <span>ctx:{{ stats.ctx }}</span>
    </div>
  </header>
</template>

<style scoped>
.chat-header {
  padding: 10px 14px 8px;
  border-bottom: 1px solid var(--moii-line);
  background: linear-gradient(180deg, var(--moii-bg1), var(--moii-bg0));
  flex-shrink: 0;
}

.header-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 6px;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--moii-accent);
  box-shadow: 0 0 6px var(--moii-accent);
  flex-shrink: 0;
}

.agent-name {
  font-family: var(--moii-font-mono);
  font-size: 12px;
  font-weight: 500;
  color: var(--moii-text0);
  letter-spacing: 0.16em;
}

.version-badge {
  font-family: var(--moii-font-mono);
  font-size: 9px;
  font-weight: 400;
  color: var(--moii-accent);
  background: color-mix(in oklch, var(--moii-accent) 10%, transparent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 25%, transparent);
  border-radius: 3px;
  padding: 2px 6px;
  letter-spacing: 0.08em;
}

.header-sep {
  color: var(--moii-text2);
  font-size: 13px;
}

.agent-status {
  font-family: var(--moii-font-mono);
  font-size: 9px;
  color: var(--moii-text2);
  letter-spacing: 0.1em;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.icon-btn {
  width: 26px;
  height: 26px;
  border: none;
  background: transparent;
  font-size: 14px;
  color: var(--moii-text1);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: background 0.15s, color 0.15s;
}
.icon-btn:hover {
  background: var(--moii-bg2);
  color: var(--moii-accent);
}

.close-btn {
  width: 26px;
  height: 26px;
  border: none;
  background: transparent;
  font-size: 16px;
  color: var(--moii-text1);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: background 0.15s;
}

.close-btn:hover {
  background: var(--moii-bg2);
  color: var(--moii-text0);
}

.stats-bar {
  display: flex;
  gap: 12px;
  font-family: var(--moii-font-mono);
  font-size: 9px;
  color: var(--moii-text2);
  letter-spacing: 0.06em;
}
</style>
