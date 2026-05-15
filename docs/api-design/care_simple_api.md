# care 极简版 API 契约 — 桌宠端集成手册

> **版本**：v0.4.1 patch（极简版）
> **服务端**：langgraph-moii
> **客户端**：desktop-pet（Qt + Electron 嵌入 Vue）
> **配套**：[v0.4.1 实施计划](../project-management/v0.4/v0.4_patch_care_simple_实施计划.md)

---

## 〇、TL;DR

桌宠开机自启时**做一件事**：建一条 SSE 长连接。

```
GET /v1/care/stream?client_id=<本机机器号>
```

- 桌宠**不需要**知道 `paper_id`（服务端自己查）
- 桌宠**不需要**register / cancel 任何端点
- 桌宠**不需要**心跳上报
- 桌宠**不需要**做任何调度 / 定时器 / 状态机
- 用户下机时**服务端自动检测**（不依赖桌宠通知）

只需收 SSE event 走现有 wake_pet。

---

## 一、底层假设（重庆 8 圈连锁场景）

| 假设 | 含义 |
|---|---|
| **桌宠开机自启** = 用户上机 | 8 圈电竞馆"不上机机器启动不了"硬约束 |
| **桌宠运行期间**用户不变 | 不会中途换人（换人要重启机器） |
| **桌宠关闭** = 用户下机 | 客户机锁定/关机 → 桌宠进程退出 |

如果上述任一假设不成立（比如机器整天开着），需要对接产品确认后调整设计。

---

## 二、唯一端点：`GET /v1/care/stream`

### 2.1 Request

```http
GET /v1/care/stream?client_id=PC017 HTTP/1.1
Host: <api_host>
Authorization: Bearer <LANGGRAPH_API_TOKEN>
Accept: text/event-stream
Cache-Control: no-cache
```

| Query 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `client_id` | string | ✅ | 本机机器号（PC017 / VIP3 等）。桌宠从机器系统获取（环境变量 / 主机名 / 8 圈客户机软件提供的本地接口任选其一） |

### 2.2 Response

#### 2.2.1 HTTP 响应头

```
HTTP/1.1 200 OK
Content-Type: text/event-stream; charset=utf-8
Cache-Control: no-cache
Connection: keep-alive
X-Accel-Buffering: no
Transfer-Encoding: chunked
```

#### 2.2.2 事件流体

服务端持续发两种内容：

**a) 心跳注释行**（每 30s 一条，无业务意义，**桌宠端忽略**）：

```
: keepalive

```

**b) care_notification 事件**（业务消息，服务端判断时机推送）：

```
event: care_notification
data: {"id":"<uuid>","created_at":1789200000,"type":"care_low_balance",
       "text":"余额12元啦，快没钱啦～要不要充点？充200送50（你常充档位），也可以充100送20（灵活小档）。",
       "packages":[
         {"name":"充200送50","amount":200,"reason":"你常充档位"},
         {"name":"充100送20","amount":100,"reason":"灵活小档"}
       ],
       "facts":{"current_balance":12.0,"area":"电竞区"}}

```

#### 2.2.3 `care_notification` data 字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 通知唯一 ID（uuid hex），用于日志关联 |
| `created_at` | int | unix 秒时间戳 |
| `type` | string | 当前仅 `care_low_balance`；v0.6 起会有更多类型 |
| `text` | string | 完整朗读文案（已拼好套餐），**桌宠端直接走 TTS** |
| `packages` | array | 1-2 档套餐建议；可选展示在通知气泡 |
| `packages[].name` | string | 套餐名 |
| `packages[].amount` | int | 充值金额（元）|
| `packages[].reason` | string | 推荐理由 |
| `facts.current_balance` | number | 当前总余额（元） |
| `facts.area` | string | 区域名 |

### 2.3 异常响应

