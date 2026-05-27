import { test, expect } from '@playwright/test'

const MOCK_ALERTS = {
  success: true,
  error: null,
  meta: { count: 2, limit: 50, truncated: false },
  data: [
    { alert_id: 'a1', store_id: 'S1', rule_type: 'device_offline', severity: 'warning',
      title: '17号机已离线', body: '超过120分钟无心跳', triggered_at: '2026-05-26T08:00:00+00:00',
      push_status: 'sent', deeplink: '/stores/S1/devices/PC17' },
    { alert_id: 'a2', store_id: 'S1', rule_type: 'revenue_drop', severity: 'critical',
      title: '营收异常下跌', body: '低于上周同时段', triggered_at: '2026-05-26T07:55:00+00:00',
      push_status: 'pending', deeplink: null },
  ],
}

test('@smoke 告警 feed 渲染轮询结果', async ({ page }) => {
  await page.route('**/api/alerts*', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_ALERTS) }),
  )
  await page.goto('/')
  const feed = page.getByTestId('alert-feed')
  await expect(feed).toBeVisible()
  await expect(page.getByTestId('alert-row')).toHaveCount(2)
  await expect(feed).toContainText('17号机已离线')
  await expect(feed).toContainText('通知中')
})

test('空告警显示占位', async ({ page }) => {
  await page.route('**/api/alerts*', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json',
      body: JSON.stringify({ success: true, data: [], error: null,
        meta: { count: 0, limit: 50, truncated: false } }) }),
  )
  await page.goto('/')
  await expect(page.getByTestId('alert-empty')).toBeVisible()
})

test('网络错误显示刷新失败', async ({ page }) => {
  await page.route('**/api/alerts*', (route) => route.fulfill({ status: 500 }))
  await page.goto('/')
  await expect(page.getByTestId('alert-feed')).toContainText('刷新失败')
})
