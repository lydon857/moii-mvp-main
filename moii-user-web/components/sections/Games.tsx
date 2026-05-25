"use client";

import { useRef, type CSSProperties } from "react";

type Game = {
  name: string;
  publisher: string;
  rank: string;
  rankClass: string;
  bgUrl: string;
  bgPosition?: string;
  tags: { color: string; label: string }[];
};

const GAMES: Game[] = [
  {
    name: "英雄联盟",
    publisher: "RIOT GAMES",
    rank: "峡谷之巅",
    rankClass: "rank-badge",
    bgUrl: "https://game.gtimg.cn/images/lol/act/img/skin/big222000.jpg",
    bgPosition: "30% center",
    tags: [
      { color: "#4D8BFF", label: "全英雄数据" },
      { color: "#4D8BFF", label: "BP 推荐" },
      { color: "#4D8BFF", label: "对线技巧" },
    ],
  },
  {
    name: "CS 2",
    publisher: "VALVE",
    rank: "全球精英",
    rankClass: "rank-badge rank-badge-red",
    bgUrl:
      "https://game.gtimg.cn/images/dfm/cp/a20260120ma1season/bg7.jpg",
    bgPosition: "60% center",
    tags: [
      { color: "#FF6B35", label: "武器配置" },
      { color: "#FF6B35", label: "地图战术" },
      { color: "#FF6B35", label: "Pro 数据" },
    ],
  },
  {
    name: "王者荣耀",
    publisher: "TENCENT",
    rank: "最强王者",
    rankClass: "rank-badge rank-badge-violet",
    bgUrl: "https://game.gtimg.cn/images/lol/act/img/skin/big103000.jpg",
    bgPosition: "40% center",
    tags: [
      { color: "#B794FF", label: "英雄推荐" },
      { color: "#B794FF", label: "出装攻略" },
      { color: "#B794FF", label: "实时段位" },
    ],
  },
  {
    name: "无畏契约",
    publisher: "RIOT · 腾讯代理",
    rank: "不朽 III",
    rankClass: "rank-badge rank-badge-red",
    bgUrl: "https://game.gtimg.cn/images/val/ag_w/main/kv.jpg",
    bgPosition: "center 35%",
    tags: [
      { color: "#FF3B5C", label: "Agent 选择" },
      { color: "#FF3B5C", label: "投掷物点位" },
      { color: "#FF3B5C", label: "经济管理" },
    ],
  },
  {
    name: "三角洲行动",
    publisher: "TENCENT · TIMI J3",
    rank: "玛厄斯 S1",
    rankClass: "rank-badge rank-badge-cyan",
    bgUrl:
      "https://game.gtimg.cn/images/dfm/cp/a20260120ma1season/bg1_1.jpg",
    bgPosition: "center 30%",
    tags: [
      { color: "#00E5FF", label: "干员选择" },
      { color: "#00E5FF", label: "大战场战术" },
      { color: "#00E5FF", label: "烽火地带打法" },
    ],
  },
  {
    name: "DOTA 2",
    publisher: "VALVE",
    rank: "万古流芳",
    rankClass: "rank-badge",
    bgUrl: "https://game.gtimg.cn/images/lol/act/img/skin/big145000.jpg",
    bgPosition: "center",
    tags: [
      { color: "#FFB020", label: "英雄克制" },
      { color: "#FFB020", label: "物品出装" },
      { color: "#FFB020", label: "当前 meta" },
    ],
  },
];

/**
 * 3D tilt game card — 鼠标位置决定 rotateX/Y，鼠标离开归零。
 * 还在 card 表面 follow 一个高光圆点（增强 3D 感）。
 */
function TiltCard({ game }: { game: Game }) {
  const cardRef = useRef<HTMLDivElement>(null);
  const glareRef = useRef<HTMLDivElement>(null);

  function handleMove(e: React.MouseEvent<HTMLDivElement>) {
    const card = cardRef.current;
    const glare = glareRef.current;
    if (!card) return;
    const rect = card.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width; // 0..1
    const py = (e.clientY - rect.top) / rect.height;
    // tilt 角度：中心 0、边缘 ±8 度
    const rx = (0.5 - py) * 14;
    const ry = (px - 0.5) * 14;
    card.style.transform = `perspective(900px) rotateX(${rx}deg) rotateY(${ry}deg) translateY(-6px)`;
    if (glare) {
      glare.style.opacity = "1";
      glare.style.transform = `translate3d(${px * 100}%, ${py * 100}%, 0) translate(-50%, -50%)`;
    }
  }

  function handleLeave() {
    const card = cardRef.current;
    const glare = glareRef.current;
    if (card) card.style.transform = "";
    if (glare) glare.style.opacity = "0";
  }

  const glareStyle: CSSProperties = {
    position: "absolute",
    top: 0,
    left: 0,
    width: "60%",
    height: "60%",
    borderRadius: "50%",
    background:
      "radial-gradient(circle, rgba(255,255,255,0.18) 0%, rgba(255,255,255,0.04) 40%, transparent 70%)",
    pointerEvents: "none",
    opacity: 0,
    transition: "opacity 0.2s ease",
    mixBlendMode: "screen",
    zIndex: 4,
  };

  return (
    <div
      ref={cardRef}
      className="game-card"
      onMouseMove={handleMove}
      onMouseLeave={handleLeave}
      style={{
        transition: "transform 0.25s cubic-bezier(0.16, 1, 0.3, 1)",
        transformStyle: "preserve-3d",
      }}
    >
      <div
        className="game-card-bg"
        style={{
          backgroundImage: `url('${game.bgUrl}')`,
          backgroundPosition: game.bgPosition || "center",
        }}
      />
      <div className="game-card-overlay" />
      <div ref={glareRef} style={glareStyle} />
      <div className="game-card-content">
        <div className="flex items-start justify-between">
          <div className="text-[10px] mono text-faint tracking-wider">
            {game.publisher}
          </div>
          <div className={game.rankClass}>{game.rank}</div>
        </div>
        <div>
          <h3 className="text-2xl font-bold mb-2">{game.name}</h3>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-dim">
            {game.tags.map((t) => (
              <span key={t.label} className="flex items-center gap-1">
                <span
                  className="w-1 h-1 rounded-full"
                  style={{ backgroundColor: t.color }}
                />
                {t.label}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function Games() {
  return (
    <section id="games" className="relative z-10 py-32">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-20">
          <div className="chip chip-gold mb-6">
            <span className="chip-dot" />
            游戏宇宙
          </div>
          <h2 className="h-display text-[44px] md:text-[56px] mb-6 max-w-4xl mx-auto">
            懂游戏的 AI，
            <span className="magic-text">才是好搭子</span>
          </h2>
          <p className="text-mute max-w-2xl mx-auto text-[17px] lead">
            MOII 接入主流电竞游戏的实时数据 + 战术知识库，比百度快、比贴吧准。
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {GAMES.map((g) => (
            <TiltCard key={g.name} game={g} />
          ))}
        </div>

        <div className="text-center mt-12">
          <div className="text-xs text-faint mono">
            {"// 更多游戏持续接入中 · 想要 MOII 支持你常玩的游戏？告诉我们"}
          </div>
        </div>
      </div>
    </section>
  );
}
