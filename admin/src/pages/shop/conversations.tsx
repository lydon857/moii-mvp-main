import { useState } from "react";
import { Header } from "@/components/layout/header";
import { useApi } from "@/hooks/use-api";
import { getUserMemory } from "@/lib/api";

type SkillFilter = "all" | "game_play" | "order" | "query" | "complaint" | "chat";

const skillLabels: Record<string, string> = {
  game_play: "游戏",
  order: "点餐",
  query: "查询",
  complaint: "投诉",
  chat: "闲聊",
};

const skillColors: Record<string, string> = {
  game_play: "bg-tertiary/10 text-tertiary",
  order: "bg-secondary/10 text-secondary",
  query: "bg-chart-1/10 text-chart-1",
  complaint: "bg-destructive/10 text-destructive",
  chat: "bg-chart-5/10 text-chart-5",
};

const filters: { label: string; value: SkillFilter }[] = [
  { label: "全部", value: "all" },
  { label: "游戏", value: "game_play" },
  { label: "点餐", value: "order" },
  { label: "查询", value: "query" },
  { label: "投诉", value: "complaint" },
  { label: "闲聊", value: "chat" },
];

const SAMPLE_USERS = ["USER001", "USER002", "USER003", "USER004", "USER005"];

export default function ConversationsPage() {
  const [filter, setFilter] = useState<SkillFilter>("all");

  // 从 memory API 获取多个用户的对话记录
  const memoryData = useApi(async () => {
    const results = await Promise.allSettled(
      SAMPLE_USERS.map((uid) => getUserMemory(uid, 7, 20))
    );

    const actions: any[] = [];
    const summaries: any[] = [];

    results.forEach((r) => {
      if (r.status !== "fulfilled") return;
      const data = r.value;
      if (data.recent_actions) {
        data.recent_actions.forEach((a: any) => {
          actions.push({ ...a, user_id: data.user_id, nickname: data.profile?.nickname });
        });
      }
      if (data.conversation_summaries) {
        data.conversation_summaries.forEach((s: any) => {
          summaries.push({ ...s, user_id: data.user_id, nickname: data.profile?.nickname });
        });
      }
    });

    // 按时间排序
    actions.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
    summaries.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());

    return { actions, summaries };
  });

  const actions = memoryData.data?.actions ?? [];
  const summaries = memoryData.data?.summaries ?? [];
  const filtered = filter === "all" ? actions : actions.filter((a) => a.action_type === filter);

  return (
    <div className="pb-8">
      <Header title="对话日志" subtitle="观音桥店 · 用户行为与对话记录" />

      {/* Stats */}
      <div className="flex flex-wrap gap-5 px-8 mb-6">
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">行为记录</span>
          <p className="text-lg font-black text-on-surface">{memoryData.loading ? "..." : actions.length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">对话摘要</span>
          <p className="text-lg font-black text-success">{memoryData.loading ? "..." : summaries.length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">活跃用户</span>
          <p className="text-lg font-black text-primary">
            {memoryData.loading ? "..." : new Set(actions.map((a) => a.user_id)).size}
          </p>
        </div>
      </div>

      {memoryData.error && (
        <div className="mx-8 mb-4 rounded-lg bg-destructive/10 px-4 py-2 text-xs text-destructive">
          数据加载失败: {memoryData.error}
        </div>
      )}

      <div className="px-8 space-y-8">
        {/* 行为记录 */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">用户行为记录</h3>

          {/* Filter */}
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

          {memoryData.loading ? (
            <div className="flex h-40 items-center justify-center text-sm text-on-surface-variant/40">加载中...</div>
          ) : filtered.length === 0 ? (
            <div className="flex h-40 items-center justify-center text-sm text-on-surface-variant/40">暂无记录</div>
          ) : (
            <div className="space-y-3">
              {filtered.map((action, i) => (
                <div
                  key={i}
                  className="flex items-center gap-4 rounded-xl bg-surface-low/50 p-4 transition-all hover:bg-surface-low/80"
                >
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10">
                    <span className="material-symbols-outlined text-primary">smart_toy</span>
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 mb-1">
                      <span className="text-sm font-bold text-on-surface">
                        {action.nickname || action.user_id}
                      </span>
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        skillColors[action.action_type] || "bg-surface-low text-on-surface-variant"
                      }`}>
                        {skillLabels[action.action_type] || action.action_type}
                      </span>
                    </div>
                    <p className="text-xs text-on-surface-variant">
                      {action.text_content || JSON.stringify(action.content)}
                    </p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-[10px] text-on-surface-variant/60">
                      {new Date(action.created_at).toLocaleString("zh-CN", {
                        month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
                      })}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* 对话摘要 */}
        {summaries.length > 0 && (
          <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
            <h3 className="mb-4 text-sm font-bold text-on-surface">对话摘要</h3>
            <div className="space-y-3">
              {summaries.map((s, i) => (
                <div key={i} className="rounded-xl bg-surface-low/50 p-4">
                  <div className="flex items-center gap-2 mb-2">
                    <span className="text-sm font-bold text-on-surface">{s.nickname || s.user_id}</span>
                    {s.key_topics?.map((topic: string) => (
                      <span key={topic} className="rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-bold text-primary">
                        {topic}
                      </span>
                    ))}
                  </div>
                  <p className="text-xs text-on-surface-variant">{s.summary}</p>
                  <p className="mt-2 text-[10px] text-on-surface-variant/60">
                    {new Date(s.created_at).toLocaleString("zh-CN")}
                  </p>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
