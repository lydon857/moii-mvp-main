/**
 * 气泡提示控制器
 */

export class BubbleController {
  private el: HTMLElement;
  private hideTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(el: HTMLElement) {
    this.el = el;
  }

  show(text: string, duration = 3000) {
    if (this.hideTimer) {
      clearTimeout(this.hideTimer);
    }
    this.el.textContent = text;
    this.el.classList.add("show");

    this.hideTimer = setTimeout(() => {
      this.el.classList.remove("show");
      this.hideTimer = null;
    }, duration);
  }

  hide() {
    if (this.hideTimer) {
      clearTimeout(this.hideTimer);
      this.hideTimer = null;
    }
    this.el.classList.remove("show");
  }
}
