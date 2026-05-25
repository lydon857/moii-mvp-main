const GAMES = [
  "英雄联盟",
  "CS 2",
  "王者荣耀",
  "无畏契约",
  "三角洲行动",
  "DOTA 2",
  "永劫无间",
  "绝地求生",
];

export function TrustBar() {
  // marquee 需要重复一次让滚动连续
  const items = [...GAMES, ...GAMES];

  return (
    <section className="relative z-10 py-12 border-y border-white/[0.06]">
      <div className="max-w-page mx-auto px-6 mb-7">
        <div className="text-center text-xs text-faint uppercase tracking-[0.2em] mono">
          {"// AI 攻略已覆盖热门电竞游戏"}
        </div>
      </div>
      <div className="marquee">
        <div className="marquee-track">
          {items.map((g, i) => (
            <div className="marquee-item" key={`${g}-${i}`}>
              <div className="dot" />
              <div className="name">{g}</div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
