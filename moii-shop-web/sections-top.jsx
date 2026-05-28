const { useState, useEffect } = React;

function TopNotice() {
  return (
    <div className="top-notice">
      <div className="container" style={{ paddingTop: 12, paddingBottom: 12, textAlign: "center" }}>
        <span>🚀 bot8p 现已开放试用 —</span>
        <a href="#trial-form" style={{ marginLeft: 6, fontWeight: 600 }}>立即申请</a>
      </div>
    </div>
  );
}

function Nav({ active }) {
  const links = [
    { id: "features", label: "功能" },
    { id: "roi", label: "投资回报" },
    { id: "testimonials", label: "客户见证" },
    { id: "pricing", label: "定价" },
    { id: "faq", label: "常见问题" },
  ];

  return (
    <nav className="nav-blur" style={{ position: "sticky", top: 0, zIndex: 50 }}>
      <div className="container" style={{ height: 64, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 40 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, cursor: "pointer" }}>
            <div className="logo-mark">M</div>
            <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.05 }}>
              <span style={{ fontWeight: 800, fontSize: 17, letterSpacing: "-0.02em" }}>MOII</span>
              <span className="mono" style={{ fontSize: 9, color: "var(--text-3)", letterSpacing: "0.12em", marginTop: 1 }}>BOT8P · 店长端</span>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 28 }} className="nav-links-desktop">
            {links.map(l => (
              <a key={l.id} href={`#${l.id}`} className={`nav-link ${active === l.id ? "active" : ""}`}>{l.label}</a>
            ))}
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <a href="demo.html" className="nav-link" style={{ fontSize: 13 }}>演示 & 试用</a>
          <button className="btn-primary btn-sm">
            联系销售 <span>→</span>
          </button>
        </div>
      </div>
    </nav>
  );
}

function Hero() {
  return (
    <section style={{ paddingTop: 120, paddingBottom: 80, position: "relative" }}>
      <div className="container">
        <div style={{ maxWidth: 800, margin: "0 auto", textAlign: "center" }}>
          <div className="chip" style={{ margin: "0 auto 24px" }}>
            <span className="chip-dot"></span>
            AI 驱动的网吧管理系统
          </div>

          <h1 className="h-display" style={{ fontSize: "56px", marginBottom: 24 }}>
            bot8p · <span className="magic-text">店长智能助手</span>
          </h1>

          <p className="text-2" style={{ fontSize: 18, marginBottom: 32, lineHeight: 1.8 }}>
            自动处理 80% 客服工单，实时监控座位与营收，生成日报与趋势预测。<br />
            帮店长节省 <span className="cyan-text" style={{ fontWeight: 700 }}>3 倍管理时间</span>。
          </p>

          <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 16, marginBottom: 60 }}>
            <button className="btn-primary">
              立即体验 <span>→</span>
            </button>
            <button className="btn-ghost">
              观看演示 <span>▶</span>
            </button>
          </div>

          <div className="dash-window fade-up in" style={{ marginTop: 40 }}>
            <div className="dash-titlebar">
              <div className="traffic-dot" style={{ background: "#FF3B5C" }}></div>
              <div className="traffic-dot" style={{ background: "#FFB020" }}></div>
              <div className="traffic-dot" style={{ background: "#10B981" }}></div>
              <span className="text-dim mono" style={{ fontSize: 11, marginLeft: "auto" }}>bot8p/dashboard</span>
            </div>
            <div style={{ padding: 24, display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 12 }}>
              <div className="kpi-tile">
                <div className="kpi-label">实时在线人数</div>
                <div className="kpi-value">127</div>
                <div className="kpi-delta text-dim">↑ 12%</div>
              </div>
              <div className="kpi-tile">
                <div className="kpi-label">今日营收</div>
                <div className="kpi-value">¥2.4k</div>
                <div className="kpi-delta text-dim">↑ 8%</div>
              </div>
              <div className="kpi-tile">
                <div className="kpi-label">工单自动处理率</div>
                <div className="kpi-value">82%</div>
                <div className="kpi-delta green-text">✓ 优秀</div>
              </div>
              <div className="kpi-tile">
                <div className="kpi-label">平均响应时间</div>
                <div className="kpi-value">12s</div>
                <div className="kpi-delta text-dim">↓ 4s</div>
              </div>
            </div>
            <div style={{ padding: 24, borderTop: "1px solid rgba(255,255,255,0.06)" }}>
              <div style={{ marginBottom: 16 }}>
                <div className="text-dim" style={{ fontSize: 12, marginBottom: 8 }}>座位实时监控（B1 - 16 座位）</div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(8, 1fr)", gap: 6 }}>
                  {[1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 6, 7, 8].map((_, i) => (
                    <div key={i} className={`seat ${i % 3 === 0 ? 'busy' : i % 5 === 0 ? 'alert' : 'free'}`}></div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