| 情况 | HTTP | 行为 |
|---|---|---|
| `CARE_ENABLED=false`（灰度未开） | **404**（v0.4.1 patch+2 改：原 503） | 桌宠端**应静默关掉关怀流程**，不重连。对外伪装不存在 |
| `client_id` 为空 / 不符 `(?:PC\|VIP)\d{1,5}` 正则（v0.4.1 patch+2 新增校验） | 400 | 客户端错误，自查 |
| `Authorization` 无效 | 401 | token 配错 |

正常情况服务端**永远返 200 + SSE**，业务异常（卡未上机 / 余额接口异常 / 用户下机）由服务端协程内部处理，桌宠端**只收 SSE 数据**。

---

## 三、桌宠端集成步骤

### 3.1 启动时（Qt onCreate / PetWidget 构造）

```cpp
// 1) 拿 client_id（本地获取）
QString clientId = qEnvironmentVariable("CLIENT_ID");          // 优先环境变量
if (clientId.isEmpty()) {
    clientId = QSysInfo::machineHostName();                     // 退回主机名
}
// 或读 8 圈客户机软件本地接口；具体来源由部署侧确认

// 2) 建 SSE 长连接（Qt 没有原生 EventSource，自己用 QNetworkAccessManager）
m_careSse = new CareSseClient(this);
connect(m_careSse, &CareSseClient::careNotification,
        this, &PetWidget::onCareNotification);
m_careSse->start(
    QString("%1/v1/care/stream?client_id=%2").arg(API_BASE).arg(clientId),
    apiToken
);
```

### 3.2 收到 care_notification

```cpp
void PetWidget::onCareNotification(const QJsonObject& payload) {
    // payload = data 字段解析后的 JSON
    // 通过 ChatBridge 转 Vue（复用现有 wake_pet 流程）
    m_chatBridge->pushToJS("careNotification", payload);
}
```

Vue 侧（约 20 行）：

```js
// 监听 ChatBridge 推上来的事件
window.addEventListener("careNotificationFromHost", (evt) => {
  const notif = evt.detail;          // 完整 payload
  // 走现有 wake_pet 流程
  triggerWakePet({
    text: notif.text,                // 完整朗读文案
    packages: notif.packages,        // 可选：显示在通知气泡
    facts: notif.facts,              // 可选：余额/区域
  });
});
```

### 3.3 关闭时（Qt onClose / 进程退出）

```cpp
PetWidget::~PetWidget() {
    if (m_careSse) m_careSse->stop();   // 关 SSE 连接即可
}
```

**不需要**主动通知服务端"下机"——服务端协程会通过 `queryBalance` 自动检测。

---

## 四、SSE 解析要点（Qt 实现）

Qt 没有原生 `EventSource`，但 SSE 协议本身极简。约 120 行 C++ 实现：

### 4.1 基础流程

```cpp
class CareSseClient : public QObject {
    Q_OBJECT
public slots:
    void start(QString url, QString token) {
        QNetworkRequest req(url);
        req.setRawHeader("Authorization", "Bearer " + token.toUtf8());
        req.setRawHeader("Accept", "text/event-stream");
        req.setRawHeader("Cache-Control", "no-cache");

        m_reply = m_nam->get(req);
        connect(m_reply, &QNetworkReply::readyRead, this, &CareSseClient::onChunk);
        connect(m_reply, &QNetworkReply::errorOccurred, this, &CareSseClient::onError);
        connect(m_reply, &QNetworkReply::finished, this, &CareSseClient::onFinished);
    }

private slots:
    void onChunk() {
        m_buf.append(m_reply->readAll());
        // SSE 事件以空行（\n\n）分隔
        int idx;
        while ((idx = m_buf.indexOf("\n\n")) >= 0) {
            QByteArray block = m_buf.left(idx);
            m_buf.remove(0, idx + 2);
            parseBlock(block);
        }
    }

    void parseBlock(const QByteArray& block) {
        QString eventName = "message";
        QByteArray data;
        for (const auto& line : block.split('\n')) {
            if (line.startsWith(':')) continue;             // 注释行
            if (line.startsWith("event:")) {
                eventName = QString::fromUtf8(line.mid(6).trimmed());
            } else if (line.startsWith("data:")) {
                data.append(line.mid(5).trimmed());
            }
        }
        if (eventName == "care_notification" && !data.isEmpty()) {
            QJsonObject payload = QJsonDocument::fromJson(data).object();
            emit careNotification(payload);
        }
    }
};
```

