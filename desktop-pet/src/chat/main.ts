/**
 * 聊天窗口 — 直连 Dify Chat API
 *
 * 两种模式：
 * 1. DIFY 模式（默认）：直接调用 Dify /v1/chat-messages API
 * 2. IFRAME 模式：嵌入 webapp-conversation 页面
 */

// ===== 配置 =====
const DIFY_API_URL = "http://localhost/v1";     // Dify API 地址
const DIFY_API_KEY = "app-demo-key";            // Dify App API Key
const USE_IFRAME = false;                        // true = iframe 模式
const IFRAME_URL = "http://localhost:3001";       // webapp-conversation 地址
const LEARN_API = "http://localhost:8004/api/learn/by-machine"; // 画像学习接口

/** 关窗时触发画像学习 */
async function triggerLearn() {
  const params = new URLSearchParams(window.location.search);
  const machineId = params.get("machine_id") || "";
  if (!machineId) return;
  try {
    await fetch(`${LEARN_API}/${machineId}`, { method: "POST" });
  } catch {
    // 学习失败不阻塞关窗
  }
}

// ===== DOM =====
const closeBtn = document.getElementById("close-btn") as HTMLButtonElement;
const minimizeBtn = document.getElementById("minimize-btn") as HTMLButtonElement | null;
const loading = document.getElementById("loading") as HTMLElement;
const frame = document.getElementById("chat-frame") as HTMLIFrameElement;
const chatUI = document.getElementById("chat-ui") as HTMLElement;

let conversationId = "";

if (USE_IFRAME) {
  // IFRAME 模式
  chatUI.style.display = "none";
  frame.src = IFRAME_URL;
  frame.addEventListener("load", () => {
    loading.style.display = "none";
    frame.style.display = "block";
  });
} else {
  // DIFY 直连模式
  frame.style.display = "none";
  loading.style.display = "none";
  chatUI.style.display = "flex";
}

// ===== 聊天 UI 逻辑 =====
const messagesEl = document.getElementById("messages") as HTMLElement;
const inputEl = document.getElementById("chat-input") as HTMLTextAreaElement;
const sendBtn = document.getElementById("send-btn") as HTMLButtonElement;

function addMessage(role: "user" | "bot", text: string): HTMLElement {
  const div = document.createElement("div");
  div.className = `msg msg-${role}`;
  div.textContent = text;
  messagesEl.appendChild(div);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return div;
}

async function sendMessage() {
  const query = inputEl.value.trim();
  if (!query) return;

  inputEl.value = "";
  inputEl.style.height = "auto";
  sendBtn.disabled = true;

  addMessage("user", query);
  const botEl = addMessage("bot", "");
  botEl.classList.add("typing");

  try {
    const resp = await fetch(`${DIFY_API_URL}/chat-messages`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${DIFY_API_KEY}`,
      },
      body: JSON.stringify({
        inputs: {},
        query,
        response_mode: "streaming",
        conversation_id: conversationId,
        user: "desktop-pet-user",
      }),
    });

    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

    const reader = resp.body?.getReader();
    const decoder = new TextDecoder();
    let fullText = "";

    if (reader) {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value, { stream: true });
        const lines = chunk.split("\n");

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          const data = line.slice(6);
          if (data === "[DONE]") continue;

          try {
            const evt = JSON.parse(data);

            if (evt.event === "message" || evt.event === "agent_message") {
              fullText += evt.answer || "";
              botEl.textContent = fullText;
              messagesEl.scrollTop = messagesEl.scrollHeight;
            }

            if (evt.conversation_id) {
              conversationId = evt.conversation_id;
            }
          } catch {
            // 非 JSON 行，忽略
          }
        }
      }
    }

    if (!fullText) {
      botEl.textContent = "（无响应）";
    }
  } catch (err) {
    botEl.textContent = `连接失败：${err instanceof Error ? err.message : "未知错误"}`;
    botEl.classList.add("error");
  }

  botEl.classList.remove("typing");
  sendBtn.disabled = false;
  inputEl.focus();
}

// 发送按钮
sendBtn.addEventListener("click", sendMessage);

// 回车发送（Shift+Enter 换行）
inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

// 输入框自适应高度
inputEl.addEventListener("input", () => {
  inputEl.style.height = "auto";
  inputEl.style.height = Math.min(inputEl.scrollHeight, 120) + "px";
});

// 快捷按钮
document.querySelectorAll<HTMLButtonElement>(".quick-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    inputEl.value = btn.dataset.query || "";
    sendMessage();
  });
});

// ===== 窗口控制（关窗触发画像学习）=====
closeBtn.addEventListener("click", async () => {
  await triggerLearn();
  try {
    const { invoke } = await import("@tauri-apps/api/core");
    await invoke("close_chat");
  } catch {
    try {
      const { getCurrentWebviewWindow } = await import("@tauri-apps/api/webviewWindow");
      await getCurrentWebviewWindow().close();
    } catch {
      window.close();
    }
  }
});

minimizeBtn?.addEventListener("click", async () => {
  try {
    const { getCurrentWebviewWindow } = await import("@tauri-apps/api/webviewWindow");
    await getCurrentWebviewWindow().minimize();
  } catch {
    // ignore
  }
});

// 超时处理（iframe 模式）
if (USE_IFRAME) {
  setTimeout(() => {
    if (loading.style.display !== "none") {
      loading.innerHTML = `
        <span style="color: #ef4444; font-size: 13px;">连接失败</span>
        <span style="font-size: 11px; color: #6b7280;">请确认聊天服务已启动</span>
        <button onclick="location.reload()" style="
          margin-top: 8px; padding: 6px 16px; border-radius: 8px;
          background: linear-gradient(135deg, #6366f1, #8b5cf6);
          color: white; border: none; cursor: pointer; font-size: 12px;
        ">重试</button>
      `;
    }
  }, 10000);
}
