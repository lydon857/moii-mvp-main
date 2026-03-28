import { useState, useRef, useEffect } from "react";

interface Message {
  role: "user" | "assistant";
  content: string;
  timestamp: Date;
}

const AGENT_URL = import.meta.env.VITE_AGENT_URL || "http://localhost:8005";

const QUICK_ACTIONS = [
  { label: "今日营收", message: "今天营收怎么样？" },
  { label: "上座率", message: "当前上座率多少？" },
  { label: "设备状态", message: "设备有没有故障？" },
  { label: "生成日报", message: "帮我生成今日经营日报" },
];

export function AiChatPanel() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content: "你好，我是你的 AI 经营助手 👋\n有什么需要了解的？可以问我营收、上座率、设备状态等。",
      timestamp: new Date(),
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sessionId] = useState(() => Math.random().toString(36).slice(2, 10));
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const send = async (text: string) => {
    if (!text.trim() || loading) return;

    const userMsg: Message = { role: "user", content: text.trim(), timestamp: new Date() };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const resp = await fetch(`${AGENT_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text.trim(), session_id: sessionId }),
      });

      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

      const data = await resp.json();
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: data.reply, timestamp: new Date() },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "连接 Agent 服务失败，请确认 agent-shopkeeper 已启动（端口 8005）",
          timestamp: new Date(),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  // Floating button when closed
  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="fixed bottom-6 right-6 z-50 flex h-14 w-14 items-center justify-center rounded-full primary-gradient shadow-lg shadow-[#6366F1]/30 hover:scale-110 active:scale-95 transition-all"
      >
        <span className="material-symbols-outlined text-white text-[28px]">smart_toy</span>
      </button>
    );
  }

  return (
    <div className="fixed bottom-6 right-6 z-50 flex w-[400px] flex-col rounded-2xl bg-surface-low shadow-2xl shadow-black/40 border border-outline-variant/10 overflow-hidden"
      style={{ height: "min(600px, calc(100vh - 80px))" }}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 primary-gradient">
        <div className="flex items-center gap-2">
          <span className="material-symbols-outlined text-white text-[20px]">smart_toy</span>
          <div>
            <div className="text-sm font-bold text-white">AI 经营助手</div>
            <div className="text-[10px] text-white/60">基于 Qwen2.5 · 实时数据</div>
          </div>
        </div>
        <button onClick={() => setOpen(false)} className="text-white/60 hover:text-white transition-colors">
          <span className="material-symbols-outlined text-[20px]">close</span>
        </button>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.map((msg, i) => (
          <div key={i} className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
            <div
              className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${
                msg.role === "user"
                  ? "primary-gradient text-white"
                  : "bg-surface-mid text-on-surface"
              }`}
            >
              {msg.content}
            </div>
          </div>
        ))}

        {loading && (
          <div className="flex justify-start">
            <div className="bg-surface-mid rounded-2xl px-4 py-3 text-sm text-on-surface-variant">
              <span className="inline-flex gap-1">
                <span className="animate-bounce" style={{ animationDelay: "0ms" }}>·</span>
                <span className="animate-bounce" style={{ animationDelay: "150ms" }}>·</span>
                <span className="animate-bounce" style={{ animationDelay: "300ms" }}>·</span>
              </span>
              {" "}思考中
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Quick Actions */}
      {messages.length <= 1 && (
        <div className="px-4 pb-2 flex flex-wrap gap-2">
          {QUICK_ACTIONS.map((qa) => (
            <button
              key={qa.label}
              onClick={() => send(qa.message)}
              className="rounded-lg bg-surface-mid px-3 py-1.5 text-xs font-medium text-primary hover:bg-surface-high transition-colors"
            >
              {qa.label}
            </button>
          ))}
        </div>
      )}

      {/* Input */}
      <div className="border-t border-outline-variant/10 p-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}
          className="flex gap-2"
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="问我任何经营问题..."
            disabled={loading}
            className="flex-1 rounded-xl bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface placeholder:text-on-surface-variant/40 focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="rounded-xl primary-gradient px-4 py-2.5 text-sm font-bold text-white shadow-lg shadow-[#6366F1]/20 hover:scale-105 active:scale-95 transition-all disabled:opacity-50 disabled:hover:scale-100"
          >
            <span className="material-symbols-outlined text-[18px]">send</span>
          </button>
        </form>
      </div>
    </div>
  );
}
