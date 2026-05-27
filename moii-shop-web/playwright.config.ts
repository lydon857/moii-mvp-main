import { defineConfig, devices } from '@playwright/test'

/**
 * Playwright 配置
 *
 * - baseURL 指向 docker compose 暴露的 5180
 * - 不自启 dev server（容器已经跑着 nginx 静态镜像，更接近生产）
 * - 仅 chromium，先把链路打通再说
 */
export default defineConfig({
  testDir: './tests/e2e',
  timeout: 60_000,           // 单测试默认 60s（mock 流最长 ~3s + 缓冲）
  expect: { timeout: 10_000 }, // 单 expect 等待 10s
  fullyParallel: false,       // SSE 流测试串行更稳，避免相互抢容器
  retries: process.env.CI ? 1 : 0,
  workers: 1,                 // 单 worker，避免 mock 时间冲突
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://localhost:5180',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    locale: 'zh-CN',
    viewport: { width: 1440, height: 900 },
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
})
