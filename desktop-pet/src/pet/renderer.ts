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

  /** 电竞机器人 V2 — 游戏头盔 + 耳机 + RGB 能量核心 */
  private buildSVG(): string {
    return `
    <svg viewBox="0 0 160 160" xmlns="http://www.w3.org/2000/svg" style="width:160px;height:160px;">
      <defs>
        <linearGradient id="bodyGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#2a2a3d"/>
          <stop offset="100%" stop-color="#171728"/>
        </linearGradient>
        <linearGradient id="headGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#32324a"/>
          <stop offset="100%" stop-color="#1e1e32"/>
        </linearGradient>
        <linearGradient id="visorGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#0a0a18"/>
          <stop offset="100%" stop-color="#12122a"/>
        </linearGradient>
        <linearGradient id="rgbGrad" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stop-color="#6366f1"/>
          <stop offset="33%" stop-color="#a855f7"/>
          <stop offset="66%" stop-color="#ec4899"/>
          <stop offset="100%" stop-color="#6366f1"/>
          <animate attributeName="x1" values="0;-1;0" dur="3s" repeatCount="indefinite"/>
          <animate attributeName="x2" values="1;0;1" dur="3s" repeatCount="indefinite"/>
        </linearGradient>
        <filter id="glow">
          <feGaussianBlur stdDeviation="2" result="b"/>
          <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
        <filter id="glow-s">
          <feGaussianBlur stdDeviation="3.5" result="b"/>
          <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
        <filter id="glow-rgb">
          <feGaussianBlur stdDeviation="5" result="b"/>
          <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
      </defs>

      <g id="body-group">
        <animateTransform attributeName="transform" type="translate"
          values="0,0; 0,-2.5; 0,0" dur="3s" repeatCount="indefinite"/>

        <!-- 地面 RGB 光晕 -->
        <ellipse cx="80" cy="148" rx="38" ry="6" fill="url(#rgbGrad)" opacity="0.12" filter="url(#glow-rgb)"/>

        <!-- ===== 腿 ===== -->
        <rect x="62" y="126" width="12" height="14" rx="5" fill="url(#bodyGrad)" stroke="#6366f1" stroke-width="0.8" stroke-opacity="0.25"/>
        <rect x="86" y="126" width="12" height="14" rx="5" fill="url(#bodyGrad)" stroke="#6366f1" stroke-width="0.8" stroke-opacity="0.25"/>
        <!-- 脚底灯 -->
        <rect x="63" y="137" width="10" height="2" rx="1" fill="#a855f7" opacity="0.5" filter="url(#glow)"/>
        <rect x="87" y="137" width="10" height="2" rx="1" fill="#6366f1" opacity="0.5" filter="url(#glow)"/>

        <!-- ===== 身体 ===== -->
        <rect x="52" y="86" width="56" height="42" rx="14" fill="url(#bodyGrad)"
              stroke="#6366f1" stroke-width="1" stroke-opacity="0.25"/>

        <!-- 能量核心（胸口 RGB 圆环） -->
        <circle cx="80" cy="104" r="10" fill="none" stroke="url(#rgbGrad)" stroke-width="2" filter="url(#glow-s)">
          <animateTransform attributeName="transform" type="rotate"
            values="0 80 104;360 80 104" dur="4s" repeatCount="indefinite"/>
        </circle>
        <circle cx="80" cy="104" r="5" fill="#0a0a18"/>
        <circle cx="80" cy="104" r="3" fill="#6366f1" opacity="0.8" filter="url(#glow)">
          <animate attributeName="r" values="3;4;3" dur="2s" repeatCount="indefinite"/>
          <animate attributeName="opacity" values="0.8;1;0.8" dur="2s" repeatCount="indefinite"/>
        </circle>

        <!-- 身体侧面灯带 -->
        <line x1="56" y1="93" x2="56" y2="120" stroke="#a855f7" stroke-width="1.5" stroke-linecap="round" opacity="0.3"/>
        <line x1="104" y1="93" x2="104" y2="120" stroke="#ec4899" stroke-width="1.5" stroke-linecap="round" opacity="0.3"/>

        <!-- ===== 手臂 ===== -->
        <g id="left-arm">
          <rect x="32" y="92" width="20" height="9" rx="4.5" fill="url(#bodyGrad)" stroke="#a855f7" stroke-width="0.8" stroke-opacity="0.3"/>
          <circle cx="34" cy="96.5" r="4" fill="#1e1e32" stroke="#a855f7" stroke-width="0.8" stroke-opacity="0.4"/>
          <circle cx="34" cy="96.5" r="1.5" fill="#a855f7" opacity="0.6" filter="url(#glow)"/>
        </g>
        <g id="right-arm">
          <rect x="108" y="92" width="20" height="9" rx="4.5" fill="url(#bodyGrad)" stroke="#ec4899" stroke-width="0.8" stroke-opacity="0.3"/>
          <circle cx="126" cy="96.5" r="4" fill="#1e1e32" stroke="#ec4899" stroke-width="0.8" stroke-opacity="0.4"/>
          <circle cx="126" cy="96.5" r="1.5" fill="#ec4899" opacity="0.6" filter="url(#glow)"/>
        </g>

        <!-- ===== 头部（游戏头盔） ===== -->
        <rect x="40" y="22" width="80" height="62" rx="22" fill="url(#headGrad)"
              stroke="#6366f1" stroke-width="1.2" stroke-opacity="0.3"/>

        <!-- 头盔顶部 RGB 灯条 -->
        <path d="M56 24 Q80 16 104 24" fill="none" stroke="url(#rgbGrad)" stroke-width="2.5"
              stroke-linecap="round" filter="url(#glow)"/>

        <!-- 头盔两侧通风口 -->
        <line x1="44" y1="42" x2="44" y2="48" stroke="#4a4a6a" stroke-width="1.5" stroke-linecap="round" opacity="0.4"/>
        <line x1="44" y1="52" x2="44" y2="58" stroke="#4a4a6a" stroke-width="1.5" stroke-linecap="round" opacity="0.4"/>
        <line x1="116" y1="42" x2="116" y2="48" stroke="#4a4a6a" stroke-width="1.5" stroke-linecap="round" opacity="0.4"/>
        <line x1="116" y1="52" x2="116" y2="58" stroke="#4a4a6a" stroke-width="1.5" stroke-linecap="round" opacity="0.4"/>

        <!-- ===== 耳机 ===== -->
        <!-- 头带 -->
        <path d="M38 50 Q38 18 80 16 Q122 18 122 50" fill="none" stroke="#2a2a3d" stroke-width="4" stroke-linecap="round"/>
        <path d="M38 50 Q38 18 80 16 Q122 18 122 50" fill="none" stroke="#6366f1" stroke-width="1" stroke-opacity="0.2"/>
        <!-- 左耳机 -->
        <rect x="28" y="42" width="14" height="20" rx="5" fill="#2a2a3d" stroke="#a855f7" stroke-width="1" stroke-opacity="0.4"/>
        <rect x="30" y="49" width="10" height="6" rx="2" fill="#a855f7" opacity="0.15"/>
        <!-- 右耳机 -->
        <rect x="118" y="42" width="14" height="20" rx="5" fill="#2a2a3d" stroke="#ec4899" stroke-width="1" stroke-opacity="0.4"/>
        <rect x="120" y="49" width="10" height="6" rx="2" fill="#ec4899" opacity="0.15"/>

        <!-- ===== 护目镜 ===== -->
        <rect x="50" y="36" width="60" height="30" rx="13" fill="url(#visorGrad)"
              stroke="#818cf8" stroke-width="1.2" stroke-opacity="0.35"/>
        <!-- 护目镜反光 -->
        <path d="M55 40 Q62 37 72 39" fill="none" stroke="white" stroke-width="1" opacity="0.06"/>

        <!-- ===== 眼睛 ===== -->
        <g class="eye" style="transform-origin: 67px 51px">
          <ellipse cx="67" cy="51" rx="8" ry="8" fill="#818cf8" filter="url(#glow-s)"/>
          <ellipse cx="67" cy="51" rx="4.5" ry="4.5" fill="#c7d2fe"/>
          <ellipse cx="65" cy="49" rx="2" ry="1.5" fill="white" opacity="0.6"/>
        </g>
        <g class="eye" style="transform-origin: 93px 51px">
          <ellipse cx="93" cy="51" rx="8" ry="8" fill="#818cf8" filter="url(#glow-s)"/>
          <ellipse cx="93" cy="51" rx="4.5" ry="4.5" fill="#c7d2fe"/>
          <ellipse cx="91" cy="49" rx="2" ry="1.5" fill="white" opacity="0.6"/>
        </g>

        <!-- 眼睛之间的鼻梁 -->
        <rect x="78" y="48" width="4" height="6" rx="2" fill="#818cf8" opacity="0.15"/>

        <!-- ===== 嘴巴（LED 微笑） ===== -->
        <path d="M72 69 Q80 74 88 69" fill="none" stroke="#6366f1" stroke-width="2" stroke-linecap="round" opacity="0.5" filter="url(#glow)">
          <animate attributeName="d" values="M72 69 Q80 74 88 69;M72 70 Q80 73 88 70;M72 69 Q80 74 88 69" dur="4s" repeatCount="indefinite"/>
        </path>

        <!-- ===== 天线（短，头盔上） ===== -->
        <line x1="80" y1="22" x2="80" y2="12" stroke="#3a3a5a" stroke-width="2" stroke-linecap="round"/>
        <circle id="antenna-light" cx="80" cy="10" r="3.5" fill="#6366f1" filter="url(#glow-s)">
          <animate attributeName="fill" values="#6366f1;#a855f7;#ec4899;#6366f1" dur="3s" repeatCount="indefinite"/>
          <animate attributeName="opacity" values="1;0.5;1" dur="1.5s" repeatCount="indefinite"/>
        </circle>
      </g>
    </svg>`;
  }
}