### 4.2 断线重连（指数退避）

```cpp
void CareSseClient::onError(QNetworkReply::NetworkError) {
    // 指数退避：1s, 2s, 4s, 8s, 16s, ... 上限 30s
    m_retryDelay = std::min(m_retryDelay * 2, 30000);
    QTimer::singleShot(m_retryDelay, this, [this]() {
        start(m_lastUrl, m_lastToken);
    });
}
```

### 4.3 注意事项

| 注意点 | 说明 |
|---|---|
| **行缓冲** | TCP 包到达不一定按 SSE 帧边界；用 `QByteArray m_buf` 累积，按 `\n\n` 分割 |
| **`: keepalive` 注释行** | 忽略，不要 emit 信号 |
| **`event:` 未指定时** | 按 SSE 规范默认是 `message`，本契约只关心 `care_notification`，其他可忽略 |
| **UTF-8** | `data:` 字段含中文，按 UTF-8 解码 |
| **连接 idle timeout** | 服务端每 30s 发 `: keepalive`，nginx 配置 `proxy_read_timeout 3600s`；客户端 idle 检测可不做 |

---

## 五、灰度策略

桌宠端**无需感知灰度**：
- 灰度关闭（CARE_ENABLED=false）→ stream 返 503 → 桌宠端**收到 503 后停止重连，静默**
- 灰度开启 → stream 返 200 SSE 流 → 桌宠端正常收消息

桌宠端**不应**做客户端 feature flag——服务端单点控制即可。

---

## 六、错误处理建议

| 场景 | 桌宠端动作 |
|---|---|
| 启动时拿不到 `client_id` | 不建 SSE 连接 + 记日志（无 client_id 无法工作） |
| stream 返 503 | 不重试，记 info 日志（灰度未开，正常） |
| stream 返 401 | 弹通知"API token 配错"，不重试 |
| stream 返 400 | 检查 client_id 参数，记日志 |
| SSE 连接被服务端断（连接活过 ≥ 5s） | 指数退避重连（1s→2s→4s→...30s 上限） |
| SSE 连接被服务端断（连接 < 5s 内即断） | **进入"快断退避"模式**，详见下文 |
| 网络抖动断 | 按"活过 ≥ 5s"那行处理 |
| 收到 care_notification 但解析失败 | 记错误日志，不影响 SSE 连接（继续等下一条） |

### 6.1 快断退避（重要）

服务端 SSE 现在会在 `handle_session` 协程退出时主动关连接（v0.4.1 patch+1，避免 task 死后假活发 keepalive）。常见的"立即断"原因：

- **client_id 不符服务端正则** `(?:PC|VIP)\d{1,5}` → 部署期配置错（运营给的机器号不是 PC/VIP 开头）
- **online_status=0**（客户机激活但无人上机）→ 用户下机后桌宠没退出，仍尝试维持连接
- **paper_id 反查失败** → 上游 8 圈用户系统暂时不可用

这三种原因下，桌宠端的标准 1s→2s 指数退避会**立刻又失败**，形成几秒一次的高频空转。1000 台错配桌宠同时跑 = ~50 QPS 持续打到上游 billing，可能拖垮 8 圈接口。

**桌宠端必须实现的快断退避**：

