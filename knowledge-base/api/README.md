# API 接口文档

> 本目录存放 8 圈技术团队提供的 API 接口文档。
> 每个接口一份文件，按 `API-编号_接口名.md` 命名。
> 技术对接人：**邓晖**

## 接口清单

### A. 用户画像类（AI 认识用户，实现个性化）

| 文件名 | 接口 | 优先级 | 状态 |
|--------|------|--------|------|
| `API-01_用户基本信息.md` | GET /api/user/profile | P0 | ⬜ 待提交 |
| `API-02_实时上机状态.md` | GET /api/user/session | P0 | ⬜ 待提交 |
| `API-03_余额信息.md` | GET /api/user/balance | P0 | ⬜ 待提交 |
| `API-04_来店历史.md` | GET /api/user/history | P1 | ⬜ 待提交 |
| `API-05_游戏偏好.md` | GET /api/user/game-preferences | P1 | ⬜ 待提交 |
| `API-06_消费记录.md` | GET /api/user/consumption | P2 | ⬜ 待提交 |

### B. 业务操作类（AI 帮用户做事，替代人工）

| 文件名 | 接口 | 优先级 | 状态 |
|--------|------|--------|------|
| `API-08_团购券验证.md` | POST /api/coupon/verify | P0 | ⬜ 待提交 |
| `API-09_团购券核销.md` | POST /api/coupon/redeem | P0 | ⬜ 待提交 |
| `API-12_充值下单.md` | POST /api/recharge/create | P1 | ⬜ 待提交 |
| `API-14_包时下单.md` | POST /api/package/create | P2 | ⬜ 待提交 |
| `API-15_留言提交.md` | POST /api/feedback/submit | P1 | ⬜ 待提交 |

### C. 信息查询类（AI 帮用户查东西）

| 文件名 | 接口 | 优先级 | 状态 |
|--------|------|--------|------|
| `API-07_门店活动.md` | GET /api/store/promotions | P2 | ⬜ 待提交 |
| `API-10_核销记录.md` | GET /api/coupon/history | P1 | ⬜ 待提交 |
| `API-11_充值套餐.md` | GET /api/recharge/packages | P1 | ⬜ 待提交 |
| `API-13_包时产品.md` | GET /api/package/list | P1 | ⬜ 待提交 |
| `API-16_订单查询.md` | GET /api/orders | P1 | ⬜ 待提交 |

## 提交要求

1. 每个接口按 `_template.md` 模板填写
2. 必须包含：请求方式、URL、参数、响应示例、错误码
3. 提供测试环境地址和认证方式
4. 状态更新：提交后把上表对应的 ⬜ 改为 ✅

## 通用要求

| 要求 | 标准 |
|------|------|
| 协议 | HTTP REST API，JSON 格式 |
| 鉴权 | API Key 或 Token |
| 响应时间 | < 500ms |
| 错误格式 | `{"error": "错误码", "message": "错误描述"}` |
