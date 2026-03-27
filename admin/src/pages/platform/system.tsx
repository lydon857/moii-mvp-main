import { useState } from "react";
import { Header } from "@/components/layout/header";

interface ConfigItem {
  key: string;
  label: string;
  value: string;
  description: string;
}

const configs: ConfigItem[] = [
  { key: "ollama_url", label: "Ollama 服务地址", value: "http://localhost:11434", description: "本地 Ollama 服务的 API 地址" },
  { key: "ollama_model", label: "默认模型", value: "qwen2.5:7b", description: "Ollama 加载的推理模型名称" },
  { key: "dify_url", label: "Dify 服务地址", value: "http://localhost:3000", description: "Dify 平台的 Web 地址" },
  { key: "dify_api_key", label: "Dify API Key", value: "app-••••••••••••", description: "Dify 应用 API 密钥" },
  { key: "fallback_api", label: "云端备用 API", value: "https://dashscope.aliyuncs.com", description: "通义千问 API 地址，本地模型超时时启用" },
  { key: "fallback_timeout", label: "超时切换阈值 (ms)", value: "3000", description: "本地模型响应超过此时间则切换到云端" },
  { key: "max_history", label: "对话历史保留轮数", value: "10", description: "每个会话保留的最大对话轮数" },
  { key: "qq_bot_id", label: "QQ 机器人号", value: "3889xxxxx", description: "go-cqhttp 的 QQ 号" },
];

export default function SystemPage() {
  const [values, setValues] = useState<Record<string, string>>(
    Object.fromEntries(configs.map((c) => [c.key, c.value]))
  );
  const [saved, setSaved] = useState(false);

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div className="pb-8">
      <Header title="系统配置" subtitle="AI 服务与部署参数" />

      <div className="max-w-3xl px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <div className="space-y-5">
            {configs.map((c) => (
              <div key={c.key}>
                <label className="text-xs font-bold text-on-surface">{c.label}</label>
                <input
                  value={values[c.key]}
                  onChange={(e) => setValues((prev) => ({ ...prev, [c.key]: e.target.value }))}
                  className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm font-mono text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
                />
                <p className="mt-1 text-[10px] text-on-surface-variant/60">{c.description}</p>
              </div>
            ))}
          </div>

          <div className="mt-6 flex items-center gap-4">
            <button onClick={handleSave} className="primary-gradient rounded-xl px-8 py-3 text-sm font-bold text-white shadow-lg shadow-[#6366F1]/20 hover:scale-105 active:scale-95 transition-all">
              保存配置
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
    </div>
  );
}