```cpp
void CareSseClient::onError(QNetworkReply::NetworkError) {
    qint64 connDurationMs = m_connectStartedAt.msecsTo(QDateTime::currentDateTime());

    if (connDurationMs < 5000) {
        // 活过 < 5s 就断 → 多半是业务退出，不是网络抖动
        m_quickBreakCount += 1;
        if (m_quickBreakCount >= 3) {
            // 连续 3 次快断：进入冷却
            m_retryDelay = 5 * 60 * 1000;   // 5 分钟
        } else {
            m_retryDelay = std::min(m_retryDelay * 2, 30000);
        }
    } else {
        // 正常断（活过 ≥ 5s）→ 重置计数 + 走标准退避
        m_quickBreakCount = 0;
        m_retryDelay = std::min(m_retryDelay * 2, 30000);
    }

    QTimer::singleShot(m_retryDelay, this, [this]() {
        start(m_lastUrl, m_lastToken);
    });
}
```

收到任何 `care_notification` 或正常活过 5 分钟可视为"健康连接"，可重置 `m_quickBreakCount = 0` 和 `m_retryDelay = 1000`。

**为什么是 5s 阈值**：服务端 `handle_session` 在业务退出场景下连完整的 `_fetch_client_user` + `_fetch_balance` 都不一定走完（最早在第一次 `billing.session` 失败就 return），通常 < 2s 就关连接；正常网络抖动断的场景，连接已经活了几分钟到几小时。5s 是个安全的分水岭。

---

## 七、性能与资源

| 维度 | 实测 / 预估 |
|---|---|
| 单连接服务端协程开销 | < 10KB 内存 |
| SSE 长连 TCP keepalive 流量 | 30s/条 `: keepalive\n\n` ≈ 0.4 字节/秒 |
| 真实业务消息 | 每用户 1 次会话最多约 2-3 条通知 |
| 桌宠端推送处理延迟 | 服务端 emit 到桌宠 onChunk < 1s |
| 灰度规模上限 | 单 langgraph-moii 实例支撑 10k 并发 SSE 无压力 |

---

## 八、运维诊断（仅内部）

如果用户报"我余额低了桌宠没提醒"，运维可调：

```http
GET /v1/care/inspect?client_id=PC017 HTTP/1.1
Authorization: Bearer <token>
X-Internal-Token: <CARE_DEBUG_TOKEN>
```

返回当前协程状态：

```json
{
  "code": 0,
  "data": {
    "session": {
      "client_id": "PC017",
      "paper_id": "M12345",
      "area_name": "电竞区",
      "session_started_at": 1789200000,
      "last_pushed_balance": 12.0,
      "next_check_at_estimate": 1789210800,
      "last_observed_balance": 11.5,
      "last_observed_at": 1789209600,
      "last_error": null,
      "last_errors": [],
      "connected": true
    },
    "process_total_active": 87,
    "now": 1789210000
  }
}
```

| 字段 | 含义 | 排错用 |
|---|---|---|
| `client_id` | 桌宠机器号（请求传入的） | — |
| `paper_id` | 服务端反查到的会员号 | null = `queryClientUser` 失败 / 未上机 |
| `area_name` | 区域名（来自 `queryClientUser` / `queryBalance`） | 服务端用它查单价、决定下次复查间隔 |
| `session_started_at` | SSE 连接建立时刻（unix 秒） | 看协程已存活多久 |
| `last_pushed_balance` | 上次推送时的余额 | null = 还没推过；非 null 但很久没动 = 处于"等用户充值"静默期 |
| `next_check_at_estimate` | 下次复查的预计时刻（unix 秒） | 看是不是太久还没到，或与 `last_observed_at` 对照 |
| `last_observed_balance` | 最近一次 `queryBalance` 拿到的余额 | 看上游接口是否正常返数据 |
| `last_observed_at` | 最近一次 `queryBalance` 时刻 | null = 协程还没跑完初始余额查询 |
| `last_error` | 最近一条退出原因（兼容字段，等于 `last_errors[-1].msg`） | 非 null = handle_session 已退出，常见值见下表 |
| `last_errors` | ring buffer：最近 5 条错误 `[{at: unix秒, msg: str}]` | 多步退出时（step1 fail → step2 fail）保留链路，比 `last_error` 信息更全 |
| `connected` | SSE 连接是否还活着（task 未 done） | false = 协程已退出，桌宠端理应已重连 |

