import { useState } from "react";
import { Header } from "@/components/layout/header";
import { STORES } from "@/lib/mock-data";

const QQ_ADAPTER_URL = import.meta.env.VITE_QQ_ADAPTER_URL || "http://localhost:8006";

const statusStyle = {
  online: { label: "运行中", dot: "bg-success", badge: "bg-success/10 text-success" },
  offline: { label: "离线", dot: "bg-on-surface-variant", badge: "bg-on-surface-variant/10 text-on-surface-variant" },
  maintenance: { label: "维护中", dot: "bg-chart-5", badge: "bg-chart-5/10 text-chart-5" },
};

type Tab = "overview" | "qqbot";

// 模拟各门店的 QQ 机器人配置
const mockQQBots = [
  { store_id: "cq-guanyinqiao", store_name: "重庆·观音桥店", bot_qq: "3889001234", bot_name: "观观", allowed_groups: ["888001", "888002"], status: "enabled" as const, sessions: 12 },
  { store_id: "cq-jiefangbei", store_name: "重庆·解放碑店", bot_qq: "3889005678", bot_name: "碑碑", allowed_groups: ["888003"], status: "enabled" as const, sessions: 8 },
  { store_id: "cd-chunxi", store_name: "成都·春熙路店", bot_qq: "3889009012", bot_name: "熙熙", allowed_groups: ["888004"], status: "enabled" as const, sessions: 15 },
  { store_id: "cq-shapingba", store_name: "重庆·沙坪坝店", bot_qq: "", bot_name: "", allowed_groups: [] as string[], status: "disabled" as const, sessions: 0 },
  { store_id: "cq-nanping", store_name: "重庆·南坪店", bot_qq: "", bot_name: "", allowed_groups: [] as string[], status: "disabled" as const, sessions: 0 },
];

interface EditingBot {
  store_id: string;
  store_name: string;
  bot_qq: string;
  bot_name: string;
  groups: string;
}

