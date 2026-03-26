# 8PClaw — Mock → Adapter 对接指南

> 当真实 API 文档到手后，按本指南将 Mock API 替换为真实 API Adapter。
>
> **核心原则：OpenAPI Schema 不变，Dify 配置不变，只改 main.py 内部实现。**

---

## 一、架构回顾

```
Dify Agent → OpenAPI Schema → Mock API (当前)
Dify Agent → OpenAPI Schema → Adapter API (目标)
                                 └── 字段映射 → 真实 API
```

Adapter 对外接口和 Mock 完全一致，Dify 无感知切换。

---

## 二、对接步骤（以计费系统为例）

### Step 1: 拿到真实 API 文档

需要从陈洪印处获取：
- API 地址（如 `https://api.8quan.com/v1`）
- 鉴权方式（Token / API Key / Session）
- 接口列表 + 字段说明
- 错误码说明

### Step 2: 填写字段映射表

| 我方字段（Mock） | 真实 API 字段 | 说明 |
|-----------------|-------------|------|
| `card_id` | `memberCardNo` | 卡号 |
| `balance` | `accountBalance` | 余额 |
| `username` | `memberName` | 用户名 |

### Step 3: 修改 main.py

以 `mock-api-billing/main.py` 为例：

```python
# ====== 修改前（Mock 模式） ======
@app.get("/api/balance/{card_id}")
def get_balance(card_id: str):
    return {
        "summary": f"会员卡{card_id}的余额为50.5元，用户名：测试用户",
        "balance": 50.5,
        "username": "测试用户",
        "card_id": card_id,
    }


# ====== 修改后（Adapter 模式） ======
import os
import httpx

REAL_API_BASE = os.getenv("BILLING_REAL_API", "https://api.8quan.com/v1")
REAL_API_TOKEN = os.getenv("BILLING_API_TOKEN", "")

@app.get("/api/balance/{card_id}")
async def get_balance(card_id: str):
    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            # 1. 调用真实 API
            resp = await client.get(
                f"{REAL_API_BASE}/member/balance",
                params={"memberCardNo": card_id},
                headers={"Authorization": f"Bearer {REAL_API_TOKEN}"},
            )
            resp.raise_for_status()
            data = resp.json()

            # 2. 字段映射
            balance = data.get("accountBalance", 0)
            username = data.get("memberName", "未知")

            # 3. 返回标准格式（含 summary）
            return {
                "summary": f"会员卡{card_id}的余额为{balance}元，用户名：{username}",
                "balance": balance,
                "username": username,
                "card_id": card_id,
            }
        except httpx.HTTPStatusError as e:
            return {
                "summary": f"查询失败：{e.response.status_code}",
                "error": str(e),
            }
        except Exception as e:
            return {
                "summary": "系统暂时繁忙，请稍后再试",
                "error": str(e),
            }
```

### Step 4: 配置环境变量

在 `docker-compose.yaml` 中添加：

```yaml
mock-api-billing:
  environment:
    - BILLING_REAL_API=https://api.8quan.com/v1
    - BILLING_API_TOKEN=your_token_here
```

### Step 5: 重建并测试

```bash
docker compose build mock-api-billing
docker compose up -d mock-api-billing

# 验证
curl http://localhost:8001/api/balance/CARD001
```

### Step 6: 验证 Dify 端

在 Dify 控制台测试"卡号 CARD001 查余额"，确认返回真实数据。

---

## 三、三个系统的对接模板

### 3.1 计费系统（mock-api-billing）

| 我方接口 | 真实 API（待填） | 字段映射（待填） |
|---------|----------------|----------------|
| `GET /api/balance/{card_id}` | `GET /member/balance?memberCardNo=` | balance → accountBalance |
| `GET /api/consume/{card_id}` | `GET /member/records?memberCardNo=` | records → transactionList |
| `GET /api/package/{card_id}` | `GET /pricing/packages` | packages → priceList |
| `GET /api/session/{machine_id}` | `GET /machine/session?machineId=` | card_id → memberCardNo |

**鉴权方式（待填）：**
- [ ] Bearer Token
- [ ] API Key (Header)
- [ ] Session Cookie
- [ ] 其他

### 3.2 无盘系统（mock-api-maintenance）

| 我方接口 | 真实 API（待填） | 字段映射（待填） |
|---------|----------------|----------------|
| `GET /api/machine/{machine_id}` | | |
| `POST /api/machine/{machine_id}/report` | | |
| `POST /api/machine/{machine_id}/restart` | | |

**鉴权方式（待填）：**
- [ ] 待确认

### 3.3 菜单/收银系统（mock-api-menu）

| 我方接口 | 真实 API（待填） | 字段映射（待填） |
|---------|----------------|----------------|
| `GET /api/menu/list/{category}` | | |
| `GET /api/menu/hot/{category}` | | |
| `POST /api/orders` | | |

**鉴权方式（待填）：**
- [ ] 待确认

---

## 四、关键注意事项

### 4.1 summary 字段必须保留

无论真实 API 返回什么格式，Adapter 的返回值必须包含 `summary` 字段。这是防止 LLM 幻觉的关键设计。

```python
# 正确 ✅
return {
    "summary": f"余额为{balance}元",  # 给 LLM 看
    "balance": balance,                # 给前端/日志用
}

# 错误 ❌ — 没有 summary，LLM 可能编造数据
return {"balance": balance}
```

### 4.2 错误处理统一格式

所有 Adapter 的错误返回格式一致，让 Agent 能正确触发兜底回复：

```python
# 真实 API 返回错误时
return {
    "summary": "系统暂时繁忙，请稍后再试或联系前台",
    "error": "具体错误信息（不展示给用户）",
}
```

### 4.3 Mock 模式可切换

建议保留 Mock 模式作为 Fallback，通过环境变量切换：

```python
MOCK_MODE = os.getenv("MOCK_MODE", "false").lower() == "true"

@app.get("/api/balance/{card_id}")
async def get_balance(card_id: str):
    if MOCK_MODE:
        return {"summary": "余额50.5元", "balance": 50.5, ...}
    else:
        return await real_api_call(card_id)
```

### 4.4 对接进度追踪

| 系统 | API 文档 | Adapter 开发 | 联调 | 验收 |
|------|---------|------------|------|------|
| 8 圈计费 | ⬜ 未到 | ⬜ | ⬜ | ⬜ |
| 无盘系统 | ⬜ 未到 | ⬜ | ⬜ | ⬜ |
| 收银/菜单 | ⬜ 未到 | ⬜ | ⬜ | ⬜ |

---

## 五、开发 Checklist

每个 Adapter 对接完成后，需检查：

- [ ] 真实 API 鉴权配置正确
- [ ] 字段映射完整（包括错误码映射）
- [ ] summary 字段包含可读的自然语言
- [ ] 错误处理有兜底（网络超时、API 500、字段缺失）
- [ ] 环境变量配置到 docker-compose.yaml
- [ ] Mock 模式可通过环境变量切换
- [ ] Docker 重建并验证接口
- [ ] Dify 端测试通过
- [ ] 自动化测试脚本更新
