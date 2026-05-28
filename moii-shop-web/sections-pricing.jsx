function Pricing() {
  const plans = [
    {
      name: "基础版",
      price: "¥999",
      period: "/月",
      description: "适合小型网吧",
      features: [
        "支持最多 50 座位",
        "基础 AI 客服",
        "日报生成",
        "邮件支持",
        "数据保留 30 天"
      ],
      cta: "开始试用",
      popular: false
    },
    {
      name: "专业版",
      price: "¥2,999",
      period: "/月",
      description: "最受欢迎",
      features: [
        "支持最多 200 座位",
        "高级 AI 客服",
        "日、周、月报",
        "电话 + 邮件支持",
        "数据保留 90 天",
        "趋势预测",
        "营销建议"
      ],
      cta: "立即升级",
      popular: true
    },
    {
      name: "企业版",
      price: "按需定价",
      period: "",
      description: "适合连锁网吧",
      features: [
        "无座位限制",
        "专属 AI 模型训练",
        "实时客服",
        "24/7 电话支持",
        "无限数据保留",
        "高级分析和预测",
        "本地部署选项"
      ],
      cta: "联系销售",
      popular: false
    }
  ];

  return (
    <section id="pricing" style={{ paddingTop: 80, paddingBottom: 80 }}>
      <div className="container">
        <div style={{ textAlign: "center", marginBottom: 60 }}>
          <h2 className="h-display" style={{ fontSize: 42, marginBottom: 20 }}>简单透明的定价</h2>
          <p className="text-2" style={{ fontSize: 16, maxWidth: 500, margin: "0 auto" }}>
            选择最适合您的方案，随时升级或降级
          </p>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 24, maxWidth: 1100, margin: "0 auto" }}>
          {plans.map((plan, i) => (
            <div
              key={i}
              className={`card ${plan.popular ? "" : ""}`}
              style={{
                padding: 32,
                position: "relative",
                ...(plan.popular ? {
                  border: "1px solid rgba(77, 139, 255, 0.6)",
                  transform: "translateY(-8px)",
                  background: "linear-gradient(135deg, rgba(77,139,255,0.12) 0%, rgba(139,92,246,0.10) 50%, rgba(0,229,255,0.10) 100%)"
                } : {})
              }}
            >
              {plan.popular && (
                <div className="chip chip-violet" style={{ marginBottom: 16, width: "fit-content" }}>
                  <span className="chip-dot"></span>
                  最受欢迎
                </div>
              )}
              <h3 style={{ fontSize: 22, fontWeight: 700, marginBottom: 4 }}>{plan.name}</h3>
              <p className="text-3" style={{ fontSize: 13, marginBottom: 20 }}>{plan.description}</p>

              <div style={{ marginBottom: 24 }}>
                <span style={{ fontSize: 32, fontWeight: 700 }}>{plan.price}</span>
                <span className="text-3">{plan.period}</span>
              </div>

              <button
                className={plan.popular ? "btn-primary" : "btn-ghost"}
                style={{ width: "100%", marginBottom: 28 }}
              >
                {plan.cta}
              </button>

              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                {plan.features.map((f, j) => (
                  <div key={j} style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
                    <span style={{ color: "#10B981", marginTop: 2 }}>✓</span>
                    <span style={{ fontSize: 13, color: "var(--text-2)" }}>{f}</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>

        <div style={{ textAlign: "center", marginTop: 60 }}>
          <p className="text-2" style={{ fontSize: 14 }}>
            所有方案均提供 <span className="gold-text" style={{ fontWeight: 600 }}>7 天免费试用</span>，无需信用卡
          </p>
        </div>
      </div>
    </section>
  );
}
