/**
 * 宠物角色渲染器
 *
 * V1: 使用内联 SVG + CSS 动画（无需外部 Lottie 资源文件）
 * 后续升级：替换为 Lottie JSON 动画
 */

export type PetState = "idle" | "blink" | "wave" | "click";

export class PetRenderer {
  private container: HTMLElement;
  private _currentState: PetState = "idle";
  private animTimeout: ReturnType<typeof setTimeout> | null = null;

  get currentState(): PetState {
    return this._currentState;
  }

  constructor(container: HTMLElement) {
    this.container = container;
    this.container.innerHTML = this.buildSVG();
  }

  play(state: PetState) {
    this._currentState = state;

    if (this.animTimeout) {
      clearTimeout(this.animTimeout);
      this.animTimeout = null;
    }

    const eyes = this.container.querySelectorAll<SVGElement>(".eye");
    const leftArm = this.container.querySelector<SVGElement>("#left-arm");
    const body = this.container.querySelector<SVGElement>("#body-group");
    const antenna = this.container.querySelector<SVGElement>("#antenna-light");

    switch (state) {
      case "idle":
        eyes.forEach(e => { e.style.transform = ""; e.style.transition = ""; });
        if (leftArm) { leftArm.style.transform = ""; leftArm.style.transition = ""; }
        break;

      case "blink":
        eyes.forEach(e => {
          e.style.transition = "transform 0.1s";
          e.style.transform = "scaleY(0.1)";
        });
        this.animTimeout = setTimeout(() => {
          eyes.forEach(e => {
            e.style.transition = "transform 0.15s";
            e.style.transform = "scaleY(1)";
          });
          this.animTimeout = setTimeout(() => { this._currentState = "idle"; }, 200);
        }, 150);
        break;

      case "wave":
        if (leftArm) {
          leftArm.style.transition = "transform 0.3s ease-in-out";
          leftArm.style.transformOrigin = "50% 100%";
          leftArm.style.transform = "rotate(-30deg)";
          this.animTimeout = setTimeout(() => {
            leftArm.style.transform = "rotate(10deg)";
            this.animTimeout = setTimeout(() => {
              leftArm.style.transform = "rotate(-25deg)";
              this.animTimeout = setTimeout(() => {
                leftArm.style.transform = "";
                this._currentState = "idle";
              }, 300);
            }, 300);
          }, 300);
        }
        break;

      case "click":
        // 弹跳 + 眼睛变亮
        if (body) {
          body.style.transition = "transform 0.15s ease-out";
          body.style.transform = "translateY(-8px)";
          if (antenna) {
            antenna.style.transition = "fill 0.1s";
            antenna.setAttribute("fill", "#818cf8");
          }
          this.animTimeout = setTimeout(() => {
            body.style.transition = "transform 0.2s ease-in";
            body.style.transform = "translateY(0)";
            this.animTimeout = setTimeout(() => {
              if (antenna) antenna.setAttribute("fill", "#6366f1");
              this._currentState = "idle";
            }, 200);
          }, 150);
        }
        break;
    }
  }

