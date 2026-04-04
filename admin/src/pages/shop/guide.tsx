import { useState } from "react";
import { Header } from "@/components/layout/header";

type Section = "qq" | "dashboard" | "devices" | "menu" | "knowledge" | "ai" | "faq";

interface GuideItem {
  id: Section;
  icon: string;
  title: string;
  subtitle: string;
}

const sections: GuideItem[] = [
  { id: "qq", icon: "smart_toy", title: "QQ 机器人接入", subtitle: "让顾客通过 QQ 和 AI 助手对话" },
  { id: "dashboard", icon: "dashboard", title: "仪表盘使用", subtitle: "查看实时经营数据" },
  { id: "devices", icon: "computer", title: "设备管理", subtitle: "监控和维护电脑设备" },
  { id: "menu", icon: "restaurant", title: "菜单管理", subtitle: "管理商品和餐饮" },
  { id: "knowledge", icon: "menu_book", title: "知识库管理", subtitle: "维护 AI 助手的知识内容" },
  { id: "ai", icon: "psychology", title: "AI 经营助手", subtitle: "用 AI 助手辅助日常运营" },
  { id: "faq", icon: "help", title: "常见问题", subtitle: "常见问题解答" },
];

const content: Record<Section, { title: string; blocks: { heading: string; body: string }[] }> = {
  qq: {
    title: "QQ 机器人接入指南",
    blocks: [
      {
        heading: "第一步：获取机器人 QQ 号",
        body: `你需要准备一个 QQ 号专门用作机器人账号。建议：
• 注册一个新的 QQ 号，不要用私人号
• 设置头像和昵称（如"XX电竞馆MOII小助手"），让顾客一眼认出
• 完成基本的安全验证，避免被风控`,
      },
      {
        heading: "第二步：在管理后台配置",
        body: `进入「设置」页面，找到顶部的「QQ 机器人接入」区域：
1. 填入机器人 QQ 号
2. 填入机器人名称（顾客看到的称呼）
3. 填入门店 QQ 群号（多个用逗号分隔）
4. 点击「保存并启用」`,
      },
      {
        heading: "第三步：启动 go-cqhttp",
        body: `go-cqhttp 是连接 QQ 的桥梁，需要在服务器上运行：
1. 从 GitHub 下载 go-cqhttp（找运维同事协助）
2. 首次启动会弹出二维码，用机器人 QQ 号扫码登录
3. 登录成功后机器人即上线

如果你的门店由平台统一部署，可以联系平台运营帮你完成这一步。`,
      },
      {
        heading: "第四步：让顾客用起来",
        body: `配置保存后，设置页会自动生成「顾客引导页」链接：
• 复制链接 → 设为每台电脑的桌面快捷方式
• 或将链接生成二维码 → 打印贴在桌面上
• 顾客扫码/打开链接后可以看到机器人 QQ 号，一键添加好友

顾客添加好友后，发送任何消息即可和 AI 助手对话。
在群里 @机器人名称 也可以触发回复。`,
      },
      {
        heading: "触发规则说明",
        body: `• 私聊：顾客私聊机器人，任何消息都会响应
• 群聊：需要 @机器人，或消息以机器人名称/小助手/AI 开头
• 不在配置群列表里的群，机器人不会响应（避免打扰）`,
      },
    ],
  },
  dashboard: {
    title: "仪表盘使用指南",
    blocks: [
      {
        heading: "KPI 卡片",
        body: `仪表盘顶部 4 个卡片展示核心指标：
• 上座率：当前有多少机位在使用，百分比越高说明生意越好
• 今日营收：截至当前的总收入，包含上网费和餐饮
• AI 对话量：今天 AI 助手处理了多少次顾客对话
• 故障工单：当前未解决的设备故障数量，红色表示需要关注`,
      },
      {
        heading: "小时上座率图表",
        body: `折线图展示今天每个小时的上座率变化：
• 可以看出哪些时段是高峰期
• 帮助你安排人手和备货
• 建议结合历史数据判断趋势`,
      },
      {
        heading: "营收构成图",
        body: `饼图展示营收来源分布：
• 上网费、餐饮收入各占多少
• 如果餐饮占比过低，可以考虑增加商品种类或促销`,
      },
    ],
  },
  devices: {
    title: "设备管理指南",
    blocks: [
      {
        heading: "PC 网格图",
        body: `设备管理页面用色块展示所有电脑的状态：
• 🟢 绿色 = 空闲可用
• 🔵 蓝色 = 正在使用
• 🔴 红色 = 故障
• ⚫ 灰色 = 离线

点击任意 PC 可查看详细信息（CPU、内存、当前用户等）。`,
      },
      {
        heading: "故障处理流程",
        body: `发现故障设备时：
1. 在网格图中点击红色的 PC 查看故障详情
2. 记录故障现象（蓝屏、断网、硬件损坏等）
3. 安排维修人员处理
4. 处理完成后在系统中更新状态

建议每天营业前检查一次设备状态，及时发现离线设备。`,
      },
      {
        heading: "日常维护建议",
        body: `• 每周重启一次所有设备，清理缓存
• 关注 CPU 和内存使用率异常的设备，可能是散热或硬件老化
• 备足常用配件（鼠标、键盘、网线），故障时快速更换`,
      },
    ],
  },
  menu: {
    title: "菜单管理指南",
    blocks: [
      {
        heading: "商品管理",
        body: `菜单页面展示所有在售商品，支持分类筛选：
• 饮料、食品、零食等分类 Tab 快速切换
• 每个商品显示名称、价格、分类和上架状态
• 热销标签自动标注高销量商品`,
      },
      {
        heading: "上下架操作",
        body: `• 点击商品行的开关可以快速上架/下架
• 下架后 AI 助手不会再推荐该商品
• 临时缺货时建议先下架，补货后再上架
• 修改价格后 AI 助手会自动使用新价格`,
      },
      {
        heading: "和 AI 助手的联动",
        body: `菜单数据会同步给 AI 助手：
• 顾客问"有什么吃的"时，AI 会推荐在架商品
• 顾客点单时，AI 会按当前价格计算
• 热销商品会被优先推荐`,
      },
    ],
  },
  knowledge: {
    title: "知识库管理指南",
    blocks: [
      {
        heading: "什么是知识库",
        body: `知识库是 AI 助手的"大脑"，决定了它能回答哪些问题：
• 游戏知识：热门游戏的介绍、配置要求、新手攻略
• 常见问题：WiFi 密码、收费标准、营业时间等门店信息
• 你可以随时添加、修改知识内容`,
      },
      {
        heading: "如何更新知识",
        body: `在知识库页面：
1. 选择分类（游戏 / FAQ）
2. 找到要编辑的条目，点击「编辑」
3. 修改内容后保存

建议定期更新：
• 有新游戏上线时，添加游戏信息
• 门店信息变更时（价格、时间等），及时更新 FAQ
• 遇到 AI 回答不准的问题，补充到知识库`,
      },
    ],
  },
  ai: {
    title: "AI 经营助手使用指南",
    blocks: [
      {
        heading: "怎么打开",
        body: `管理后台右下角有一个紫色的 🤖 按钮，点击展开 AI 助手面板。
支持直接输入问题，也可以使用快捷按钮：
• 今日营收 — 快速查看收入情况
• 上座率 — 查看当前和趋势
• 设备状态 — 检查故障设备
• 生成日报 — 一键生成经营报表`,
      },
      {
        heading: "可以问什么",
        body: `AI 助手可以帮你做这些事：

📊 经营分析
• "今天营收和昨天比怎么样？"
• "这周哪天生意最好？"
• "下午的上座率趋势"

🖥️ 设备监控
• "有哪些设备故障了？"
• "待处理的告警有哪些？"

🏆 商品分析
• "今天卖得最好的是什么？"
• "本周热销排行"

📋 生成报表
• "帮我生成今日经营日报"
• "出一份本周经营周报"`,
      },
      {
        heading: "使用技巧",
        body: `• 问题尽量具体，比如"今天营收"比"情况怎么样"效果更好
• AI 会自动调用数据工具获取实时数据，不是凭空编造
• 多轮对话有上下文记忆，可以追问"和上周比呢？"
• 每天早上开店前，让 AI 生成一份日报，快速掌握状态`,
      },
    ],
  },
  faq: {
    title: "常见问题",
    blocks: [
      {
        heading: "QQ 机器人没有响应怎么办？",
        body: `排查步骤：
1. 确认 go-cqhttp 是否在运行（看服务器终端有没有报错）
2. 确认机器人 QQ 号是否在线（用另一个 QQ 查看在线状态）
3. 群聊需要 @机器人才会响应，确认是否正确 @了
4. 检查管理后台设置中的群号是否填写正确
5. 如果以上都没问题，联系平台运维检查服务状态`,
      },
      {
        heading: "AI 回答的内容不准确怎么办？",
        body: `• 如果是门店信息错误（价格、时间等）→ 去「设置」页更新门店信息
• 如果是游戏/FAQ 内容错误 → 去「知识库」页修改对应条目
• 如果是理解能力问题（答非所问）→ 反馈给平台运维，我们会优化模型和提示词`,
      },
      {
        heading: "仪表盘数据不更新？",
        body: `当前 MVP 版本使用模拟数据展示界面效果。
正式部署后会对接真实的计费系统和设备监控，数据将实时更新。
如果正式环境数据不更新，检查后端 API 服务是否正常运行。`,
      },
      {
        heading: "如何修改登录密码？",
        body: `当前 MVP 版本使用演示凭据登录（admin / shop1）。
正式版将接入认证系统，届时可在「设置」页面修改密码。`,
      },
      {
        heading: "可以同时管理多个门店吗？",
        body: `可以。平台管理端（登录时选择"平台管理"角色）可以查看和管理所有门店。
店长账号只能看到自己负责的门店数据。`,
      },
      {
        heading: "顾客的对话记录在哪里看？",
        body: `在「对话日志」页面可以查看所有 AI 助手与顾客的对话记录：
• 支持按技能分类筛选（计费、点单、游戏、报修等）
• 可以看到每条对话的满意度评分
• 用于了解顾客需求和优化 AI 服务质量`,
      },
      {
        heading: "如何联系平台技术支持？",
        body: `• 工作时间：通过管理后台的 AI 助手提问
• 紧急故障：联系平台运维微信群
• 功能建议：发送到 feedback@MOII.com`,
      },
    ],
  },
};

