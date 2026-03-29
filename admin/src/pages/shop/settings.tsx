import { useState } from "react";
import { Header } from "@/components/layout/header";
import { getStoreSettings } from "@/lib/mock-data";

const QQ_ADAPTER_URL = import.meta.env.VITE_QQ_ADAPTER_URL || "http://localhost:8006";

type QQStatus = "idle" | "saving" | "success" | "error";

export default function SettingsPage() {
  const [settings, setSettings] = useState(getStoreSettings);
  const [saved, setSaved] = useState(false);

  // QQ Bot 状态
  const [qqConfig, setQqConfig] = useState({
    botQQ: "",
    botName: "小助手",
    groups: "",
  });
  const [qqStatus, setQqStatus] = useState<QQStatus>("idle");
  const [qqMsg, setQqMsg] = useState("");

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  const handleQQSave = async () => {
    if (!qqConfig.botQQ.trim()) {
      setQqStatus("error");
      setQqMsg("请输入机器人 QQ 号");
      return;
    }

    setQqStatus("saving");
    try {
      const resp = await fetch(`${QQ_ADAPTER_URL}/api/stores`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          store_id: settings.name || "store_001",
          store_name: settings.name || "我的门店",
          bot_qq: qqConfig.botQQ.trim(),
          bot_name: qqConfig.botName.trim() || "小助手",
          allowed_groups: qqConfig.groups
            .split(/[,，\s]+/)
            .filter(Boolean),
        }),
      });

      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

      setQqStatus("success");
      setQqMsg("配置已保存！接下来只需启动 go-cqhttp 扫码登录即可");
      setTimeout(() => setQqStatus("idle"), 5000);
    } catch {
      setQqStatus("error");
      setQqMsg("保存失败，请检查 QQ 适配服务是否启动");
    }
  };

  const update = (field: string, value: string | number) => {
    setSettings((prev) => ({ ...prev, [field]: value }));
  };

  return (
    <div className="pb-8">
      <Header title="设置" subtitle="观音桥店 · 门店配置" />

      <div className="max-w-3xl px-8 space-y-6">
        {/* QQ 机器人接入 — 放最前面，重点突出 */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <div className="mb-5 flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg primary-gradient">
              <span className="material-symbols-outlined text-white text-[20px]">smart_toy</span>
            </div>
            <div>
              <h3 className="text-sm font-bold text-on-surface">QQ 机器人接入</h3>
              <p className="text-[10px] text-on-surface-variant">让顾客通过 QQ 直接和 AI 助手对话</p>
            </div>
          </div>

          {/* 接入步骤提示 */}
          <div className="mb-5 rounded-xl bg-primary/5 border border-primary/10 p-4">
            <p className="text-xs font-bold text-primary mb-2">三步接入</p>
            <div className="space-y-1.5 text-[11px] text-on-surface-variant">
              <div className="flex items-start gap-2">
                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-primary/20 text-[9px] font-bold text-primary">1</span>
                <span>填写机器人 QQ 号和顾客群号，点击保存</span>
              </div>
              <div className="flex items-start gap-2">
                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-primary/20 text-[9px] font-bold text-primary">2</span>
                <span>在服务器启动 go-cqhttp，用机器人 QQ 号扫码登录</span>
              </div>
              <div className="flex items-start gap-2">
                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-primary/20 text-[9px] font-bold text-primary">3</span>
                <span>顾客在群里 @小助手 或私聊即可对话</span>
              </div>
            </div>
          </div>

          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="text-xs font-medium text-on-surface-variant">机器人 QQ 号 *</label>
                <input
                  value={qqConfig.botQQ}
                  onChange={(e) => setQqConfig((p) => ({ ...p, botQQ: e.target.value }))}
                  placeholder="输入一个 QQ 号用于运行机器人"
                  className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-on-surface-variant">机器人名称</label>
                <input
                  value={qqConfig.botName}
                  onChange={(e) => setQqConfig((p) => ({ ...p, botName: e.target.value }))}
                  placeholder="小助手"
                  className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
                />
              </div>
            </div>
            <div>
              <label className="text-xs font-medium text-on-surface-variant">QQ 群号</label>
              <input
                value={qqConfig.groups}
                onChange={(e) => setQqConfig((p) => ({ ...p, groups: e.target.value }))}
                placeholder="输入群号，多个用逗号分隔（留空=响应所有群）"
                className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
              />
              <p className="mt-1 text-[10px] text-on-surface-variant/60">建议只填门店顾客群，避免机器人在无关群里响应</p>
            </div>
          </div>

          <div className="mt-5 flex items-center gap-4">
            <button
              onClick={handleQQSave}
              disabled={qqStatus === "saving"}
              className="primary-gradient rounded-xl px-6 py-2.5 text-sm font-bold text-white shadow-lg shadow-[#6366F1]/20 hover:scale-105 active:scale-95 transition-all disabled:opacity-50"
            >
              {qqStatus === "saving" ? "保存中..." : "保存并启用"}
            </button>
            {qqStatus === "success" && (
              <span className="flex items-center gap-1 text-xs font-medium text-success">
                <span className="material-symbols-outlined text-[16px]">check_circle</span>
                {qqMsg}
              </span>
            )}
            {qqStatus === "error" && (
              <span className="flex items-center gap-1 text-xs font-medium text-destructive">
                <span className="material-symbols-outlined text-[16px]">error</span>
                {qqMsg}
              </span>
            )}
          </div>

          {/* 顾客引导页 — 配置保存后显示 */}
          {qqConfig.botQQ && (
            <div className="mt-5 rounded-xl bg-surface-low/80 border border-outline-variant/10 p-4">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-xs font-bold text-on-surface">顾客引导页已生成</p>
                  <p className="mt-0.5 text-[10px] text-on-surface-variant">
                    把链接设为电脑桌面快捷方式，或打印二维码贴在桌面，顾客扫码即可添加 AI 助手
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => {
                      const url = `${QQ_ADAPTER_URL}/connect/${settings.name || "store_001"}`;
                      navigator.clipboard.writeText(url);
                      setQqMsg("链接已复制");
                      setQqStatus("success");
                      setTimeout(() => setQqStatus("idle"), 2000);
                    }}
                    className="rounded-lg bg-surface-mid px-3 py-1.5 text-xs font-medium text-on-surface hover:bg-surface-high transition-colors"
                  >
                    <span className="material-symbols-outlined text-[14px] mr-1 align-middle">content_copy</span>
                    复制链接
                  </button>
                  <a
                    href={`${QQ_ADAPTER_URL}/connect/${settings.name || "store_001"}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-lg bg-surface-mid px-3 py-1.5 text-xs font-medium text-primary hover:bg-surface-high transition-colors"
                  >
                    <span className="material-symbols-outlined text-[14px] mr-1 align-middle">open_in_new</span>
                    预览
                  </a>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* 基本信息 */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-5 text-sm font-bold text-on-surface">基本信息</h3>
          <div className="space-y-4">
            <div>
              <label className="text-xs font-medium text-on-surface-variant">门店名称</label>
              <input value={settings.name} onChange={(e) => update("name", e.target.value)} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
            </div>
            <div>
              <label className="text-xs font-medium text-on-surface-variant">地址</label>
              <input value={settings.address} onChange={(e) => update("address", e.target.value)} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="text-xs font-medium text-on-surface-variant">联系电话</label>
                <input value={settings.phone} onChange={(e) => update("phone", e.target.value)} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
              </div>
              <div>
                <label className="text-xs font-medium text-on-surface-variant">营业时间</label>
                <input value={settings.openHours} onChange={(e) => update("openHours", e.target.value)} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
              </div>
            </div>
          </div>
        </div>

        {/* WiFi */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-5 text-sm font-bold text-on-surface">WiFi 设置</h3>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="text-xs font-medium text-on-surface-variant">WiFi 名称</label>
              <input value={settings.wifiName} onChange={(e) => update("wifiName", e.target.value)} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
            </div>
            <div>
              <label className="text-xs font-medium text-on-surface-variant">WiFi 密码</label>
              <input value={settings.wifiPassword} onChange={(e) => update("wifiPassword", e.target.value)} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
            </div>
          </div>
          <p className="mt-3 text-[10px] text-on-surface-variant/60">AI 助手回答玩家 WiFi 相关问题时会使用这些信息</p>
        </div>

        {/* 收费标准 */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-5 text-sm font-bold text-on-surface">收费标准</h3>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="text-xs font-medium text-on-surface-variant">普通区（元/小时）</label>
              <input type="number" value={settings.normalPrice} onChange={(e) => update("normalPrice", Number(e.target.value))} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
            </div>
            <div>
              <label className="text-xs font-medium text-on-surface-variant">VIP 区（元/小时）</label>
              <input type="number" value={settings.vipPrice} onChange={(e) => update("vipPrice", Number(e.target.value))} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
            </div>
            <div>
              <label className="text-xs font-medium text-on-surface-variant">通宵包夜（元）</label>
              <input type="number" value={settings.nightPackage} onChange={(e) => update("nightPackage", Number(e.target.value))} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
            </div>
            <div>
              <label className="text-xs font-medium text-on-surface-variant">通宵时段</label>
              <input value={settings.nightHours} onChange={(e) => update("nightHours", e.target.value)} className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring" />
            </div>
          </div>
          <p className="mt-3 text-[10px] text-on-surface-variant/60">AI 助手回答收费相关问题时会使用这些信息</p>
        </div>

        {/* Save */}
        <div className="flex items-center gap-4">
          <button onClick={handleSave} className="primary-gradient rounded-xl px-8 py-3 text-sm font-bold text-white shadow-lg shadow-[#6366F1]/20 hover:scale-105 active:scale-95 transition-all">
            保存设置
          </button>
          {saved && (
            <span className="flex items-center gap-1 text-sm font-medium text-success">
              <span className="material-symbols-outlined text-[18px]">check_circle</span>
              已保存
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
