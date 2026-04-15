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
        <!-- 服务配置入口 -->
        <button class="icon-btn" title="服务配置" @click="emit('open-config')">⚙</button>
        <!-- 点击触发 clear 事件，由父组件清空 messages -->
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
  padding: 12px 14px 8px;
  border-bottom: 1px solid #f0f0f0;
  background: #fff;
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

/* 在线状态绿点 */
.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #4caf50;
  box-shadow: 0 0 0 2px rgba(76, 175, 80, 0.25);
  flex-shrink: 0;
}

.agent-name {
  font-size: 15px;
  font-weight: 700;
  color: #1a1a1a;
  letter-spacing: -0.2px;
}

.version-badge {
  font-size: 11px;
  font-weight: 600;
  color: #666;
  background: #f0f0f0;
  border-radius: 6px;
  padding: 1px 6px;
}

.header-sep {
  color: #bbb;
  font-size: 13px;
}

.agent-status {
  font-size: 12px;
  color: #555;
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
  background: none;
  font-size: 15px;
  color: #bbb;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  transition: background 0.15s, color 0.15s;
}
.icon-btn:hover {
  background: #f5f5f5;
  color: #6c63ff;
}

.close-btn {
  width: 26px;
  height: 26px;
  border: none;
  background: none;
  font-size: 18px;
  color: #999;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  transition: background 0.15s;
}

.close-btn:hover {
  background: #f5f5f5;
  color: #555;
}

.stats-bar {
  display: flex;
  gap: 12px;
  font-size: 11px;
  color: #999;
}
</style>
