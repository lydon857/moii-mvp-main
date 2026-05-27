import { test, expect } from '@playwright/test'
import { ChatPage } from './helpers/chatPage'

/**
 * Live 模式 smoke：验证真链路（前端 → nginx → langgraph-bot8p → 上游 API）
 *
 * 选两条 fast_path 短语：
 * - "交班"：fast_path 直达，不经 LLM，最稳
 * - "今天营业额多少"：fast_path 命中 manager.revenue
 *
 * 跳过条件：环境没起 langgraph-bot8p 容器时跳过（避免在 CI 误报）
 */

test.describe('Live 模式 · fast_path smoke @smoke', () => {
  test.beforeEach(async ({ page }) => {
    const chat = new ChatPage(page)
    await chat.resetStorage()
    await chat.goto()
    await chat.switchToLive()
  })

  test('交班 fast_path → manager.shift', async ({ page }) => {
    const chat = new ChatPage(page)

    // 直接从输入框发送（避免依赖 quick phrase 在 live 模式下完全等同 mock）
    await page.locator('textarea').fill('交班')
    await page.keyboard.press('Enter')

    // 用户消息进入流
    await expect(
      page.locator('.stanza-in', { hasText: '交班' }).first(),
    ).toBeVisible()

    // 等 SSE 完成（live 模式可能慢一些，给到 30s）
    await chat.waitForLastAssistantDone()

    const last = chat.lastAssistantStanza()
    // fast_path 必须有印章
    await expect(last.locator('.fastpath-stamp')).toBeVisible()
    // 应该有 manager.shift 工具调用记录
    await expect(
      last.locator('.mono', { hasText: 'manager.shift' }).first(),
    ).toBeVisible()
    // 应该渲染了 ShiftWidget（"当班汇总"标题）
    await expect(
      last.locator('h3', { hasText: '当班汇总' }).first(),
    ).toBeVisible()
  })

  test('任意 fast_path 短语 → SSE 全链路打通', async ({ page }) => {
    const chat = new ChatPage(page)

    // 用一条更"营收向"的 query，但不强求后端命中具体 intent
    // （后端 fast_paths.json 与前端 mock 关键词不完全一致，
    //   smoke 的目的是证明"前端 → nginx → bot8p → 上游"贯通，
    //   不重复后端单测已覆盖的"哪条语句命中哪个 intent"）
    await page.locator('textarea').fill('本月收入')
    await page.keyboard.press('Enter')

    await chat.waitForLastAssistantDone()
    const last = chat.lastAssistantStanza()

    // 1) 至少有一次工具调用（任何 manager.* / order.* / goods.*）
    const toolCount = await last
      .locator('.mono')
      .filter({ hasText: /manager\.|order\.|goods\.|knowledge\./ })
      .count()
    expect(toolCount).toBeGreaterThan(0)

    // 2) 至少有一个数据 widget 被渲染（任何 Panel 标题）
    const widgetTitles = await last.locator('h3').count()
    expect(widgetTitles).toBeGreaterThan(0)

    // 3) Fast Path 短语必有印章（"本月收入"在 fast_paths.json 通常归 revenue 或 shift）
    await expect(last.locator('.fastpath-stamp')).toBeVisible()
  })
})
