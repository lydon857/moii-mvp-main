import { test, expect, Page } from '@playwright/test'
import { ChatPage, ALL_PHRASES } from './helpers/chatPage'
import * as fs from 'node:fs'
import * as path from 'node:path'

/**
 * Live 模式 · 全 22 条常用语真实端到端
 *
 * 目的：
 * 1. 把每条 quick phrase 丢给真实后端，记录实际命中（intent / fast_path / tools / latency）
 * 2. 宽松断言：只要 SSE 完成、有任何工具调用、任何 widget 渲染即算"链路通"
 * 3. 把每条结果写入 artifacts/live-baseline.json，供"修后端 → 重跑"对比
 *
 * 不强制 intent 必须等于前端 mock 期望（后端 fast_paths.json 与前端不一致是已知问题，
 * 这套测试就是用来度量这个差异的，不是用来掩盖）
 */

interface PhraseResult {
  group: string
  phrase: string
  expectedIntent: string
  expectedFastPath: boolean
  actualLatencyMs: number
  hadFastPathStamp: boolean
  toolCalls: string[]
  widgetTitles: string[]
  hasReply: boolean
  status: 'pass' | 'fail-no-tools' | 'fail-no-reply' | 'fail-error' | 'fail-timeout'
  errorText?: string
}

const BASELINE_FILE = path.resolve(process.cwd(), 'test-results/live-baseline.jsonl')

function appendBaseline(record: PhraseResult): void {
  fs.mkdirSync(path.dirname(BASELINE_FILE), { recursive: true })
  fs.appendFileSync(BASELINE_FILE, JSON.stringify(record) + '\n', 'utf-8')
}

async function safe<T>(fn: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await fn()
  } catch {
    return fallback
  }
}

async function captureResponse(
  page: Page,
  expected: typeof ALL_PHRASES[number],
): Promise<PhraseResult> {
  const chat = new ChatPage(page)
  const startedAt = Date.now()

  // 任何一步抛错都标记 timeout 兜底，确保函数永远返回结构化结果
  await safe(() => chat.pickGroup(expected.group), undefined as void)
  await safe(() => chat.clickPhrase(expected.phrase), undefined as void)

  // 等待 SSE 完成（最多 45s）
  let timedOut = false
  try {
    await chat.waitForLastAssistantDone()
  } catch {
    timedOut = true
  }

  const latency = Date.now() - startedAt
  const last = chat.lastAssistantStanza()

  const hadStamp = await safe(() => last.locator('.fastpath-stamp').count(), 0) > 0

  const tools: string[] = []
  const monoBlocks = await safe(
    () => last
      .locator('.mono')
      .filter({ hasText: /^(manager|order|goods|knowledge)\.[a-z_]+$/ })
      .all(),
    [],
  )
  for (const m of monoBlocks) {
    const t = await safe(() => m.textContent(), '')
    if (t && !tools.includes(t)) tools.push(t)
  }

  const widgetTitles = await safe(() => last.locator('h3').allTextContents(), [])

  // 取段落整体可见文本，过滤掉工具小票（含 → 或 manager. 等）
  const fullText = await safe(() => last.innerText(), '')
  // 简单去掉 tool 行：按 \n 切分，丢弃含 → 或工具名前缀的行
  const replyLines = fullText
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l && !/^→|manager\.|order\.|goods\.|knowledge\./.test(l))
  const replyText = replyLines.join('\n')
  const hasReply = replyText.length > 5

  let status: PhraseResult['status'] = 'pass'
  let errorText: string | undefined
  if (timedOut) {
    status = 'fail-timeout'
    errorText = `SSE 未在 45s 内完成`
  } else if (tools.length === 0) {
    status = 'fail-no-tools'
  } else if (!hasReply) {
    status = 'fail-no-reply'
  }

  const errorBlocks = await safe(() => last.locator('[style*="crimson"]').count(), 0)
  if (errorBlocks > 0) {
    status = 'fail-error'
    errorText = await safe(
      async () => (await last.locator('[style*="crimson"]').first().textContent()) ?? '',
      '',
    )
  }

  return {
    group: expected.group,
    phrase: expected.phrase,
    expectedIntent: expected.intent,
    expectedFastPath: expected.fastPath,
    actualLatencyMs: latency,
    hadFastPathStamp: hadStamp,
    toolCalls: tools,
    widgetTitles: widgetTitles.filter((s) => s.trim()),
    hasReply,
    status,
    errorText,
  }
}

test.describe('Live · 全量 22 条真实端到端 @live-full', () => {
  // 不在 spec 内删除 baseline —— Playwright fail 时会重启 worker 反复跑 beforeAll，
  // 导致已记录的结果被反复清空。运行前请外部手动 rm test-results/live-baseline.jsonl

  test.beforeEach(async ({ page }) => {
    const chat = new ChatPage(page)
    await chat.resetStorage()
    await chat.goto()
    await chat.switchToLive()
  })

  for (const expected of ALL_PHRASES) {
    test(`[${expected.group}] ${expected.phrase}`, async ({ page }) => {
      const result = await captureResponse(page, expected)
      appendBaseline(result)

      // 宽松断言：只要不超时不报 error 就算 pass
      expect(
        result.status,
        `status=${result.status} | tools=${result.toolCalls.join(',')} | widgets=${result.widgetTitles.join(',')} | err=${result.errorText ?? ''}`,
      ).toBe('pass')
    })
  }
})
