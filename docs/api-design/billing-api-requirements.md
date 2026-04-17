# 8圈计费系统 API 对接需求文档

> **版本:** v1.0 | **日期:** 2026-03-27 | **负责人:** 邓晖
>
> 本文档描述 MOII AI 助手对接 8 圈计费系统所需的 API 接口，
> 供 8 圈技术团队评估和对接。

---

## 一、背景

MOII 是部署在电竞馆的 AI 助手，通过对话方式帮助顾客查询余额、消费记录、
套餐价格等计费信息。系统当前使用 Mock API 开发验证，**需要对接 8 圈真实 API
替换 Mock 数据**。

### 1.1 调用方式

```
顾客对话 → AI 助手(Dify) → 8圈 Adapter(本地HTTP) → 8圈计费系统
```

- 调用发起方：电竞馆本地服务器（内网直连）
- 协议：HTTP REST（优先）或其他 8 圈支持的协议
- 频率：预计单店 QPS < 5（非高并发场景）

### 1.2 当前 Mock API 状态

| 接口 | Mock 端点 | 测试状态 |
|------|----------|---------|
| 余额查询 | `GET /api/balance/{card_id}` | ✅ 通过 |
| 消费记录 | `GET /api/consume/{card_id}` | ✅ 通过 |
| 套餐查询 | `GET /api/package/{card_id}` | ✅ 通过 |
| 上机用户查询 | `GET /api/session/{machine_id}` | ✅ 通过 |

---

## 二、需要的 API 接口（共 4 个）

### 2.1 余额查询 ⭐ P0

**用途：** 顾客问"我还剩多少钱"、"查一下余额"时调用

**请求：**
```
GET /api/balance/{card_id}

参数：
  card_id (string, 必填) - 会员卡号，如 "CARD001" 或其他 8 圈卡号格式
```

**期望响应：**
```json
{
  "balance": 50.5,         // (number, 必须) 当前可用余额，单位：元
  "username": "张三",       // (string, 必须) 会员姓名/昵称
  "card_id": "CARD001",    // (string, 必须) 会员卡号（回显）
  "card_type": "金卡",      // (string, 可选) 会员卡类型
  "status": "normal"       // (string, 可选) 卡状态：normal/frozen/expired
}
```

**异常场景：**
| 场景 | 期望响应 |
|------|---------|
| 卡号不存在 | HTTP 404，`{"error": "card_not_found", "message": "会员卡不存在"}` |
| 卡已冻结 | HTTP 200，`balance` 正常返回，`status: "frozen"` |
| 系统异常 | HTTP 500，`{"error": "internal_error", "message": "..."}` |

---

### 2.2 消费记录查询 ⭐ P0

**用途：** 顾客问"今天花了多少钱"、"查消费记录"时调用

**请求：**
```
GET /api/consume/{card_id}?days=7&limit=20

参数：
  card_id (string, 必填) - 会员卡号
  days    (int, 可选, 默认7) - 查询最近 N 天的记录
  limit   (int, 可选, 默认20) - 最多返回条数
```

**期望响应：**
```json
{
  "records": [
    {
      "time": "2026-03-27 14:30:00",  // (string, 必须) 消费时间，ISO格式或 yyyy-MM-dd HH:mm:ss
      "item": "上机-电竞区",            // (string, 必须) 消费项目
      "amount": 8.0,                   // (number, 必须) 消费金额，单位：元
      "category": "上网"               // (string, 可选) 消费分类：上网/餐饮/商品/其他
    },
    {
      "time": "2026-03-27 15:00:00",
      "item": "可乐",
      "amount": 6.0,
      "category": "餐饮"
    }
  ],
  "total_amount": 14.0,   // (number, 可选) 合计消费金额
  "total_count": 2         // (int, 可选) 记录总条数
}
```

---

### 2.3 套餐/收费标准查询 ⭐ P1

**用途：** 顾客问"上网多少钱"、"有什么套餐"时调用

**请求：**
```
GET /api/packages?store_id={store_id}

参数：
  store_id (string, 可选) - 门店ID（多店场景），单店可省略
```

> **说明：** 套餐与具体会员卡无关，按门店返回即可。如果 8 圈按卡号返回差异化套餐（如 VIP 专属价），
> 也可改为 `GET /api/packages/{card_id}`。

**期望响应：**
```json
{
  "packages": [
    {
      "name": "普通区-小时卡",         // (string, 必须) 套餐名称
      "price": 5.0,                   // (number, 必须) 价格，单位：元
      "unit": "小时",                  // (string, 必须) 计费单位
      "zone": "普通区",                // (string, 可选) 适用区域
      "description": "按小时计费"       // (string, 可选) 套餐说明
    },
    {
      "name": "电竞区-小时卡",
      "price": 8.0,
      "unit": "小时",
      "zone": "电竞区"
    },
    {
      "name": "通宵场",
      "price": 30.0,
      "unit": "晚",
      "zone": "普通区",
      "description": "22:00-08:00"
    }
  ]
}
```

---

### 2.4 当前上机用户查询 ⭐ P1

**用途：** AI 助手根据机器号自动识别当前顾客，免去手动输入卡号

**请求：**
```
GET /api/session/{machine_id}

参数：
  machine_id (string, 必填) - 机器编号，如 "PC003"、"VIP01"
```

**期望响应：**
```json
{
  "machine_id": "PC003",              // (string, 必须) 机器号（回显）
  "card_id": "CARD001",               // (string, 必须) 当前上机用户的卡号
  "username": "张三",                  // (string, 必须) 用户名
  "login_time": "2026-03-27 14:00",   // (string, 必须) 上机时间
  "zone": "电竞区",                    // (string, 可选) 所在区域
  "status": "online",                 // (string, 必须) 状态：online/offline
  "duration_minutes": 90              // (int, 可选) 已上机时长（分钟）
}
```

