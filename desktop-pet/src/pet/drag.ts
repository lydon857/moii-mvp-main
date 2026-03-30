/**
 * 拖拽功能
 * - Tauri 环境：调用原生窗口拖拽
 * - 浏览器环境：CSS 模拟拖拽（开发用）
 */

export function setupDrag(container: HTMLElement) {
  container.addEventListener("mousedown", async (e: MouseEvent) => {
    if (e.button !== 0) return;

    try {
      // Tauri 环境：原生窗口拖拽
      const { getCurrentWebviewWindow } = await import("@tauri-apps/api/webviewWindow");
      const win = getCurrentWebviewWindow();
      await win.startDragging();
    } catch {
      // 浏览器开发模式：不做任何事（窗口不可拖拽）
    }
  });
}