export default function GuidePage() {
  const [active, setActive] = useState<Section>("qq");
  const current = content[active];

  return (
    <div className="pb-8">
      <Header title="操作指南" subtitle="使用帮助和常见问题" />

      <div className="px-8">
        <div className="flex gap-6">
          {/* 左侧目录 */}
          <div className="w-56 shrink-0 space-y-1">
            {sections.map((s) => (
              <button
                key={s.id}
                onClick={() => setActive(s.id)}
                className={`w-full flex items-center gap-3 rounded-xl px-3 py-3 text-left transition-all ${
                  active === s.id
                    ? "primary-gradient text-white shadow-lg shadow-[#6366F1]/20"
                    : "text-on-surface-variant hover:bg-surface-mid"
                }`}
              >
                <span
                  className="material-symbols-outlined text-[20px]"
                  style={{
                    fontVariationSettings: active === s.id ? "'FILL' 1, 'wght' 400" : "'FILL' 0, 'wght' 400",
                  }}
                >
                  {s.icon}
                </span>
                <div>
                  <div className="text-sm font-bold">{s.title}</div>
                  <div className={`text-[10px] ${active === s.id ? "text-white/60" : "text-on-surface-variant/60"}`}>
                    {s.subtitle}
                  </div>
                </div>
              </button>
            ))}
          </div>

          {/* 右侧内容 */}
          <div className="flex-1">
            <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-8">
              <h2 className="mb-6 text-lg font-black text-on-surface">{current.title}</h2>

              <div className="space-y-6">
                {current.blocks.map((block, i) => (
                  <div key={i}>
                    <h3 className="mb-2 flex items-center gap-2 text-sm font-bold text-primary">
                      <span className="flex h-5 w-5 items-center justify-center rounded-full bg-primary/15 text-[10px] font-bold text-primary">
                        {i + 1}
                      </span>
                      {block.heading}
                    </h3>
                    <div className="whitespace-pre-line text-sm leading-relaxed text-on-surface-variant">
                      {block.body}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
