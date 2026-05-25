"use client";

import { useEffect, useRef, useState } from "react";

const SKILLS = [
  { icon: "💰", name: "查余额", desc: "实时账户 + 时长" },
  { icon: "🍔", name: "点餐", desc: "送餐到机位" },
  { icon: "🎮", name: "游戏推荐", desc: "结合战绩 + 偏好" },
  { icon: "📚", name: "问攻略", desc: "知识库 + LightRAG" },
  { icon: "🧠", name: "记得你", desc: "长期记忆" },
  { icon: "💡", name: "主动建议", desc: "久坐 / 余额低自动提醒" },
  { icon: "🎭", name: "同问异答", desc: "不同人不同回答" },
  { icon: "🔁", name: "学你的口味", desc: "「我不爱吃辣」下次避开" },
  { icon: "🎁", name: "充值提醒", desc: "余额低自动提醒" },
  { icon: "💬", name: "闲聊兜底", desc: "心情差也能聊聊" },
];

export function Skills() {
  const ref = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setVisible(true);
            io.unobserve(entry.target);
          }
        }
      },
      { threshold: 0.15, rootMargin: "0px 0px -50px 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <section id="skills" className="relative z-10 py-32">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-20">
          <div className="chip chip-cyan mb-6">
            <span className="chip-dot" />
            技能矩阵
          </div>
          <h2 className="h-display text-[44px] md:text-[56px] mb-6 max-w-4xl mx-auto">
            十种技能，<span className="cyan-text">一个 MOII</span>
          </h2>
          <p className="text-mute max-w-2xl mx-auto text-[17px] lead">
            每一项都是真正能落地的能力，不是 PPT 展示。
          </p>
        </div>

        <div
          ref={ref}
          className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4"
        >
          {SKILLS.map((s, i) => (
            <div
              className="skill-card"
              key={s.name}
              style={{
                opacity: visible ? 1 : 0,
                transform: visible
                  ? "translateY(0) scale(1)"
                  : "translateY(20px) scale(0.95)",
                transition: `opacity 0.55s cubic-bezier(0.16, 1, 0.3, 1) ${
                  i * 60
                }ms, transform 0.55s cubic-bezier(0.16, 1, 0.3, 1) ${i * 60}ms`,
              }}
            >
              <div className="text-2xl mb-2.5">{s.icon}</div>
              <div className="font-bold text-sm mb-1.5">{s.name}</div>
              <div className="text-[11px] text-dim leading-snug">{s.desc}</div>
            </div>
          ))}
        </div>

        <div className="text-center mt-12">
          <div className="text-xs text-faint mono">
            {"// 更多技能持续上线中 · 你想要什么 MOII 能干？"}
          </div>
        </div>
      </div>
    </section>
  );
}
