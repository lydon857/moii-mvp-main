<script setup>
import { useQtBridge } from './composables/useQtBridge'

// 触发 bridge 单例初始化（顺带自动获取 computerName）
useQtBridge()
</script>

<template>
  <RouterView />
</template>

<style>
:root {
  /* MOII Design Tokens */
  --moii-bg0: #05070B;
  --moii-bg1: #0C1017;
  --moii-bg2: #141A24;
  --moii-bg3: #1C2432;
  --moii-line: rgba(255,255,255,0.07);
  --moii-line-strong: rgba(255,255,255,0.14);
  --moii-text0: #E6ECF3;
  --moii-text1: #8892A6;
  --moii-text2: #4A5468;
  --moii-text3: #2A3240;
  --moii-accent: oklch(82% 0.16 195);
  --moii-accent-magenta: oklch(72% 0.24 340);
  --moii-danger: oklch(68% 0.22 25);
  --moii-success: oklch(78% 0.17 150);
  --moii-font-ui: "Noto Sans SC", "PingFang SC", "Microsoft YaHei", "Source Han Sans SC", system-ui, -apple-system, sans-serif;
  --moii-font-mono: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
}

* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
  -webkit-tap-highlight-color: transparent;
}

html, body {
  height: 100%;
  font-family: var(--moii-font-ui);
  background: var(--moii-bg0);
  color: var(--moii-text0);
  overflow: hidden;
  -webkit-font-smoothing: antialiased;
}

#app {
  height: 100%;
}

/* Global scrollbar */
::-webkit-scrollbar { width: 5px; height: 5px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.08); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: rgba(255,255,255,0.15); }

button, input { font-family: inherit; }

@keyframes moii-pulse {
  0%, 100% { box-shadow: 0 0 24px color-mix(in oklch, var(--moii-accent) 50%, transparent); }
  50% { box-shadow: 0 0 40px color-mix(in oklch, var(--moii-accent) 75%, transparent); }
}

@keyframes moii-blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}
</style>
