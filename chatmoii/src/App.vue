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
  font-family: 'PingFang SC', 'Microsoft YaHei', system-ui, -apple-system, sans-serif;
  background: #0F0E14;
  overflow: hidden;
}

#app {
  /* 高度随路由页面内容决定，不强制撑满 */
}
</style>
