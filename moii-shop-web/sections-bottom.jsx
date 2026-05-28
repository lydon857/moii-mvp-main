function TrustBar() {
  return (
    <section style={{ paddingTop: 80, paddingBottom: 80, position: "relative" }}>
      <div className="container">
        <div className="trust-row">
          <div className="trust-cell">
            <div className="trust-num">10K+</div>
            <div className="trust-label">网吧已采用</div>
          </div>
          <div className="trust-cell">
            <div className="trust-num">80%</div>
            <div className="trust-label">客服工单自动处理</div>
          </div>
          <div className="trust-cell">
            <div className="trust-num">3x</div>
            <div className="trust-label">管理效率提升</div>
          </div>
          <div className="trust-cell">
            <div className="trust-num">24/7</div>
            <div className="trust-label">持续监控与分析</div>
          </div>
        </div>
      </div>
    </section>
  );
}

function Features() {
  const features = [
    {
      icon: "📞",
      title: "智能客服",
      description: "AI 自动回复 80% 常见问题，24/7 无间断客服。减少人工成本，提升响应速度。",
      color: "blue"
    },
    {
      icon: "📊",
      title: "实时监控",
      description: "座位动态、营收实时显示，异常自动告警。管理员随时掌握全局数据。",
      color: "violet"
    },
    {
      icon: "📈",
      title: "数据分析",
      description: "自动生成日报、周报、月报。趋势预测帮助制定营销策略，增加营收。",
      color: "cyan"
    },
    {
      icon: "🎯",
      title: "营收优化",
      description: "识别高峰期和淡季，智能推荐促销方案。按数据驱动调整策略。",
      color: "gold"
    }
  ];

  return (
    <section id="features" style={{ paddingTop: 80, paddingBottom: 80 }}>
      <div className="container">
        <div style={{ textAlign: "center", marginBottom: 60 }}>
          <h2 className="h-display" style={{ fontSize: 42, marginBottom: 20 }}>核心功能</h2>
          <p className="text-2" style={{ fontSize: 16, maxWidth: 500, margin: "0 auto" }}>
            bot8p 采用先进的 AI 技术，为网吧店长打造全能助手
          </p>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 24 }}>
          {features.map((f, i) => (
            <div key={i} className="feature-card fade-up">
              <div className={`feature-icon ${f.color}`}>{f.icon}</div>
              <h3 style={{ fontSize: 18, fontWeight: 600, marginBottom: 12 }}>{f.title}</h3>
              <p className="text-2" style={{ fontSize: 14, lineHeight: 1.6, margin: 0 }}>{f.description}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function Testimonials() {
  const testimonials = [
    {
      name: "李店长",
      store: "上海徐汇网吧",
      text: "用了 bot8p 以后，客服工单处理时间从 30 分钟降到 3 分钟，节省了 2 个员工的成本。",
      color: "#4D8BFF"
    },
    {
      name: "王总",
      store: "北京朝阳连锁网吧",
      text: "数据分析功能让我们发现了营收规律，通过精准营销，周营收增长了 25%。",
      color: "#8B5CF6"
    },
    {
      name: "张经理",
      store: "深圳福田网吧",
      text: "bot8p 的实时告警功能，让我们能快速处理问题。客户满意度明显提升了。",
      color: "#00E5FF"
    }
  ];

  return (
    <section id="testimonials" style={{ paddingTop: 80, paddingBottom: 80 }}>
      <div className="container">
        <div style={{ textAlign: "center", marginBottom: 60 }}>
          <h2 className="h-display" style={{ fontSize: 42, marginBottom: 20 }}>客户见证</h2>
          <p className="text-2" style={{ fontSize: 16, maxWidth: 500, margin: "0 auto" }}>
            来自真实网吧店长的反馈
          </p>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 24 }}>
          {testimonials.map((t, i) => (
            <div key={i} className="testimonial-card">
              <div style={{ marginBottom: 16 }}>
                {[...Array(5)].map((_, j) => (
                  <span key={j} style={{ color: "#FFB020" }}>★</span>
                ))}
              </div>
              <p style={{ fontSize: 14, lineHeight: 1.6, marginBottom: 16, color: "var(--text-2)" }}>{t.text}</p>
              <div style={{ display: "flex", alignItems: "center", gap: 12, marginTop: "auto" }}>
                <div
                  className="avatar"
                  style={{ background: t.color, color: "#FFF" }}
                >
                  {t.name[0]}
                </div>
                <div style={{ fontSize: 13 }}>
                  <div style={{ fontWeight: 600 }}>{t.name}</div>
                  <div className="text-3">{t.store}</div>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function Faq() {
  const faqs = [
    {
      q: "bot8p 支持哪些网吧管理系统？",
      a: "bot8p 支持所有主流网吧管理系统（如天龙、网众、娱网等）。我们提供 API 接口和专业的集成支持。"
    },
    {
      q: "数据安全如何保证？",
      a: "所有数据都通过端到端加密传输，存储在符合 ISO 27001 认证的数据中心。支持本地部署选项。"
    },
    {
      q: "试用周期有多长？",
      a: "免费试用 7 天，无需信用卡。试用期间享受完整功能，24 小时内开通账户。"
    },
    {
      q: "如何获得技术支持？",
      a: "提供 24/7 客服支持、电话热线、邮件支持和微信群。专业团队平均 5 分钟内响应。"
    }
  ];

  const [open, setOpen] = React.useState(0);

  return (
    <section id="faq" style={{ paddingTop: 80, paddingBottom: 80 }}>
      <div className="container" style={{ maxWidth: 700 }}>
        <div style={{ textAlign: "center", marginBottom: 60 }}>
          <h2 className="h-display" style={{ fontSize: 42, marginBottom: 20 }}>常见问题</h2>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {faqs.map((faq, i) => (
            <div key={i} className={`faq-item ${open === i ? "open" : ""}`}>
              <button
                className="faq-q"
                onClick={() => setOpen(open === i ? -1 : i)}
              >
                {faq.q}
                <span className="faq-icon">+</span>
              </button>
              {open === i && (
                <div className="faq-a">{faq.a}</div>
              )}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function Cta() {
  return (
    <section style={{ paddingTop: 80, paddingBottom: 80 }}>
      <div className="container">
        <div className="cta-band">
          <h2 className="h-display" style={{ fontSize: 42, marginBottom: 28 }}>
            准备好提升你的网吧管理效率了吗？
          </h2>
          <p className="text-2" style={{ fontSize: 16, marginBottom: 32 }}>
            7 天免费试用，无需信用卡。24 小时内开通账户。
          </p>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 16 }}>
            <button className="btn-primary">
              开始免费试用 <span>→</span>
            </button>
            <button className="btn-ghost">
              联系销售
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer>
      <div className="container">
        <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 40, marginBottom: 60 }}>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 16 }}>
              <div className="logo-mark">M</div>
              <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.05 }}>
                <span style={{ fontWeight: 800, fontSize: 14 }}>MOII</span>
                <span className="mono" style={{ fontSize: 8, color: "var(--text-3)", letterSpacing: "0.1em" }}>BOT8P</span>
              </div>
            </div>
            <p className="text-3" style={{ fontSize: 13 }}>AI 驱动的网吧管理系统</p>
          </div>
          <div>
            <h4 style={{ fontSize: 13, fontWeight: 600, marginBottom: 16 }}>产品</h4>
            <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
              <li><a className="text-3" href="#features" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>功能</a></li>
              <li><a className="text-3" href="#pricing" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>定价</a></li>
              <li><a className="text-3" href="demo.html" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>演示</a></li>
            </ul>
          </div>
          <div>
            <h4 style={{ fontSize: 13, fontWeight: 600, marginBottom: 16 }}>资源</h4>
            <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
              <li><a className="text-3" href="#" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>文档</a></li>
              <li><a className="text-3" href="#" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>API</a></li>
              <li><a className="text-3" href="#" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>社区</a></li>
            </ul>
          </div>
          <div>
            <h4 style={{ fontSize: 13, fontWeight: 600, marginBottom: 16 }}>联系</h4>
            <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
              <li><a className="text-3" href="mailto:support@moii.ai" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>support@moii.ai</a></li>
              <li><a className="text-3" href="#" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>微信客服</a></li>
              <li><a className="text-3" href="#" style={{ fontSize: 13, display: "block", marginBottom: 8 }}>服务热线</a></li>
            </ul>
          </div>
        </div>

        <div className="section-line" style={{ marginBottom: 24 }}></div>

        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", textAlign: "center" }}>
          <p className="text-3" style={{ fontSize: 12, margin: 0 }}>© 2024 MOII. All rights reserved.</p>
          <div style={{ display: "flex", gap: 24 }}>
            <a className="text-3" href="#" style={{ fontSize: 12 }}>隐私政策</a>
            <a className="text-3" href="#" style={{ fontSize: 12 }}>服务条款</a>
            <a className="text-3" href="#" style={{ fontSize: 12 }}>合作协议</a>
          </div>
        </div>
      </div>
    </footer>
  );
}
