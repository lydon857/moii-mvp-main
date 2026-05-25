const MODES = [
  { icon: "🐾", name: "桌面机器人", desc: "5 色灯桌宠 · 网吧内置" },
  { icon: "🎤", name: "语音对话", desc: "讯飞 STT + EdgeTTS" },
  { icon: "💬", name: "文字对话", desc: "聊天面板 · 跨设备同步" },
  { icon: "👀", name: "主动陪伴", desc: "看到久坐 / 余额低就提醒" },
];

export function Channels() {
  return (
    <section id="channels" className="relative z-10 py-32">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-20">
          <div className="chip chip-violet mb-6">
            <span className="chip-dot" />
            MOII 在哪里
          </div>
          <h2 className="h-display text-[44px] md:text-[56px] mb-6 max-w-4xl mx-auto">
            坐到机位上，<span className="violet-text">MOII 就在身边</span>
          </h2>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-5 max-w-5xl mx-auto">
          {MODES.map((c) => (
            <div className="channel-card" key={c.name}>
              <div className="text-4xl mb-3.5">{c.icon}</div>
              <div className="font-bold mb-1.5">{c.name}</div>
              <div className="text-xs text-dim leading-snug">{c.desc}</div>
            </div>
          ))}
        </div>

        <div className="mt-14 max-w-3xl mx-auto card p-10 text-center">
          <div className="chip mb-5 inline-flex">
            <span className="chip-dot" />
            长期记忆
          </div>
          <h3 className="text-2xl font-bold mb-4 leading-tight">
            一次记住，永远记得
          </h3>
          <p className="text-[15px] text-mute lead max-w-xl mx-auto">
            MOII 会记得你的口味、偏好、游戏习惯。你跟它说过的话、教过的事，下次再到任何一家试点电竞馆，它都认你。
          </p>
        </div>
      </div>
    </section>
  );
}
