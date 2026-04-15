import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    vue(),
    vueDevTools(),
  ],
  server: {
    // port: 3022,
    proxy: {
      '/v1':    { target: 'http://192.168.3.119:8100', changeOrigin: true },
      '/admin': { target: 'http://192.168.3.119:8100', changeOrigin: true },
      '/mcp':   { target: 'http://192.168.3.119:8100', changeOrigin: true },
      '/sse':   { target: 'http://192.168.3.119:8100', changeOrigin: true },
    },
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    },
  },
})
