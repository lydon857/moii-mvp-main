// MOII mock data for demo
export const MOII_DATA = {
  user: {
    name: "砚白",
    title: "霓虹常驻",
    rank: "钻石 III",
    avatar: "YB",
    balance: 286.5,
    points: 12840,
    vip: "Obsidian",
    hoursThisMonth: 47.5,
  },
  currentSession: {
    seat: "A-07",
    zone: "静谧区",
    game: "VALORANT",
    started: "19:42",
    elapsed: "2h 14m",
    rig: "RTX 5090 · 240Hz · Cherry 黑轴",
  },
  zones: [
    { id: "A", name: "静谧区", density: 0.42, total: 24, free: 14 },
    { id: "B", name: "开黑区", density: 0.88, total: 32, free: 4 },
    { id: "C", name: "旗舰包房", density: 0.66, total: 8, free: 3 },
    { id: "D", name: "观赛吧", density: 0.30, total: 16, free: 11 },
    { id: "E", name: "陪练台", density: 0.75, total: 12, free: 3 },
  ],
  matches: [
    { id: 1, game: "CS2", result: "胜", score: "16-12", kda: "28/19/5", mvp: true, time: "昨天 23:12", map: "Mirage", source: "api" },
    { id: 2, game: "Dota2", result: "胜", score: "—", kda: "9/3/18", mvp: false, time: "昨天 22:01", map: "天辉胜", source: "api" },
    { id: 3, game: "王者荣耀", result: "负", score: "—", kda: "6/8/11", mvp: false, time: "昨天 20:44", map: "王者峡谷", source: "cv" },
    { id: 4, game: "和平精英", result: "胜", score: "吃鸡", kda: "7 击杀", mvp: true, time: "前天 22:18", map: "艾伦格", source: "cv" },
  ],
  sources: {
    api: { label: "官方 API", icon: "✓" },
    mobile: { label: "官方 App 授权", icon: "✓" },
    cv: { label: "本店 AI 识别", icon: "◎" },
    voice: { label: "管家记录", icon: "◇" },
  },
  menu: [
    { cat: "咖啡", items: [
      { id: "m1", name: "黑咖 · 冷萃", price: 28, tag: "提神" },
      { id: "m2", name: "燕麦拿铁", price: 32, tag: "招牌" },
      { id: "m3", name: "澳白", price: 30 },
    ]},
    { cat: "能量", items: [
      { id: "m4", name: "魔爪 · 白魔", price: 18 },
      { id: "m5", name: "Red Bull", price: 20 },
      { id: "m6", name: "电解质气泡水", price: 22, tag: "低糖" },
    ]},
    { cat: "轻食", items: [
      { id: "m7", name: "鸡肉卷", price: 38 },
      { id: "m8", name: "烟熏三文治", price: 42 },
      { id: "m9", name: "薯角 · 海苔", price: 24, tag: "热门" },
    ]},
  ],
  happening: [
    { id: "h1", kind: "live", title: "观赛吧 · CS2 Major 成都站", sub: "D 区大屏 · 现在 26 人在看", cta: "过去看" },
    { id: "h2", kind: "squad", title: "5v5 开黑夜 正在组队", sub: "B 区 · 还缺 2 人 · 今晚 22:30", cta: "加入" },
    { id: "h3", kind: "pro", title: "Sanction 教练刚上线", sub: "不朽 · VALORANT · 今晚有一个空档", cta: "预约" },
  ],
  billing: {
    balance: 286.5,
    rate: 38,
    hoursLeft: 7.5,
    vipPerks: ["每日免费键鼠清洁", "优先机位保留", "专属技师通道", "生日翻倍积分"],
  },
  services: [
    { id: "s1", cat: "外设护理", items: [
      { id: "sv1", name: "键鼠深度清洁", eta: "5 分钟", price: 0, vip: true, desc: "紫外线 + 酒精 · 换原厂键帽" },
      { id: "sv2", name: "耳机海绵替换", eta: "2 分钟", price: 0, vip: true },
      { id: "sv3", name: "鼠标垫更换", eta: "即时", price: 0 },
    ]},
    { id: "s2", cat: "座区服务", items: [
      { id: "sv4", name: "呼叫技师到位", eta: "即时", price: 0 },
      { id: "sv5", name: "送热毛巾", eta: "3 分钟", price: 0, vip: true },
      { id: "sv6", name: "颈椎按摩枕", eta: "2 分钟", price: 0 },
    ]},
  ],
  teammates: [
    { id: "p1", name: "Echo_07", rank: "钻石 II", game: "VALORANT", seat: "B-12", note: "缺一个点位手", avatar: "EC" },
    { id: "p2", name: "刀刀刀", rank: "钻石 IV", game: "VALORANT", seat: "B-03", note: "双排上分，会报点", avatar: "刀刀" },
    { id: "p3", name: "Nova", rank: "大师", game: "CS2", seat: "C-02", note: "找 IGL", avatar: "NO" },
  ],
  tournaments: [
    { id: "t1", name: "MOII 城市杯 · VALORANT", date: "04·28", prize: "¥12,000", status: "报名中", slots: "14/16" },
    { id: "t2", name: "周五开黑夜 · 5v5", date: "04·26", prize: "会员月卡", status: "报名中", slots: "7/10" },
    { id: "t3", name: "CS2 Premier 模拟赛", date: "05·02", prize: "外设礼盒", status: "即将开放", slots: "—" },
  ],
  coaches: [
    { id: "c1", name: "Sanction", tag: "VALORANT · 不朽", price: 180, rating: 4.9, avail: "今晚 21:00" },
    { id: "c2", name: "Yuki.", tag: "LOL · 大师", price: 120, rating: 4.8, avail: "明天 14:00" },
    { id: "c3", name: "Dust.II", tag: "CS2 · 全球精英", price: 200, rating: 5.0, avail: "今晚 23:00" },
  ],
}