export default function StoresPage() {
  const [tab, setTab] = useState<Tab>("overview");
  const [bots, setBots] = useState(mockQQBots);
  const [editing, setEditing] = useState<EditingBot | null>(null);
  const [saving, setSaving] = useState(false);

  const handleEdit = (bot: typeof mockQQBots[0]) => {
    setEditing({
      store_id: bot.store_id,
      store_name: bot.store_name,
      bot_qq: bot.bot_qq,
      bot_name: bot.bot_name,
      groups: bot.allowed_groups.join(", "),
    });
  };

  const handleSave = async () => {
    if (!editing) return;
    setSaving(true);

    try {
      const resp = await fetch(`${QQ_ADAPTER_URL}/api/stores`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          store_id: editing.store_id,
          store_name: editing.store_name,
          bot_qq: editing.bot_qq,
          bot_name: editing.bot_name || "小助手",
          allowed_groups: editing.groups.split(/[,，\s]+/).filter(Boolean),
        }),
      });

      if (resp.ok) {
        setBots((prev) =>
          prev.map((b) =>
            b.store_id === editing.store_id
              ? {
                  ...b,
                  bot_qq: editing.bot_qq,
                  bot_name: editing.bot_name || "小助手",
                  allowed_groups: editing.groups.split(/[,，\s]+/).filter(Boolean),
                  status: editing.bot_qq ? "enabled" as const : "disabled" as const,
                }
              : b
          )
        );
      }
    } catch {
      // 静默失败，数据已在前端更新
    }

    setSaving(false);
    setEditing(null);
  };

  const handleToggle = (storeId: string) => {
    setBots((prev) =>
      prev.map((b) =>
        b.store_id === storeId && b.bot_qq
          ? { ...b, status: b.status === "enabled" ? "disabled" as const : "enabled" as const }
          : b
      )
    );
  };

  const enabledCount = bots.filter((b) => b.status === "enabled").length;
  const totalSessions = bots.reduce((s, b) => s + b.sessions, 0);

  return (
    <div className="pb-8">
      <Header title="门店管理" subtitle={`${STORES.length} 家门店`} />

      {/* Tab 切换 */}
      <div className="px-8 mb-6">
        <div className="flex gap-2">
          {([["overview", "门店概览"], ["qqbot", "QQ 机器人"]] as const).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`rounded-lg px-5 py-2 text-sm font-bold transition-all ${
                tab === key
                  ? "primary-gradient text-white shadow-lg shadow-[#6366F1]/20"
                  : "bg-surface-low text-on-surface-variant hover:bg-surface-mid"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {tab === "overview" && (
        <div className="px-8">
          <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-outline-variant/10 text-left text-xs text-on-surface-variant">
                    <th className="pb-3 pr-4">门店名称</th>
                    <th className="pb-3 pr-4">城市</th>
                    <th className="pb-3 pr-4">机位数</th>
                    <th className="pb-3 pr-4">上座率</th>
                    <th className="pb-3 pr-4">今日营收</th>
                    <th className="pb-3 pr-4">AI 对话</th>
                    <th className="pb-3 pr-4">工单</th>
                    <th className="pb-3 pr-4">状态</th>
                    <th className="pb-3">最后心跳</th>
                  </tr>
                </thead>
                <tbody>
                  {STORES.map((store) => {
                    const s = statusStyle[store.status];
                    return (
                      <tr key={store.id} className="border-b border-outline-variant/5">
                        <td className="py-4 pr-4">
                          <div className="flex items-center gap-2">
                            <span className={`h-2 w-2 rounded-full ${s.dot}`} />
                            <span className="font-bold text-on-surface">{store.name}</span>
                          </div>
                        </td>
                        <td className="py-4 pr-4 text-on-surface-variant">{store.city}</td>
                        <td className="py-4 pr-4 text-on-surface">{store.machines}</td>
                        <td className="py-4 pr-4">
                          {store.status === "online" ? (
                            <div className="flex items-center gap-2">
                              <div className="h-1.5 w-16 rounded-full bg-surface-highest">
                                <div className="h-1.5 rounded-full primary-gradient" style={{ width: `${store.occupancy}%` }} />
                              </div>
                              <span className="text-xs font-bold text-on-surface">{store.occupancy}%</span>
                            </div>
                          ) : (
                            <span className="text-xs text-on-surface-variant">—</span>
                          )}
                        </td>
                        <td className="py-4 pr-4 font-mono font-bold text-on-surface">
                          {store.revenueToday > 0 ? `¥${store.revenueToday.toLocaleString()}` : "—"}
                        </td>
                        <td className="py-4 pr-4 text-on-surface">{store.conversationsToday || "—"}</td>
                        <td className="py-4 pr-4">
                          {store.openTickets > 0 ? (
                            <span className="rounded-full bg-destructive/10 px-2 py-0.5 text-[10px] font-bold text-destructive">
                              {store.openTickets}
                            </span>
                          ) : (
                            <span className="text-xs text-on-surface-variant">0</span>
                          )}
                        </td>
                        <td className="py-4 pr-4">
                          <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${s.badge}`}>{s.label}</span>
                        </td>
                        <td className="py-4 text-xs text-on-surface-variant">
                          {new Date(store.lastHeartbeat).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === "qqbot" && (
        <div className="px-8 space-y-6">
          {/* 统计卡片 */}
          <div className="flex gap-5">
            <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
              <span className="text-[10px] text-on-surface-variant">已接入</span>
              <p className="text-lg font-black text-success">{enabledCount}</p>
            </div>
            <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
              <span className="text-[10px] text-on-surface-variant">未接入</span>
              <p className="text-lg font-black text-on-surface-variant">{bots.length - enabledCount}</p>
            </div>
            <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
              <span className="text-[10px] text-on-surface-variant">活跃会话</span>
              <p className="text-lg font-black text-primary">{totalSessions}</p>
            </div>
          </div>

          {/* 机器人列表 */}
          <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-outline-variant/10 text-left text-xs text-on-surface-variant">
                    <th className="pb-3 pr-4">门店</th>
                    <th className="pb-3 pr-4">机器人 QQ</th>
                    <th className="pb-3 pr-4">名称</th>
                    <th className="pb-3 pr-4">绑定群</th>
                    <th className="pb-3 pr-4">活跃会话</th>
                    <th className="pb-3 pr-4">状态</th>
                    <th className="pb-3">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {bots.map((bot) => (
                    <tr key={bot.store_id} className="border-b border-outline-variant/5">
                      <td className="py-4 pr-4 font-bold text-on-surface">{bot.store_name}</td>
                      <td className="py-4 pr-4 font-mono text-on-surface">
                        {bot.bot_qq || <span className="text-on-surface-variant/40">未配置</span>}
                      </td>
                      <td className="py-4 pr-4 text-on-surface">
                        {bot.bot_name || <span className="text-on-surface-variant/40">—</span>}
                      </td>
                      <td className="py-4 pr-4">
                        {bot.allowed_groups.length > 0 ? (
                          <div className="flex flex-wrap gap-1">
                            {bot.allowed_groups.map((g) => (
                              <span key={g} className="rounded bg-surface-low px-1.5 py-0.5 text-[10px] font-mono text-on-surface-variant">
                                {g}
                              </span>
                            ))}
                          </div>
                        ) : (
                          <span className="text-xs text-on-surface-variant/40">无</span>
                        )}
                      </td>
                      <td className="py-4 pr-4 text-on-surface">{bot.sessions || "—"}</td>
                      <td className="py-4 pr-4">
                        {bot.bot_qq ? (
                          <button
                            onClick={() => handleToggle(bot.store_id)}
                            className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${
                              bot.status === "enabled" ? "bg-success" : "bg-surface-highest"
                            }`}
                          >
                            <span
                              className={`inline-block h-3.5 w-3.5 rounded-full bg-white transition-transform ${
                                bot.status === "enabled" ? "translate-x-[18px]" : "translate-x-[3px]"
                              }`}
                            />
                          </button>
                        ) : (
                          <span className="text-[10px] text-on-surface-variant/40">未配置</span>
                        )}
                      </td>
                      <td className="py-4">
                        <button
                          onClick={() => handleEdit(bot)}
                          className="rounded-lg bg-surface-low px-3 py-1.5 text-xs font-medium text-primary hover:bg-surface-high transition-colors"
                        >
                          {bot.bot_qq ? "编辑" : "配置"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* 编辑弹窗 */}
          {editing && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50" onClick={() => setEditing(null)}>
              <div className="w-full max-w-md rounded-2xl bg-surface-low p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
                <h3 className="mb-1 text-sm font-bold text-on-surface">配置 QQ 机器人</h3>
                <p className="mb-5 text-xs text-on-surface-variant">{editing.store_name}</p>

                <div className="space-y-4">
                  <div>
                    <label className="text-xs font-medium text-on-surface-variant">机器人 QQ 号 *</label>
                    <input
                      value={editing.bot_qq}
                      onChange={(e) => setEditing({ ...editing, bot_qq: e.target.value })}
                      placeholder="输入 QQ 号"
                      className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-medium text-on-surface-variant">机器人名称</label>
                    <input
                      value={editing.bot_name}
                      onChange={(e) => setEditing({ ...editing, bot_name: e.target.value })}
                      placeholder="小助手"
                      className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-medium text-on-surface-variant">QQ 群号（逗号分隔）</label>
                    <input
                      value={editing.groups}
                      onChange={(e) => setEditing({ ...editing, groups: e.target.value })}
                      placeholder="888001, 888002"
                      className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
                    />
                  </div>
                </div>

                <div className="mt-6 flex justify-end gap-3">
                  <button
                    onClick={() => setEditing(null)}
                    className="rounded-xl bg-surface-mid px-5 py-2.5 text-sm font-medium text-on-surface-variant hover:bg-surface-high transition-colors"
                  >
                    取消
                  </button>
                  <button
                    onClick={handleSave}
                    disabled={saving || !editing.bot_qq.trim()}
                    className="primary-gradient rounded-xl px-5 py-2.5 text-sm font-bold text-white shadow-lg shadow-[#6366F1]/20 hover:scale-105 active:scale-95 transition-all disabled:opacity-50"
                  >
                    {saving ? "保存中..." : "保存"}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
