<script setup>
import { watch } from 'vue'
import { useQtBridge } from './composables/useQtBridge'

const { qtBridge, getComputerName } = useQtBridge()

// bridge ready 后立即获取电脑名称
watch(qtBridge, async (bridge) => {
  if (!bridge) return
  console.log('[App] bridge ready, calling getComputerName...')
  const name = await getComputerName()
  console.log('[App] computerName =', name)
  alert('电脑名称: ' + name)
}, { immediate: false })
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
