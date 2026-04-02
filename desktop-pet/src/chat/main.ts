/**
 * 聊天窗口控制器
 * - 加载 webapp-conversation 到 iframe
 * - 关闭/最小化按钮
 */

const CHAT_URL = "http://localhost:3001"; // webapp-conversation 地址
const LEARN_API = "http://localhost:8004/api/learn/by-machine"; // 画像学习接口

/** 关窗时触发画像学习 */
async function triggerLearn() {
  // 从 URL 参数或默认值取 machine_id
  const params = new URLSearchParams(window.location.search);
  const machineId = params.get("machine_id") || "";
  if (!machineId) return;
  try {
    await fetch(`${LEARN_API}/${machineId}`, { method: "POST" });
  } catch {
    // 学习失败不阻塞关窗
  }
}

const frame = document.getElementById("chat-frame") as HTMLIFrameElement;
const loading = document.getElementById("loading") as HTMLElement;
const closeBtn = document.getElementById("close-btn") as HTMLButtonElement;
const minimizeBtn = document.getElementById("minimize-btn") as HTMLButtonElement | null;

// 加载聊天页面
frame.src = CHAT_URL;
frame.addEventListener("load", () => {
  loading.style.display = "none";
  frame.style.display = "block";
});

// 加载超时处理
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

// 关闭按钮 — 触发画像学习 + 关闭窗口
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

// 最小化按钮
minimizeBtn?.addEventListener("click", async () => {
  try {
    const { getCurrentWebviewWindow } = await import("@tauri-apps/api/webviewWindow");
    await getCurrentWebviewWindow().minimize();
  } catch {
    // ignore
  }
});