**异常场景：**
| 场景 | 期望响应 |
|------|---------|
| 机器当前无人使用 | HTTP 200，`status: "offline"`, `card_id: null` |
| 机器号不存在 | HTTP 404，`{"error": "machine_not_found"}` |

---

## 三、通用技术要求

### 3.1 鉴权方式

我方需要了解 8 圈 API 的鉴权机制，以下任一方式均可适配：

| 方式 | 说明 |
|------|------|
| API Key | 请求头带 `Authorization: Bearer <key>` 或 `X-API-Key: <key>` |
| IP 白名单 | 内网 IP 直连免鉴权 |
| Token 签名 | 请求参数 + 密钥生成签名 |
| OAuth2 | 标准 OAuth2 Client Credentials |

### 3.2 数据格式

- **请求/响应格式：** JSON（`Content-Type: application/json`）
- **字符编码：** UTF-8
- **时间格式：** `yyyy-MM-dd HH:mm:ss` 或 ISO 8601
- **金额：** 浮点数，单位：元（精确到分，即小数点后两位）

### 3.3 错误响应规范

期望统一错误格式：
```json
{
  "error": "error_code",      // 错误码
  "message": "人类可读的错误描述"  // 错误消息
}
```

常见 HTTP 状态码：
| 状态码 | 含义 |
|--------|------|
| 200 | 成功 |
| 400 | 请求参数错误 |
| 401 | 鉴权失败 |
| 404 | 资源不存在（卡号/机器号不存在） |
| 429 | 请求频率超限 |
| 500 | 服务端内部错误 |

### 3.4 网络与部署

- **调用方式：** 内网 HTTP 直连（电竞馆服务器 → 8 圈服务）
- **预计 QPS：** 单店 < 5，峰值 < 10
- **超时设置：** 我方默认 10 秒超时
- **重试策略：** 失败后重试 1 次，间隔 2 秒

---

## 四、需要 8 圈方确认的问题

### 4.1 必须确认 (P0)

| # | 问题 | 备注 |
|---|------|------|
| 1 | 上述 4 个接口 8 圈是否已有？如无，开发排期？ | 影响对接时间 |
| 2 | API 鉴权方式是什么？ | 我方需据此开发 Adapter |
| 3 | 会员卡号格式是什么？ | Mock 用 `CARD001`，实际可能不同 |
| 4 | API 基础地址（Base URL）是什么？ | 内网地址 |
| 5 | 是否提供沙箱/测试环境？ | 开发联调用 |
| 6 | 技术对接人联系方式 | 日常联调沟通 |

### 4.2 建议确认 (P1)

| # | 问题 | 备注 |
|---|------|------|
| 7 | 消费记录是否支持按时间范围筛选？ | 目前设计为 `days` 参数 |
| 8 | 套餐是否按门店区分？ | 多店部署场景 |
| 9 | 响应字段名是否与本文档一致？ | 不一致需要做字段映射 |
| 10 | 是否有 API 变更通知机制？ | 字段变更可能影响我方 |
| 11 | 是否有 API 文档（Swagger/OpenAPI）？ | 有的话可直接导入 |
| 12 | 是否支持批量查询（如一次查多张卡）？ | 未来扩展用 |

### 4.3 可选确认 (P2)

| # | 问题 | 备注 |
|---|------|------|
| 13 | 是否支持充值接口（在线充值）？ | 未来功能 |
| 14 | 是否支持 WebSocket 推送（余额变动通知）？ | 未来功能 |
| 15 | 是否有会员信息查询（注册日期、积分等）？ | 丰富用户画像 |

---

## 五、对接计划

```
阶段1 (本周): 获取 API 文档 + 测试环境账号
阶段2 (W1):   开发 Adapter，字段映射 + 鉴权对接
阶段3 (W1):   联调测试，验证真实数据
阶段4 (W2):   上线切换，Mock → 真实 API
```

### 5.1 Adapter 架构

```
┌──────────────┐     ┌──────────────────┐     ┌──────────────┐
│ Dify Agent   │────▸│ 8圈 Adapter      │────▸│ 8圈计费系统  │
│ (AI 助手)    │ HTTP│ (本地 FastAPI)    │ HTTP│ (内网)       │
│              │◂────│                  │◂────│              │
│ 统一格式     │     │ 字段映射 + 鉴权   │     │ 原始格式     │
└──────────────┘     └──────────────────┘     └──────────────┘
```

Adapter 职责：
- 统一对外接口格式（保持与 Mock API 一致，Dify 侧零改动）
- 处理 8 圈 API 鉴权（Token/签名等）
- 字段映射（8 圈字段名 → 我方字段名）
- 错误处理和重试
- 日志记录（脱敏）

---

## 六、附录

### 6.1 Mock API 源码

**文件：** `api-server/apps/billing/main.py`
**OpenAPI：** `api-server/apps/billing/openapi.json`
**服务地址：** `http://api-server-billing:8001`（Docker 内网）

### 6.2 相关文档

| 文档 | 路径 |
|------|------|
| 外部需求清单 | `docs/external-requirements.md` |
| 架构路线图 | `docs/architecture-roadmap.md` |
| Adapter 开发指南 | `docs/adapter-development-guide.md` |
| 最新 Chatflow DSL | `chatflow-dsl/MOII-v6-enhanced.yml` |