  /** 电竞机器人 SVG — 赛博朋克风格 */
  private buildSVG(): string {
    return `
    <svg viewBox="0 0 160 160" xmlns="http://www.w3.org/2000/svg" style="width:160px;height:160px;">
      <defs>
        <!-- 身体渐变 -->
        <linearGradient id="bodyGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#2d2d3f"/>
          <stop offset="100%" stop-color="#1a1a2e"/>
        </linearGradient>
        <!-- 霓虹发光 -->
        <filter id="glow">
          <feGaussianBlur stdDeviation="2.5" result="blur"/>
          <feMerge>
            <feMergeNode in="blur"/>
            <feMergeNode in="SourceGraphic"/>
          </feMerge>
        </filter>
        <filter id="glow-strong">
          <feGaussianBlur stdDeviation="4" result="blur"/>
          <feMerge>
            <feMergeNode in="blur"/>
            <feMergeNode in="SourceGraphic"/>
          </feMerge>
        </filter>
      </defs>

      <g id="body-group">
        <!-- 呼吸动画 -->
        <animateTransform attributeName="transform" type="translate"
          values="0,0; 0,-2; 0,0" dur="3s" repeatCount="indefinite"/>

        <!-- 天线 -->
        <line x1="80" y1="28" x2="80" y2="14" stroke="#4a4a6a" stroke-width="2.5" stroke-linecap="round"/>
        <circle id="antenna-light" cx="80" cy="11" r="4" fill="#6366f1" filter="url(#glow-strong)">
          <animate attributeName="opacity" values="1;0.4;1" dur="2s" repeatCount="indefinite"/>
        </circle>

        <!-- 头部 -->
        <rect x="44" y="28" width="72" height="54" rx="16" fill="url(#bodyGrad)"
              stroke="#6366f1" stroke-width="1.5" stroke-opacity="0.4"/>

        <!-- 面罩/护目镜 -->
        <rect x="52" y="38" width="56" height="24" rx="10" fill="#0f0f1a"
              stroke="#818cf8" stroke-width="1" stroke-opacity="0.3"/>

        <!-- 眼睛 -->
        <g class="eye" style="transform-origin: 67px 50px">
          <ellipse cx="67" cy="50" rx="7" ry="7" fill="#818cf8" filter="url(#glow)"/>
          <ellipse cx="67" cy="50" rx="3" ry="3" fill="#c7d2fe"/>
        </g>
        <g class="eye" style="transform-origin: 93px 50px">
          <ellipse cx="93" cy="50" rx="7" ry="7" fill="#818cf8" filter="url(#glow)"/>
          <ellipse cx="93" cy="50" rx="3" ry="3" fill="#c7d2fe"/>
        </g>

        <!-- 嘴巴/指示灯 -->
        <rect x="72" y="66" width="16" height="3" rx="1.5" fill="#6366f1" opacity="0.6">
          <animate attributeName="width" values="16;12;16" dur="2s" repeatCount="indefinite"/>
          <animate attributeName="x" values="72;74;72" dur="2s" repeatCount="indefinite"/>
        </rect>

        <!-- 身体 -->
        <rect x="54" y="84" width="52" height="36" rx="10" fill="url(#bodyGrad)"
              stroke="#6366f1" stroke-width="1" stroke-opacity="0.3"/>

        <!-- 胸口 logo -->
        <text x="80" y="106" text-anchor="middle" font-size="11" font-weight="900"
              fill="#6366f1" filter="url(#glow)" font-family="monospace">8PC</text>

        <!-- 霓虹线条装饰 -->
        <line x1="58" y1="92" x2="70" y2="92" stroke="#818cf8" stroke-width="1" opacity="0.4"/>
        <line x1="90" y1="92" x2="102" y2="92" stroke="#818cf8" stroke-width="1" opacity="0.4"/>

        <!-- 左臂 -->
        <g id="left-arm">
          <rect x="34" y="88" width="18" height="8" rx="4" fill="#2d2d3f"
                stroke="#6366f1" stroke-width="1" stroke-opacity="0.3"/>
          <circle cx="35" cy="92" r="4" fill="#2d2d3f" stroke="#818cf8" stroke-width="1" stroke-opacity="0.3"/>
        </g>

        <!-- 右臂 -->
        <g id="right-arm">
          <rect x="108" y="88" width="18" height="8" rx="4" fill="#2d2d3f"
                stroke="#6366f1" stroke-width="1" stroke-opacity="0.3"/>
          <circle cx="125" cy="92" r="4" fill="#2d2d3f" stroke="#818cf8" stroke-width="1" stroke-opacity="0.3"/>
        </g>

        <!-- 腿/底座 -->
        <rect x="60" y="122" width="14" height="12" rx="4" fill="#2d2d3f"
              stroke="#6366f1" stroke-width="1" stroke-opacity="0.2"/>
        <rect x="86" y="122" width="14" height="12" rx="4" fill="#2d2d3f"
              stroke="#6366f1" stroke-width="1" stroke-opacity="0.2"/>

        <!-- 脚底发光 -->
        <ellipse cx="67" cy="136" rx="10" ry="3" fill="#6366f1" opacity="0.15">
          <animate attributeName="opacity" values="0.15;0.08;0.15" dur="3s" repeatCount="indefinite"/>
        </ellipse>
        <ellipse cx="93" cy="136" rx="10" ry="3" fill="#6366f1" opacity="0.15">
          <animate attributeName="opacity" values="0.15;0.08;0.15" dur="3s" repeatCount="indefinite"/>
        </ellipse>

        <!-- 地面阴影 -->
        <ellipse cx="80" cy="140" rx="35" ry="5" fill="rgba(99,102,241,0.08)"/>
      </g>
    </svg>`;
  }
}
