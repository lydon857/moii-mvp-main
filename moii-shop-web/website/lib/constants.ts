/**
 * 网吧店长产品落地页 — 文案、定价、视频等常量
 */

export const SITE_NAME = "MOII 店长版";
export const SITE_DESCRIPTION = "为网吧店长设计的 AI 智能助手 — 降本增效、提升运营";

export const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3590";

// Hero 部分
export const HERO = {
  chip: "AI 运营助手 · 降本增效",
  headline: "网吧运营的智能搭子",
  description:
    "MOII 店长版为您智能管理场景、降低运营成本、提升用户体验。自动化排班、会员管理、设备监控、收益优化 —— 让运营更轻松。",
  cta1: "申请试用",
  cta2: "看演示视频",
};

// 核心功能 Features
export const FEATURES = [
  {
    icon: "📊",
    title: "实时数据仪表板",
    description:
      "一眼掌握场景运营状态：上座率、营收、会员活跃度、设备状况。智能告警异常情况，及时应对。",
  },
  {
    icon: "👥",
    title: "智能会员管理",
    description:
      "自动识别高价值客户、流失风险用户。精准营销、会员续费提醒、积分兑换管理，轻松提升复购率。",
  },
  {
    icon: "⚙️",
    title: "设备智能监控",
    description:
      "实时监测所有设备状态、温度、故障预警。自动化维保工作流，减少宕机时间，延长设备寿命。",
  },
  {
    icon: "💰",
    title: "收益优化引擎",
    description:
      "AI 分析客流、消费规律，智能推荐促销策略。自动计算最优定价、套餐组合，最大化营收。",
  },
  {
    icon: "🎯",
    title: "精准营销工具",
    description:
      "根据用户画像定向投放优惠券。自动化营销活动执行、效果追踪，打造爆款营销事件。",
  },
  {
    icon: "🤖",
    title: "24/7 AI 客服",
    description:
      "智能客服处理会员咨询、售后问题。支持语音、文字交互，随时随地为用户答疑解惑。",
  },
];

// 定价方案
export const PRICING_PLANS = [
  {
    name: "启航版",
    price: "999",
    period: "月",
    description: "适合小型网吧（1-3 个场景）",
    features: [
      "实时数据仪表板",
      "基础会员管理",
      "设备监控告警",
      "月度分析报告",
      "邮件客服支持",
    ],
    cta: "申请试用",
  },
  {
    name: "专业版",
    price: "1999",
    period: "月",
    description: "适合中型网吧（4-10 个场景）",
    features: [
      "全部启航版功能",
      "AI 精准营销工具",
      "收益优化引擎",
      "定制报表分析",
      "优先技术支持",
      "API 接口开放",
    ],
    cta: "申请试用",
    featured: true,
  },
  {
    name: "企业版",
    price: "定制",
    period: "",
    description: "适合大型连锁网吧（10+ 场景）",
    features: [
      "全部功能定制",
      "多场景统一管理",
      "企业级安全认证",
      "专属客服团队",
      "数据隐私保护",
      "技术顾问服务",
    ],
    cta: "联系销售",
  },
];

// 试用申请表单
export const TRIAL_FORM = {
  title: "申请 MOII 店长版免费试用",
  description: "填写信息后，我们会在 24 小时内与您联系，安排产品演示。",
  fields: [
    {
      name: "name",
      label: "您的姓名",
      type: "text",
      placeholder: "例：李老板",
      required: true,
    },
    {
      name: "shop_name",
      label: "网吧名称",
      type: "text",
      placeholder: "例：电竞梦工厂",
      required: true,
    },
    {
      name: "phone",
      label: "联系电话",
      type: "tel",
      placeholder: "例：138XXXX0000",
      required: true,
    },
    {
      name: "city",
      label: "所在城市",
      type: "text",
      placeholder: "例：北京市",
      required: false,
    },
    {
      name: "note",
      label: "附加信息（可选）",
      type: "textarea",
      placeholder: "告诉我们您的需求、关注点、现有系统情况等...",
      required: false,
    },
  ],
  submitText: "提交申请",
  successMessage: "✨ 申请已提交！我们会在 24 小时内与您联系。",
  errorMessage: "❌ 提交失败，请检查网络后重试。",
};

