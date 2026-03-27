import { useState } from "react";
import { Header } from "@/components/layout/header";
import { getConversationLogs } from "@/lib/mock-data";

type SkillFilter = "all" | "billing" | "maintenance" | "game" | "food" | "faq";

const skillLabels: Record<string, string> = {
  billing: "余额查询",
  maintenance: "故障报修",
  game: "游戏推荐",
  food: "在线点餐",
  faq: "场馆FAQ",
};

const skillColors: Record<string, string> = {
  billing: "bg-chart-1/10 text-chart-1",
  maintenance: "bg-destructive/10 text-destructive",
  game: "bg-tertiary/10 text-tertiary",
  food: "bg-secondary/10 text-secondary",
  faq: "bg-chart-5/10 text-chart-5",
};

const filters: { label: string; value: SkillFilter }[] = [
  { label: "全部", value: "all" },
  { label: "余额查询", value: "billing" },
  { label: "故障报修", value: "maintenance" },
  { label: "游戏推荐", value: "game" },
  { label: "在线点餐", value: "food" },
  { label: "场馆FAQ", value: "faq" },
];

export default function ConversationsPage() {
  const logs = getConversationLogs();
  const [filter, setFilter] = useState<SkillFilter>("all");

  const filtered = filter === "all" ? logs : logs.filter((l) => l.skill === filter);

  const totalSatisfied = logs.filter((l) => l.satisfied).length;
  const satisfactionRate = Math.round((totalSatisfied / logs.length) * 100);

  return (
    <div className="pb-8">
      <Header title="对话日志" subtitle="观音桥店 · AI 对话记录" />

      {/* Stats */}
      <div className="flex flex-wrap gap-5 px-8 mb-6">
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">今日对话</span>
          <p className="text-lg font-black text-on-surface">{logs.length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">满意率</span>
          <p className="text-lg font-black text-success">{satisfactionRate}%</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">平均消息数</span>
          <p className="text-lg font-black text-on-surface">
            {Math.round(logs.reduce((sum, l) => sum + l.messageCount, 0) / logs.length)}
          </p>
        </div>
      </div>

      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          {/* Skill Filter */}
          <div className="mb-5 flex flex-wrap gap-2">
            {filters.map((f) => (
              <button
                key={f.value}
                onClick={() => setFilter(f.value)}
                className={`rounded-lg px-4 py-1.5 text-xs font-bold transition-all ${
                  filter === f.value
                    ? "primary-gradient text-white shadow-lg shadow-[#6366F1]/20"
                    : "bg-surface-low text-on-surface-variant hover:bg-surface-high"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          {/* Conversation List */}
          <div className="space-y-3">
            {filtered.map((conv) => (
              <div
                key={conv.id}
                className="flex items-center gap-4 rounded-xl bg-surface-low/50 p-4 transition-all hover:bg-surface-low/80"
              >
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10">
                  <span className="material-symbols-outlined text-primary">smart_toy</span>
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-sm font-bold text-on-surface">{conv.seatNo}</span>
                    <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${skillColors[conv.skill]}`}>
                      {skillLabels[conv.skill]}
                    </span>
                    {conv.satisfied ? (
                      <span className="material-symbols-outlined text-[14px] text-success" style={{ fontVariationSettings: "'FILL' 1" }}>
                        sentiment_satisfied
                      </span>
                    ) : (
                      <span className="material-symbols-outlined text-[14px] text-destructive" style={{ fontVariationSettings: "'FILL' 1" }}>
                        sentiment_dissatisfied
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-on-surface-variant">{conv.summary}</p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-[10px] text-on-surface-variant/60">
                    {new Date(conv.createdAt).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}
                  </p>
                  <p className="text-[10px] text-on-surface-variant/40">{conv.messageCount} 条消息</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
