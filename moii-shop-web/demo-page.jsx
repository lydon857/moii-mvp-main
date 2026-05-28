function DemoHeader() {
  return (
    <section style={{ paddingTop: 80, paddingBottom: 60, textAlign: "center" }}>
      <div className="container">
        <div style={{ maxWidth: 800, margin: "0 auto" }}>
          <div className="chip" style={{ margin: "0 auto 24px" }}>
            <span className="chip-dot"></span>
            5 分钟快速演示
          </div>

          <h1 className="h-display" style={{ fontSize: 48, marginBottom: 24 }}>
            看看 bot8p 如何改变你的<span className="magic-text">网吧运营</span>
          </h1>

          <p className="text-2" style={{ fontSize: 16, marginBottom: 32 }}>
            观看真实演示，了解 bot8p 的完整功能。然后申请 7 天免费试用。
          </p>
        </div>
      </div>
    </section>
  );
}

function VideoSection() {
  return (
    <section style={{ paddingTop: 0, paddingBottom: 80 }}>
      <div className="container">
        <div className="dash-window" style={{ aspectRatio: "16/9", overflow: "hidden", display: "flex", alignItems: "center", justifyContent: "center", cursor: "pointer" }}>
          <div style={{ textAlign: "center", position: "relative", zIndex: 10 }}>
            <div style={{
              width: 80,
              height: 80,
              borderRadius: "999px",
              background: "linear-gradient(135deg, #4D8BFF, #8B5CF6)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              margin: "0 auto 20px",
              cursor: "pointer",
              transition: "all 0.3s ease",
              boxShadow: "0 0 0 20px rgba(77, 139, 255, 0.15)"
            }}>
              <span style={{ fontSize: 32 }}>▶</span>
            </div>
            <p className="text-2" style={{ fontSize: 16 }}>点击观看演示视频</p>
          </div>
        </div>
      </div>
    </section>
  );
}

function TrialFormSection() {
  const [email, setEmail] = React.useState("");
  const [name, setName] = React.useState("");
  const [submitted, setSubmitted] = React.useState(false);

  const handleSubmit = (e) => {
    e.preventDefault();
    setSubmitted(true);
    setTimeout(() => setSubmitted(false), 3000);
  };

  return (
    <section id="trial-form" style={{ paddingTop: 80, paddingBottom: 80 }}>
      <div className="container">
        <div style={{ maxWidth: 500, margin: "0 auto" }}>
          <h2 className="h-display" style={{ fontSize: 36, textAlign: "center", marginBottom: 40 }}>
            申请免费试用
          </h2>

          <form onSubmit={handleSubmit}>
            <div style={{ marginBottom: 20 }}>
              <label style={{ display: "block", fontSize: 13, fontWeight: 600, marginBottom: 8 }}>
                您的姓名
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="张店长"
                style={{
                  width: "100%",
                  padding: "12px 16px",
                  borderRadius: 8,
                  border: "1px solid rgba(255,255,255,0.14)",
                  background: "rgba(255,255,255,0.04)",
                  color: "white",
                  fontSize: 14,
                  fontFamily: "inherit",
                  outline: "none"
                }}
                required
              />
            </div>

            <div style={{ marginBottom: 20 }}>
              <label style={{ display: "block", fontSize: 13, fontWeight: 600, marginBottom: 8 }}>
                邮箱地址
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="your@email.com"
                style={{
                  width: "100%",
                  padding: "12px 16px",
                  borderRadius: 8,
                  border: "1px solid rgba(255,255,255,0.14)",
                  background: "rgba(255,255,255,0.04)",
                  color: "white",
                  fontSize: 14,
                  fontFamily: "inherit",
                  outline: "none"
                }}
                required
              />
            </div>

            <div style={{ marginBottom: 28 }}>
              <label style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 13, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  defaultChecked
                  style={{ cursor: "pointer" }}
                />
                <span>我已阅读并同意服务条款和隐私政策</span>
              </label>
            </div>

            <button
              type="submit"
              className="btn-primary"
              style={{ width: "100%", justifyContent: "center" }}
            >
              {submitted ? "✓ 申请已提交" : "立即申请免费试用"}
            </button>

            <p className="text-3" style={{ fontSize: 12, textAlign: "center", marginTop: 16 }}>
              24 小时内，我们的团队将通过邮件与您联系
            </p>
          </form>
        </div>
      </div>
    </section>
  );
}

function NextSteps() {
  const steps = [
    {
      num: "1",
      title: "填写申请",
      desc: "提供您的基本信息"
    },
    {
      num: "2",
      title: "账户激活",
      desc: "24 小时内收到激活链接"
    },
    {
      num: "3",
      title: "开始使用",
      desc: "7 天免费体验完整功能"
    },
    {
      num: "4",
      title: "专家支持",
      desc: "需要帮助？我们随时准备好"
    }
  ];

  return (
    <section style={{ paddingTop: 80, paddingBottom: 80 }}>
      <div className="container">
        <div style={{ textAlign: "center", marginBottom: 60 }}>
          <h2 className="h-display" style={{ fontSize: 36, marginBottom: 20 }}>快速开始</h2>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 24 }}>
          {steps.map((step, i) => (
            <div key={i} style={{ textAlign: "center" }}>
              <div
                style={{
                  width: 60,
                  height: 60,
                  borderRadius: "999px",
                  background: "linear-gradient(135deg, #4D8BFF, #8B5CF6)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  margin: "0 auto 20px",
                  fontSize: 24,
                  fontWeight: 700
                }}
              >
                {step.num}
              </div>
              <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 8 }}>{step.title}</h3>
              <p className="text-3" style={{ fontSize: 13 }}>{step.desc}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function DemoFaq() {
  const faqs = [
    {
      q: "试用期间有任何功能限制吗？",
      a: "没有。试用期间享受完整功能，包括所有高级功能。没有隐藏成本或功能限制。"
    },
    {
      q: "如何将数据从现有系统迁移到 bot8p？",
      a: "我们提供完整的数据迁移服务。团队会帮助你迁移座位信息、会员数据和历史记录。"
    },
    {
      q: "bot8p 支持多语言吗？",
      a: "目前支持中文（简体和繁体）。英文和其他语言版本正在开发中。"
    }
  ];

  const [open, setOpen] = React.useState(0);

  return (
    <section style={{ paddingTop: 80, paddingBottom: 80 }}>
      <div className="container" style={{ maxWidth: 700 }}>
        <div style={{ textAlign: "center", marginBottom: 60 }}>
          <h2 className="h-display" style={{ fontSize: 36, marginBottom: 20 }}>试用常见问题</h2>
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
