import { Page, Locator, expect } from '@playwright/test'

/**
 * Chat 页面对象
 *
 * 选择器策略：尽量用稳定文本/语义元素，不依赖样式类名（design 还会迭代）
 */
export class ChatPage {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  // ── 入口 ────────────────────────────────────────────

  async goto(): Promise<void> {
    await this.page.goto('/')
    // 等欢迎语出现确认 React 已渲染
    await expect(
      this.page.getByText(/早上好.*店长.*我是八哥/),
    ).toBeVisible()
  }

  /** 打开页面前清空 localStorage，确保每次测试 store 干净 */
  async resetStorage(): Promise<void> {
    await this.page.addInitScript(() => {
      localStorage.removeItem('bot8p:config')
    })
  }

  // ── 模式切换 ────────────────────────────────────────

  /** Header 右上角的 LIVE / MOCK 切换按钮 */
  modeToggle(): Locator {
    return this.page.getByTitle('切换 Mock / 真实后端')
  }

  async switchToMock(): Promise<void> {
    const btn = this.modeToggle()
    if ((await btn.textContent())?.includes('live')) {
      await btn.click()
    }
    await expect(btn).toContainText('mock')
  }

  async switchToLive(): Promise<void> {
    const btn = this.modeToggle()
    if ((await btn.textContent())?.includes('mock')) {
      await btn.click()
    }
    await expect(btn).toContainText('live')
  }

  // ── 常用语 ──────────────────────────────────────────

  /** 切到指定分组（标签：当班/营收/会员/订单/商品库存/经营洞察/知识库） */
  async pickGroup(label: string): Promise<void> {
    const tab = this.page
      .locator('button')
      .filter({ hasText: new RegExp(`^${label}$`) })
      .first()
    await tab.click()
  }

  /** 点击当前可见的常用语短语 */
  async clickPhrase(text: string): Promise<void> {
    await this.page
      .locator('button')
      .filter({ hasText: new RegExp(`^${text}$`) })
      .first()
      .click()
  }

  // ── 断言辅助 ────────────────────────────────────────

  /** 等待最新一条 assistant 消息流式完成（通过 latency 标签出现判定 done） */
  async waitForLastAssistantDone(): Promise<Locator> {
    // 最后一段 article-like 块（用 stanza-in class 作锚点）
    const stanzas = this.page.locator('.stanza-in')
    // 等待至少一条新的 stanza 出现（注：欢迎语本身也是 stanza-in）
    // 取最后一条
    const last = stanzas.last()
    await expect(last).toBeVisible()
    // 等 latency 出现（done 后才会渲染 latencyMs）
    await expect(last.locator('time + *, time ~ span').last()).toBeVisible({ timeout: 30_000 })
    // 等流式光标消失
    await expect(last.locator('.caret')).toHaveCount(0, { timeout: 30_000 })
    return last
  }

  /** 取最后一条 assistant 段落 */
  lastAssistantStanza(): Locator {
    // 含 "八哥" 标签的段落
    return this.page.locator('.stanza-in', { hasText: '八哥' }).last()
  }

  /** 取最后一条 user 段落 */
  lastUserStanza(): Locator {
    return this.page.locator('.stanza-in', { hasText: /^店长/ }).last()
  }
}

/**
 * 23 条常用语 → 期望 SSE 数据契约
 * 与 src/lib/mockStream.ts pickMock 严格对齐
 */
export interface PhraseExpect {
  group: string
  phrase: string
  intent: string
  fastPath: boolean
  tools: string[]
  /** 至少应该出现的 widget 标识文本（Panel 标题或里面的关键字） */
  widgetMarkers: string[]
}

