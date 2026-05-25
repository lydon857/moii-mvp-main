"use client";

import { useEffect, useState } from "react";
import { HeroCursorGlow } from "@/components/HeroCursorGlow";

/**
 * Hero entry stagger 工具 — 每个 stage 用 ms 控制出现时机。
 *
 *   stage  0 — chip
 *   stage  1 — headline
 *   stage  2 — description
 *   stage  3 — CTA buttons
 *   stage  4 — 数字栏
 *   stage  5 — chat mockup
 *
 * 同时 chatKey 8s 循环 + 1 重新挂载 chat mockup 让 msg-in 重放。
 */
function useEntryStage() {
  const [stage, setStage] = useState(-1);
  useEffect(() => {
    // 进页面后 200ms 启动，每 stage 间 150ms
    const timers = [200, 350, 500, 650, 800, 950].map((ms, i) =>
      setTimeout(() => setStage((s) => Math.max(s, i)), ms),
    );
    return () => timers.forEach(clearTimeout);
  }, []);
  return stage;
}

function useChatLoop(intervalMs = 8000) {
  const [chatKey, setChatKey] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setChatKey((k) => k + 1), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return chatKey;
}

function entryStyle(stage: number, threshold: number, offsetY = 16) {
  const visible = stage >= threshold;
  return {
    opacity: visible ? 1 : 0,
    transform: visible ? "translateY(0)" : `translateY(${offsetY}px)`,
    transition:
      "opacity 0.6s cubic-bezier(0.16, 1, 0.3, 1), transform 0.6s cubic-bezier(0.16, 1, 0.3, 1)",
  } as const;
}

