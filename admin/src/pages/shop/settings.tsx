import { useState } from "react";
import { Header } from "@/components/layout/header";
import { getStoreSettings } from "@/lib/mock-data";

export default function SettingsPage() {
  const [settings, setSettings] = useState(getStoreSettings);
  const [saved, setSaved] = useState(false);

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  const update = (field: string, value: string | number) => {
    setSettings((prev) => ({ ...prev, [field]: value }));
  };

  return (
    <div className="pb-8">
      <Header title="设置" subtitle="观音桥店 · 门店配置" />

      <div className="max-w-3xl px-8 space-y-6">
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