// 视频配置
export const VIDEO = {
  title: "产品演示视频",
  description: "3 分钟快速了解 MOII 店长版的核心功能",
  placeholder: "https://www.youtube.com/embed/YOUR_VIDEO_ID",
  // 也可用 B 站链接或本地视频
};

// FAQ
export const FAQ = [
  {
    q: "MOII 店长版如何保证数据安全？",
    a: "我们采用企业级加密传输、定期安全审计、ISO27001 认证等措施，确保您的数据安全。所有数据存储在云端，支持自动备份和灾难恢复。",
  },
  {
    q: "试用期间有限制吗？",
    a: "试用期为 30 天，功能完全无限制。期间可以创建无限制的数据、邀请团队成员。无需绑定信用卡。",
  },
  {
    q: "支持对接现有系统吗？",
    a: "支持。我们提供开放的 API 接口，可以与您现有的收费系统、会员系统无缝对接。专业版及以上享受 API 开放权限。",
  },
  {
    q: "如何获得技术支持？",
    a: "我们提供多渠道支持：在线聊天客服、邮件支持、专业版及以上享受电话支持。响应时间通常在 1 小时内。",
  },
];

// 信任指标 TrustBar
export const TRUST_METRICS = [
  { number: "500+", label: "网吧在用" },
  { number: "30%", label: "平均增收" },
  { number: "6", label: "核心功能" },
  { number: "24h", label: "账户开通" },
];

// 客户见证 Testimonials
export const TESTIMONIALS = [
  {
    name: "李老板",
    title: "电竞梦工厂 店长",
    quote: "用了 MOII 以后，场景营收提升了 35%，管理效率提高了 3 倍。真的是店长的好帮手！",
    avatar: "李",
    bgColor: "bg-blue-500",
  },
  {
    name: "王女士",
    title: "网吧联盟 运营经理",
    quote: "自动排班功能省掉了我每周 5 小时的人工操作，AI 客服接待率达 95%，降本增效效果显著。",
    avatar: "王",
    bgColor: "bg-violet-500",
  },
  {
    name: "张总",
    title: "连锁网吧 品牌方",
    quote: "MOII 的数据分析帮我们发现了隐藏的营收机会，跨店对标功能让运营更科学。强烈推荐！",
    avatar: "张",
    bgColor: "bg-cyan-500",
  },
  {
    name: "陈店长",
    title: "旗舰网吧 店长",
    quote: "会员续费率从 60% 提升到 82%，全靠智能提醒和精准营销。MOII 真的值得信赖。",
    avatar: "陈",
    bgColor: "bg-gold-500",
  },
];

// ROI 计算器配置
export const ROI_CALCULATOR = {
  title: "计算您的投资回报",
  description: "输入网吧座位数，查看如何通过 MOII 降低运营成本、提升收入",

  // 预设方案
  presets: [
    {
      seats: 20,
      label: "小型网吧 (20座)",
      dailyRevenue: 3000,
    },
    {
      seats: 50,
      label: "中型网吧 (50座)",
      dailyRevenue: 7500,
    },
    {
      seats: 100,
      label: "大型网吧 (100座)",
      dailyRevenue: 15000,
    },
  ],

  // 计算参数
  params: {
    // 成本节省：人力成本 10人 → 3人，月薪 3500，月节省 = (10-3) × 3500 = 24500
    laborCostPerMonth: 24500,
    // 时间节省：管理人员从 10 小时/天 → 3 小时/天，月工作 20 天，月节省 = (10-3) × 20 = 140 小时
    monthlyHoursSaved: 140,
    hourlyRate: 100, // 按 100/小时计算节省时间价值
    // 收入增长：通过智能定价、营销等，增收 3-5%，取平均 4%
    revenueGrowthRate: 0.04,
  },
};

// CTA 行动呼吁
export const CTA_BAND = {
  title: "立即开始 AI 驱动的运营之旅",
  description: "30 天免费试用，无需信用卡，享受全部功能。",
  cta: "申请试用",
};
