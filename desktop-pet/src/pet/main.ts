/**
 * 8PClaw 桌面宠物 — 电竞机器人
 *
 * 功能：
 * - 透明窗口中渲染动画角色
 * - 拖拽移动
 * - 点击弹出聊天窗口
 * - 随机待机动画（呼吸、眨眼、挥手）
 * - 气泡提示
 */

import { PetRenderer } from "./renderer";
import { setupDrag } from "./drag";
import { BubbleController } from "./bubble";

// 初始化
const container = document.getElementById("pet-container")!;
const bubble = new BubbleController(document.getElementById("bubble")!);

// 渲染器（Lottie 或 SVG fallback）
const renderer = new PetRenderer(container);
renderer.play("idle");

// 拖拽
setupDrag(container);

// 点击 → 打开聊天
let mouseDownTime = 0;
container.addEventListener("mousedown", () => {
  mouseDownTime = Date.now();
});

container.addEventListener("mouseup", async () => {
  const elapsed = Date.now() - mouseDownTime;
  if (elapsed < 250) {
    // 短点击 = 切换聊天窗口（开/关）
    renderer.play("click");
    try {
      const { invoke } = await import("@tauri-apps/api/core");
      await invoke("toggle_chat");
    } catch {
      // 开发模式（非 Tauri 环境）：新窗口打开聊天
      window.open("/chat.html", "chat", "width=420,height=680");
    }
  }
});

// 随机待机动画
function scheduleRandom() {
  const delay = 4000 + Math.random() * 8000; // 4-12 秒
  setTimeout(() => {
    if (renderer.currentState === "idle") {
      const actions: Array<"blink" | "wave"> = ["blink", "wave"];
      const action = actions[Math.floor(Math.random() * actions.length)];
      renderer.play(action);
    }
    scheduleRandom();
  }, delay);
}
scheduleRandom();

// 启动气泡
setTimeout(() => {
  bubble.show("点我开始聊天 💬", 4000);
}, 2000);

// 定时随机气泡
const tips = [
  "有什么想问的吗？",
  "今天战绩如何？🎮",
  "需要帮忙点单吗？🍜",
  "设备有问题随时找我～",
  "我是你的 AI 小助手！",
];

setInterval(() => {
  if (Math.random() > 0.6) {
    const tip = tips[Math.floor(Math.random() * tips.length)];
    bubble.show(tip, 3000);
  }
}, 15000);