export function Hero() {
  const stage = useEntryStage();
  const chatKey = useChatLoop(8000);

  return (
    <section className="relative z-10 pt-20 pb-24 overflow-hidden">
      {/* 腾讯游戏 KV 背景 (Delta Force) */}
      <div className="hero-bg-img" />
      {/* 次层 LoL 永恩 splash */}
      <div className="hero-bg-img-2" />
      {/* 鼠标跟随光晕 */}
      <HeroCursorGlow />

      {/* 装饰键盘 SVG，右上角 */}
      <svg
        className="gear-deco hidden lg:block"
        style={{ top: "80px", right: "-40px", width: "280px" }}
        viewBox="0 0 200 80"
        fill="none"
        stroke="currentColor"
        strokeWidth="0.8"
        aria-hidden="true"
      >
        <rect x="2" y="14" width="196" height="52" rx="4" />
        {Array.from({ length: 15 }).map((_, i) => (
          <rect
            key={`row1-${i}`}
            x={10 + i * 12}
            y="22"
            width="10"
            height="10"
            rx="1"
          />
        ))}
        {Array.from({ length: 14 }).map((_, i) => (
          <rect
            key={`row2-${i}`}
            x={14 + i * 12}
            y="34"
            width="10"
            height="10"
            rx="1"
          />
        ))}
        <rect x="40" y="46" width="120" height="10" rx="1" />
      </svg>

      <div className="max-w-page mx-auto px-6 relative">
        <div className="grid lg:grid-cols-[1.3fr_0.9fr] gap-12 items-center">
          {/* LEFT */}
          <div>
            <div className="chip mb-7" style={entryStyle(stage, 0)}>
              <span className="chip-dot" />
              AI 电竞搭子 · 24/7 在线
            </div>
            <h1
              className="h-display text-[44px] sm:text-[52px] lg:text-[54px] xl:text-[68px] mb-7 lg:whitespace-nowrap"
              style={entryStyle(stage, 1, 24)}
            >
              电竞馆里的 <span className="magic-text">AI 好队友</span>
            </h1>
            <p
              className="text-[19px] text-mute lead max-w-[580px] mb-10"
              style={entryStyle(stage, 2)}
            >
              查余额、报故障、点饮料、推游戏、问攻略、找队友 —— 一句话就能搞定。MOII
              是住在电竞馆里、懂你也懂游戏的 AI 伙伴。
            </p>
            <div
              className="flex flex-wrap gap-3 mb-14"
              style={entryStyle(stage, 3)}
            >
              <a href="#cta" className="btn-primary">
                打个招呼 <span>→</span>
              </a>
              <a href="#features" className="btn-ghost">
                <span className="mono text-xs">▶</span>
                看看能干啥
              </a>
            </div>
            <div
              className="grid grid-cols-3 gap-6 max-w-[520px]"
              style={entryStyle(stage, 4)}
            >
              <div>
                <div className="text-[32px] blue-text font-bold mono leading-none">
                  3<span className="text-base ml-1">家</span>
                </div>
                <div className="text-xs text-dim mt-2">alpha 试点电竞馆</div>
              </div>
              <div>
                <div className="text-[32px] violet-text font-bold mono leading-none">
                  5<span className="text-base ml-1">类</span>
                </div>
                <div className="text-xs text-dim mt-2">AI 能力</div>
              </div>
              <div>
                <div className="text-[32px] cyan-text font-bold mono leading-none">
                  24<span className="text-base ml-1">/7</span>
                </div>
                <div className="text-xs text-dim mt-2">永远在线</div>
              </div>
            </div>
          </div>

          {/* RIGHT: Chat mockup — chatKey 触发循环重放 */}
          <div className="relative" style={entryStyle(stage, 5, 24)}>
            <div className="glow-blob bg-[#4D8BFF] w-64 h-64 -top-10 -right-10" />
            <div className="glow-blob bg-[#8B5CF6] w-48 h-48 -bottom-10 -left-10" />

            {/* 浮动 chip - 余额 */}
            <div className="absolute -top-6 -right-2 z-20 float-y">
              <div
                className="card !rounded-full px-3.5 py-2 flex items-center gap-2"
                style={{ borderColor: "rgba(0, 229, 255, 0.35)" }}
              >
                <span className="mono text-xs text-[#00E5FF]">⚡</span>
                <span className="text-xs">余额已查到 ¥48.20</span>
              </div>
            </div>

            {/* 浮动 chip - 饮料 */}
            <div
              className="absolute top-1/2 -left-6 z-20 float-y"
              style={{ animationDelay: "-2s" }}
            >
              <div
                className="card !rounded-full px-3.5 py-2 flex items-center gap-2"
                style={{ borderColor: "rgba(139, 92, 246, 0.35)" }}
              >
                <span className="mono text-xs text-[#8B5CF6]">★</span>
                <span className="text-xs">饮料已下单</span>
              </div>
            </div>

            {/* Rank badge floating */}
            <div
              className="absolute -top-16 left-1/2 -translate-x-1/2 z-30 float-y"
              style={{ animationDelay: "-4s" }}
            >
              <div
                className="card px-3 py-2.5 flex items-center gap-2.5"
                style={{ borderColor: "rgba(255, 176, 32, 0.4)" }}
              >
                <div
                  className="w-7 h-7 rounded-lg flex items-center justify-center"
                  style={{
                    background: "linear-gradient(135deg, #FFB020, #FF6B35)",
                    boxShadow: "0 0 16px rgba(255, 176, 32, 0.5)",
                  }}
                >
                  <svg
                    className="w-4 h-4 text-black"
                    viewBox="0 0 24 24"
                    fill="currentColor"
                  >
                    <path d="M12 2l3 7h7l-5.5 4.5L18 21l-6-4-6 4 1.5-7.5L2 9h7z" />
                  </svg>
                </div>
                <div>
                  <div className="text-[11px] text-faint mono">
                    CURRENT RANK
                  </div>
                  <div className="text-xs font-bold gold-text">
                    峡谷之巅 · 287 LP
                  </div>
                </div>
              </div>
            </div>

            {/* Chat window — key 触发重新挂载，msg-in 动画从头播 */}
            <div className="chat-window p-5 relative" key={chatKey}>
              {/* Header */}
              <div className="flex items-center justify-between mb-5 pb-4 border-b border-white/[0.08]">
                <div className="flex items-center gap-3">
                  <div className="logo-mark !w-10 !h-10 !text-base">M</div>
                  <div>
                    <div className="font-bold text-sm flex items-center gap-2">
                      MOII
                      <span className="chip !py-0.5 !px-2 !text-[10px] !gap-1">
                        <span className="chip-dot !w-1.5 !h-1.5" />
                        在线
                      </span>
                    </div>
                    <div className="text-[11px] text-dim mt-0.5">
                      你的 AI 电竞搭子
                    </div>
                  </div>
                </div>
                <div className="text-dim">
                  <svg
                    className="w-4 h-4"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                  >
                    <circle cx="12" cy="12" r="1" />
                    <circle cx="19" cy="12" r="1" />
                    <circle cx="5" cy="12" r="1" />
                  </svg>
                </div>
              </div>

              {/* Messages */}
              <div className="space-y-3 mb-5">
                <div
                  className="msg-user msg-in"
                  style={{ animationDelay: "0.1s" }}
                >
                  我余额还有多少？
                </div>
                <div
                  className="msg-ai msg-in"
                  style={{ animationDelay: "0.4s" }}
                >
                  <div className="flex items-center gap-2 mb-1.5">
                    <div className="w-1.5 h-1.5 rounded-full bg-[#4D8BFF]" />
                    <div className="mono text-[10px] text-[#A5C2FF]">
                      查询账户
                    </div>
                  </div>
                  你好呀 12 号机的玩家 👋 账户余额{" "}
                  <span className="font-bold text-[#00E5FF]">¥48.20</span>
                  ，按当前费率还能上{" "}
                  <span className="font-bold">9 小时 38 分</span>。
                </div>
                <div
                  className="msg-user msg-in"
                  style={{ animationDelay: "0.9s" }}
                >
                  帮我点杯冰可乐
                </div>
                <div
                  className="msg-ai msg-in"
                  style={{ animationDelay: "1.3s" }}
                >
                  <div className="flex items-center gap-2 mb-2">
                    <div className="w-1.5 h-1.5 rounded-full bg-[#8B5CF6]" />
                    <div className="mono text-[10px] text-[#C8B0FF]">点单</div>
                  </div>
                  <div>已下单 ✨</div>
                  <div className="mt-2 p-2 rounded-lg bg-white/[0.04] border border-white/[0.06] flex items-center gap-2 text-xs">
                    <div className="w-8 h-8 rounded bg-gradient-to-br from-[#4D8BFF] to-[#8B5CF6]" />
                    <div className="flex-1">
                      <div className="font-bold">冰可乐 × 1</div>
                      <div className="text-dim text-[10px] mt-0.5">
                        ¥6 · 预计 3 分钟送达
                      </div>
                    </div>
                    <div className="text-[#00E5FF] mono text-[10px]">
                      已支付
                    </div>
                  </div>
                </div>
                <div
                  className="msg-user msg-in"
                  style={{ animationDelay: "2s" }}
                >
                  CS2 这把推荐什么阵容？
                </div>
                <div
                  className="msg-ai msg-in"
                  style={{ animationDelay: "2.4s" }}
                >
                  <div className="flex items-center gap-2 mb-1.5">
                    <div className="w-1.5 h-1.5 rounded-full bg-[#00E5FF]" />
                    <div className="mono text-[10px] text-[#95F0FF]">
                      游戏攻略
                    </div>
                  </div>
                  AI 知识库 + 当前赛季 meta：
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="px-2 py-0.5 rounded bg-white/[0.06] border border-white/[0.08]">
                      AK 突破手
                    </span>
                    <span className="px-2 py-0.5 rounded bg-white/[0.06] border border-white/[0.08]">
                      AWP
                    </span>
                    <span className="px-2 py-0.5 rounded bg-white/[0.06] border border-white/[0.08]">
                      闪光手
                    </span>
                  </div>
                </div>
              </div>

              {/* Input */}
              <div className="flex items-center gap-2 p-2 rounded-xl bg-white/[0.04] border border-white/[0.08]">
                <div className="flex-1 px-2 text-sm text-faint">
                  问点啥？比如 &quot;查余额&quot;
                  <span className="blink">|</span>
                </div>
                <button className="w-8 h-8 rounded-lg bg-gradient-to-br from-[#4D8BFF] to-[#8B5CF6] flex items-center justify-center">
                  <svg
                    className="w-4 h-4 text-white"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.5"
                  >
                    <line x1="22" y1="2" x2="11" y2="13" />
                    <polygon points="22 2 15 22 11 13 2 9 22 2" />
                  </svg>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
