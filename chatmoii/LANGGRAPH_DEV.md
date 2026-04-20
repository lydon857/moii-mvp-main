# chatmoii × LangGraph Server v0.2 开发参考

> 对应服务文档版本：`v0.2.0`（`feature/api-cleanup`，2026-04-16）  
> 本文只记录 chatmoii 桌宠场景实际会用到的部分，完整接口见 `langgraph-integration.md`。

---

## 一、环境配置

在项目根目录创建 `.env.local`（不提交 git）：

```env
VITE_LANGGRAPH_BASE_URL=http://192.168.1.29:8100
VITE_LANGGRAPH_API_TOKEN=your_token_here
```

> 当前 `chat.js` 的硬编码地址是走 Dify 层（port 80）。  
> 正式切 LangGraph 直连时改 `BASE_URL` 为 `:8100`，Token 换成 `LANGGRAPH_API_TOKEN`。

---

## 二、方法速查

封装文件：`src/api/langgraph.js`

| 方法 | 用途 | 关键入参 |
|---|---|---|
| `streamChat()` | 流式对话（主入口） | `query` `siteId` `paperId` `inputModality` |
| `flushConversation()` | 会话结束 → 触发记忆提炼 | `conversationId` `paperId` |
| `getHistory()` | 拉取历史消息 | `sessionId` `limit` `offset` |
| `transcribeAudio()` | 语音 → 文字（PR #59） | `audioBlob` |

---

## 三、使用示例

### 3.1 发送文字消息（App.vue 替换 streamChat 调用处）

```js
import { streamChat } from '@/api/langgraph'

// App.vue 的 handleSend，原来传 { query, conversationId }，现在加上 siteId / paperId
await streamChat({
  query:           userText,
  conversationId:  conversationId.value,
  paperId:         'card_5009992233_001',   // 从 Qt 侧注入或登录态取
  siteId:          '5009992233',            // ⚠️ 必传，W4 后缺失会返回 400
  inputModality:   'text',
  onChunk(answer, cid) {
    // 更新 AI 消息气泡
    conversationId.value = cid
    lastAiMessage.value.content += answer
  },
  onEnd(usage) {
    stats.value.tokens += usage?.total_tokens ?? 0
  },
  onError(err) {
    console.error('对话失败', err)
  },
})
```

### 3.2 发送语音消息

录音结束后的完整流程：录音 Blob → (可选 transcribeAudio) → streamChat

```js
import { streamChat, transcribeAudio } from '@/api/langgraph'

// useRecorder onStop 回调里
async function handleVoiceEnd(duration, audioBlob) {
  // ── 方案 A：PR #59 合入后用服务端 ASR ────────────────
  // const { text } = await transcribeAudio(audioBlob)
  // await streamChat({ query: text, inputModality: 'voice', siteId, paperId, ... })

  // ── 方案 B（当前可用）：把音频上传后得到文字再发对话 ──
  // const { text } = await uploadAudio(audioBlob, duration)  // upload.js
  await streamChat({
    query:         recognizedText,   // 从 ASR 或上传接口拿到的文字
    conversationId: conversationId.value,
    paperId:       currentPaperId,
    siteId:        currentSiteId,
    inputModality: 'voice',          // 告知后端压缩回复 ≤80 字，TTS 友好
    onChunk, onEnd, onError,
  })
}
```

### 3.3 会话结束时提炼记忆

在以下时机调用 `flushConversation`：
- 用户点击「清空」/ 关闭窗口
- 会话超时（Qt 侧可监听页面隐藏事件）

```js
import { flushConversation } from '@/api/langgraph'

// App.vue handleClear 里，clear 消息列表之前先 flush
async function handleClear() {
  if (conversationId.value) {
    try {
      await flushConversation(conversationId.value, currentPaperId, currentSiteId)
    } catch (e) {
      // flush 失败不阻塞用户操作，静默记录即可
      console.warn('flush 失败', e)
    }
  }
  messages.value = []
  conversationId.value = ''
}
```

Qt 窗口关闭时也要 flush（在 Qt 侧通过 `page.runJavaScript` 调用或监听 `beforeunload`）：

```js
// main.js 或 App.vue
window.addEventListener('beforeunload', () => {
  if (conversationId.value && currentPaperId) {
    // beforeunload 只能用同步 fetch，不能用 axios
    navigator.sendBeacon(
      `${BASE_URL}/v1/conversation/${conversationId.value}/flush`,
      JSON.stringify({ paper_id: currentPaperId, site_id: currentSiteId })
    )
  }
})
```

### 3.4 拉取历史消息

```js
import { getHistory } from '@/api/langgraph'

const { messages, count } = await getHistory(sessionId, 50, 0)
// messages[].role: 'human' | 'ai'
// messages[].content: string
// messages[].tools_called: string[]（AI 消息才有）
```

---

## 四、Qt 侧如何传入 paperId / siteId

Qt WebEngine 通过 `QWebChannel` 或 URL 参数把登录态注入到页面，推荐做法：

```cpp
// Qt 侧在加载页面时拼参数
view->load(QUrl("qrc:/index.html?paper_id=card_001&site_id=5009992233"));
```

```js
// main.js 或 App.vue setup 里读取
const params    = new URLSearchParams(window.location.search)
const paperId   = params.get('paper_id') || ''
const siteId    = params.get('site_id')  || ''
```

---

## 五、注意事项 / 常见坑

| 问题 | 处理 |
|---|---|
| `siteId` 忘传 | W4 后服务端会升 400，现在也会在 `/admin/metrics` 里累积 `missing_site_id` 计数 |
| `paperId` 写成 `userId` | 后端已统一 `paper_id`，字段名必须对 |
| 语音回复太长不适合 TTS | 传 `inputModality: 'voice'`，后端自动压缩 ≤80 字首句 |
| flush 调用时机 | 会话结束（清空/关窗/超时）都要调，不然记忆不落库 |
| `transcribeAudio` 404 | PR #59 还未合入，等上线公告再切 |
| 流式收不到事件（nginx 场景） | 代理层加 `proxy_buffering off; proxy_read_timeout 300s;` |
| 401 全部失败 | 检查 `VITE_LANGGRAPH_API_TOKEN` 是否正确，Dify 的 `app-xxx` token 不能直连 LangGraph |

---

## 六、废弃接口时间线

| 废弃接口 | Sunset | 替代 |
|---|---|---|
| `POST /v1/agent/chat` | 2026-05-16 | `POST /v1/chat-messages` |
| `POST /v1/session/{id}/flush` | 2026-05-16 | `POST /v1/conversation/{id}/flush` |
| `POST /v1/session/{id}/learn` | 2026-05-16 | `POST /v1/conversation/{id}/flush` |
| `GET /v1/graph` | 已 deprecated | `GET /admin/graph`（需 ADMIN token） |

收到响应带 `Deprecation: true` header 时，按 `Link` header 里的地址迁移。

---

## 七、文件变更记录

| 文件 | 说明 |
|---|---|
| `src/api/langgraph.js` | 新建，v0.2 API 封装 |
| `src/api/chat.js` | 原 Dify 直连封装，迁移完成后可删除 |
| `src/api/upload.js` | 音频上传，PR #59 合入后可用 `transcribeAudio` 替代 |