**`last_error` 常见取值**（来自 `handler.py`，部署期排错对照）：

| `last_error` 内容 | 含义 | 处理 |
|---|---|---|
| `billing.session 调用失败或返回空（可能 client_id 格式不符或上游不可达）` | 上游 401/网络异常，**或** `client_id` 不符 `(?:PC|VIP)\d{1,5}` 正则 | 查 client_id 来源；查上游可达性 |
| `online_status=X（非在线，需要 1 或 2）` | 客户机已激活但无人上机（X=0） | 正常，桌宠应停连或大幅退避 |
| `billing.session 返回空 paper_id` | 上游未返会员号 | 查 8 圈用户系统数据 |
| `billing.balance 初始查询失败或返回 online=false` | paper_id 拿到了，但余额接口报"未在线" | 用户刚下机 / 上游数据不一致 |
| `billing.balance 复查失败或返回 online=false（用户下机）` | 主循环里复查，用户已下机 | 正常退出 |

**生产环境**：nginx **deny** `/v1/care/inspect` location，仅内网测试服可访问（已在 `nginx/conf.d/default.conf` 配置 `deny all + return 404`）。

---

## 九、变更记录

| 日期 | 版本 | 改动 |
|---|---|---|
| 2026-05-15 | v0.4.1 patch+2 | **复审反馈修复（11 处）**：P0#2 — `client_id` 加 `(?:PC\|VIP)\d{1,5}` 正则校验（端点级，比上游早拒）；P1#3 — `CARE_ENABLED=false` 改返 404 隐藏功能；P1#4 — emit queue 满时不再 silent drop，改入 sentinel 关连接让客户端按 §6.1 重连；P1#5 — `gen finally` cancel 后 `await session_task` 等真实退出；P1#6 — 同 client_id 重连先 cancel + await 旧 task 防上游放大；P2#7 — 金额 `round(2)` 防 float 漂移；P2#8 — `_extract` 抽到 `services/care/_internal.py` 共用；P2#9 — `last_error` 升级为 `last_errors` ring buffer（最近 5 条）；P2#10 — `CARE_AREA_PRICES` 单源 of truth（`reply_enhancer.py` 引用 config）；P2#11 — `_area_price_for` 模糊匹配 `VIP*/电竞*/普通*` 业务名；P2#12 — `done_callback` 立即 `inspect.unregister` 缩短残留窗口 |
| 2026-05-15 | v0.4.1 patch+1 | **服务端 4 处修复**：① P0 — `handle_session` 退出后 SSE 主动关闭，不再发 keepalive 假活（gen 监听 task done sentinel）；② P0 — inspect register/unregister 改 handle 比对，防止 client_id 重连竞态误删新注册项；③ P1 — nginx 加 `/v1/care/inspect` 精确 deny + return 404；④ P2 — `SessionInfo` 新增 `last_error` 字段暴露 handler 退出原因。**文档同步**：§六 新增 6.1 快断退避（强烈建议桌宠端实现）；§八 inspect 字段表完整化（10 个字段全列）+ 加 `last_error` 常见取值参照表 |
| 2026-05-15 | v0.4.1 极简版 | 重写：纯 SSE 长连接生命周期模型；删除 register/cancel/_debug；桌宠端 client_id 入口，paper_id 由服务端反查 |
| ~~2026-05-12~~ | ~~v0.4.1 v2~~ | ~~递归 timer + max_seen + 3 个 Redis key + 13 个 env~~ → **被本版本取代** |
| ~~2026-05-09~~ | ~~v0.4.1 v1~~ | ~~register/cancel + 当日去重~~ → **被本版本取代** |