export const ALL_PHRASES: PhraseExpect[] = [
  // ── 当班 ────────────────────────────────────────────
  { group: '当班', phrase: '当班汇总', intent: 'shift_report', fastPath: true,
    tools: ['manager.shift'], widgetMarkers: ['当班汇总', '收入构成', '支付渠道'] },
  { group: '当班', phrase: '这班营业怎么样', intent: 'shift_report', fastPath: true,
    tools: ['manager.shift'], widgetMarkers: ['当班汇总', '本班收入'] },
  { group: '当班', phrase: '本班次新增会员', intent: 'shift_report', fastPath: true,
    tools: ['manager.shift'], widgetMarkers: ['当班汇总'] },

  // ── 营收 ────────────────────────────────────────────
  { group: '营收', phrase: '今天营业额多少', intent: 'revenue_query', fastPath: true,
    tools: ['manager.revenue'], widgetMarkers: ['今日营收', '按业务类型'] },
  { group: '营收', phrase: '本周营收对比', intent: 'revenue_query', fastPath: true,
    tools: ['manager.revenue'], widgetMarkers: ['今日营收', '收入总额'] },
  { group: '营收', phrase: '本月收入', intent: 'revenue_query', fastPath: true,
    tools: ['manager.revenue'], widgetMarkers: ['今日营收', '收入总额'] },
  { group: '营收', phrase: '实时概况', intent: 'insight_query', fastPath: true,
    tools: ['manager.overview'], widgetMarkers: ['实时门店概览', '上座率', '区域分布'] },

  // ── 会员 ────────────────────────────────────────────
  { group: '会员', phrase: '有多少会员', intent: 'member_query', fastPath: true,
    tools: ['manager.member_levels'], widgetMarkers: ['会员等级分布', '会员总数'] },
  { group: '会员', phrase: '充值排名', intent: 'member_query', fastPath: true,
    tools: ['manager.recharge_rank'], widgetMarkers: ['充值排行', '榜单'] },
  { group: '会员', phrase: '会员等级分布', intent: 'member_query', fastPath: true,
    tools: ['manager.member_levels'], widgetMarkers: ['会员等级分布'] },

  // ── 订单 ────────────────────────────────────────────
  { group: '订单', phrase: '最近订单', intent: 'order_query', fastPath: true,
    tools: ['order.list'], widgetMarkers: ['最近订单', '客单价'] },
  { group: '订单', phrase: '未付款订单', intent: 'order_query', fastPath: true,
    tools: ['order.list'], widgetMarkers: ['最近订单'] },
  { group: '订单', phrase: '今日订单概况', intent: 'order_query', fastPath: true,
    tools: ['order.list'], widgetMarkers: ['最近订单'] },

  // ── 商品库存 ────────────────────────────────────────
  { group: '商品库存', phrase: '商品分类有哪些', intent: 'inventory_query', fastPath: false,
    tools: ['goods.categories', 'goods.list'], widgetMarkers: ['商品分类', '商品列表'] },
  { group: '商品库存', phrase: '可乐还有多少库存', intent: 'inventory_query', fastPath: false,
    tools: ['goods.stock'], widgetMarkers: ['库存', '仓库分布'] },
  { group: '商品库存', phrase: '热销商品列表', intent: 'inventory_query', fastPath: false,
    tools: ['goods.categories', 'goods.list'], widgetMarkers: ['商品分类', '商品列表'] },

  // ── 经营洞察 ────────────────────────────────────────
  { group: '经营洞察', phrase: '本周经营亮点', intent: 'insight_query', fastPath: true,
    tools: ['manager.overview'], widgetMarkers: ['实时门店概览', '上座率'] },
  { group: '经营洞察', phrase: '哪个时段营收最高', intent: 'insight_query', fastPath: true,
    tools: ['manager.overview'], widgetMarkers: ['实时门店概览'] },
  { group: '经营洞察', phrase: '环比上周表现', intent: 'insight_query', fastPath: true,
    tools: ['manager.overview'], widgetMarkers: ['实时门店概览'] },

  // ── 知识库 ──────────────────────────────────────────
  { group: '知识库', phrase: '会员怎么续费', intent: 'knowledge', fastPath: false,
    tools: ['knowledge.retrieve'], widgetMarkers: ['知识引用'] },
  { group: '知识库', phrase: '退款政策是什么', intent: 'knowledge', fastPath: false,
    tools: ['knowledge.retrieve'], widgetMarkers: ['知识引用'] },
  { group: '知识库', phrase: '夜场怎么计价', intent: 'knowledge', fastPath: false,
    tools: ['knowledge.retrieve'], widgetMarkers: ['知识引用'] },
]
