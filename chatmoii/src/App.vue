<script setup>
import { useQtBridge } from './composables/useQtBridge'

// 触发 bridge 单例初始化（顺带自动获取 computerName）
useQtBridge()
</script>

<template>
  <RouterView />
</template>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
  -webkit-tap-highlight-color: transparent;
}

html, body {
  height: 100%;
  font-family: 'PingFang SC', 'Microsoft YaHei', system-ui, -apple-system, sans-serif;
  background: transparent;
  overflow: hidden;
}

#app {
  height: 100%;
}
</style>
