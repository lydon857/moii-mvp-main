import { test, expect } from '@playwright/test'
import { ChatPage, ALL_PHRASES } from './helpers/chatPage'

/**
 * 主体 E2E：Mock 模式跑全 23 条常用语
 *
 * 每条断言：
 * - 用户消息进入流
 * - 助手段落出现
 * - 工具调用小票（按 mock 契约的 tools 数量出现 ✓）
 * - Fast Path 印章（仅 fastPath:true 的 intent）
 * - Widget 渲染（按 widgetMarkers 至少能找到 1 个）
 * - intent 标签文本与契约匹配
 */

test.describe('Mock 模式 · 全量常用语', () => {
  test.beforeEach(async ({ page }) => {
    const chat = new ChatPage(page)
    await chat.resetStorage()
    await chat.goto()
    await chat.switchToMock()
  })

  for (const expected of ALL_PHRASES) {
    const title = `[${expected.group}] ${expected.phrase} → ${expected.intent}`
    test(title, async ({ page }) => {
      const chat = new ChatPage(page)

      // 1) 切到对应分组
      await chat.pickGroup(expected.group)

      // 2) 点击短语
      await chat.clickPhrase(expected.phrase)

      // 3) 用户消息出现（按段落里包含原句判定）
      await expect(
        page.locator('.stanza-in', { hasText: expected.phrase }).first(),
      ).toBeVisible()

      // 4) 等流式完成
      await chat.waitForLastAssistantDone()
      const last = chat.lastAssistantStanza()

      // 5) 工具调用小票：每个 tool 至少出现一次
      for (const tool of expected.tools) {
        await expect(
          last.locator('.mono', { hasText: tool }).first(),
        ).toBeVisible()
      }

      // 6) Fast Path 印章
      const stamp = last.locator('.fastpath-stamp')
      if (expected.fastPath) {
        await expect(stamp).toBeVisible()
      } else {
        await expect(stamp).toHaveCount(0)
      }

      // 7) Widget 标记（任意一个出现即可）
      let foundMarker = false
      for (const marker of expected.widgetMarkers) {
        const cnt = await last.locator('h3', { hasText: marker }).count()
        const inner = await last.getByText(marker).count()
        if (cnt > 0 || inner > 0) {
          foundMarker = true
          break
        }
      }
      expect(foundMarker, `预期 widget 含至少一个: ${expected.widgetMarkers.join(' | ')}`).toBe(true)

      // 8) Intent 标签文本（用 INTENT_LABEL 在 src/lib/intentMap.ts 里映射）
      const intentText: Record<string, string> = {
        shift_report: '当班汇总',
        revenue_query: '营收',
        member_query: '会员',
        order_query: '订单',
        inventory_query: '商品库存',
        insight_query: '经营洞察',
        knowledge: '知识库',
      }
      const expectedLabel = intentText[expected.intent]
      if (expectedLabel) {
        await expect(
          last.getByText(new RegExp(`^${expectedLabel}$`)).first(),
        ).toBeVisible()
      }
    })
  }
})
