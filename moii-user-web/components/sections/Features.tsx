"use client";

import { useRef, type CSSProperties } from "react";

type Feature = {
  icon: string;
  iconColor: "blue" | "violet" | "cyan" | "gold";
  chipLabel: string;
  chipClass: string;
  title: string;
  desc: string;
};

const FEATURES: Feature[] = [
  {
    icon: "¥",
    iconColor: "blue",
    chipLabel: "一句话搞定",
    chipClass: "chip",
    title: "查余额、查时长、查充值",
    desc: "不用喊店员、不用回吧台。问 MOII 一句“我还能上多久”，立刻知道账户余额、剩余时长、最近一笔充值记录。",
  },
  {
    icon: "∞",
    iconColor: "violet",
    chipLabel: "长期记忆",
    chipClass: "chip chip-violet",
    title: "记得你说过的每一句",
    desc: "你说过“不爱吃辣”，下次推荐避开；你常玩 LOL，问“今晚玩什么”就懂。MOII 不是每次重头开始 —— 是真的越用越懂你。",
  },
  {
    icon: "★",
    iconColor: "cyan",
    chipLabel: "送到机位",
    chipClass: "chip chip-cyan",
    title: "点餐、点饮料、点零食",
    desc: "想吃想喝直接说。MOII 帮你下单、扣款、通知吧台送到机位，全程不用离开座位、不用打断游戏。",
  },
  {
    icon: "◆",
    iconColor: "gold",
    chipLabel: "真懂游戏",
    chipClass: "chip chip-gold",
    title: "问攻略、问 BP、问 meta",
    desc: "这把该选谁、克制什么阵容、当前版本强势位 —— MOII 接入了大模型 + 实时游戏数据，比身边那个云玩家朋友靠谱多了。",
  },
];

const ICON_STYLES: Record<
  Feature["iconColor"],
  { bg: string; border: string; textClass: string; spotColor: string }
> = {
  blue: {
    bg: "linear-gradient(135deg, rgba(77, 139, 255, 0.2), rgba(77, 139, 255, 0.05))",
    border: "rgba(77, 139, 255, 0.3)",
    textClass: "blue-text",
    spotColor: "rgba(77, 139, 255, 0.18)",
  },
  violet: {
    bg: "linear-gradient(135deg, rgba(139, 92, 246, 0.2), rgba(139, 92, 246, 0.05))",
    border: "rgba(139, 92, 246, 0.3)",
    textClass: "violet-text",
    spotColor: "rgba(139, 92, 246, 0.18)",
  },
  cyan: {
    bg: "linear-gradient(135deg, rgba(0, 229, 255, 0.2), rgba(0, 229, 255, 0.05))",
    border: "rgba(0, 229, 255, 0.3)",
    textClass: "cyan-text",
    spotColor: "rgba(0, 229, 255, 0.18)",
  },
  gold: {
    bg: "linear-gradient(135deg, rgba(255, 176, 32, 0.2), rgba(255, 176, 32, 0.05))",
    border: "rgba(255, 176, 32, 0.3)",
    textClass: "",
    spotColor: "rgba(255, 176, 32, 0.18)",
  },
};

/**
 * Feature card 鼠标 spotlight hover — 跟随鼠标的柔光圆点贴在卡面上。
 * 不做 3D tilt（feature 内容多易眩晕），只做 spotlight。
 */
function SpotlightCard({ feature }: { feature: Feature }) {
  const cardRef = useRef<HTMLDivElement>(null);
  const spotRef = useRef<HTMLDivElement>(null);
  const s = ICON_STYLES[feature.iconColor];

  function handleMove(e: React.MouseEvent<HTMLDivElement>) {
    const card = cardRef.current;
    const spot = spotRef.current;
    if (!card || !spot) return;
    const rect = card.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    spot.style.opacity = "1";
    spot.style.transform = `translate3d(${x - 150}px, ${y - 150}px, 0)`;
  }

  function handleLeave() {
    const spot = spotRef.current;
    if (spot) spot.style.opacity = "0";
  }

  const spotStyle: CSSProperties = {
    position: "absolute",
    top: 0,
    left: 0,
    width: "300px",
    height: "300px",
    borderRadius: "50%",
    background: `radial-gradient(circle, ${s.spotColor} 0%, transparent 70%)`,
    pointerEvents: "none",
    opacity: 0,
    transition: "opacity 0.25s ease",
    filter: "blur(20px)",
    zIndex: 0,
    willChange: "transform, opacity",
  };

  return (
    <div
      ref={cardRef}
      className="card p-10"
      onMouseMove={handleMove}
      onMouseLeave={handleLeave}
    >
      <div ref={spotRef} style={spotStyle} />
      <div className="relative z-10">
        <div className="flex items-center gap-3 mb-6">
          <div
            className="w-12 h-12 rounded-xl flex items-center justify-center text-2xl"
            style={{ background: s.bg, border: `1px solid ${s.border}` }}
          >
            {feature.iconColor === "gold" ? (
              <span style={{ color: "#FFB020" }} className="font-bold">
                {feature.icon}
              </span>
            ) : (
              <span className={`${s.textClass} font-bold`}>{feature.icon}</span>
            )}
          </div>
          <div className={feature.chipClass}>
            <span className="chip-dot" />
            {feature.chipLabel}
          </div>
        </div>
        <h3 className="text-2xl font-bold mb-4 leading-tight">
          {feature.title}
        </h3>
        <p className="text-mute text-[15px] lead">{feature.desc}</p>
      </div>
    </div>
  );
}

export function Features() {
  return (
    <section id="features" className="relative z-10 py-32">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-20">
          <div className="chip mb-6">
            <span className="chip-dot" />
            MOII 能干什么
          </div>
          <h2 className="h-display text-[44px] md:text-[60px] mb-6 max-w-4xl mx-auto">
            住在电竞馆里的 <span className="magic-text">AI 万能搭子</span>
          </h2>
          <p className="text-mute max-w-2xl mx-auto text-[17px] lead">
            以前找服务员要喊半天，找队友要靠运气，问攻略要等百度。现在一句话就够了。
          </p>
        </div>

        <div className="grid lg:grid-cols-2 gap-6">
          {FEATURES.map((f) => (
            <SpotlightCard key={f.title} feature={f} />
          ))}
        </div>
      </div>
    </section>
  );
}
