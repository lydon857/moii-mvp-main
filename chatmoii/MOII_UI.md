# MOII UI 组件说明

## 整体架构

```
路由 (src/router/index.js)
├── /          → MoiiShell.vue（新主界面）
├── /voice     → VoiceAssistant.vue（旧语音界面，保留）
└── /chat      → TextInputPanel.vue（旧文字界面，保留）
```

浏览器访问 `/#/` 进入新 MOII Shell，`/#/voice` 和 `/#/chat` 可回到旧界面。

---

## 全局样式 & Design Tokens

**文件：** `src/App.vue`

在 `:root` 中定义了 MOII 设计令牌（CSS 变量），所有组件通过 `var(--moii-xxx)` 引用：

| 变量 | 用途 |
|------|------|
| `--moii-bg0` `#05070B` | 最深背景 |
| `--moii-bg1` `#0C1017` | 次层背景（侧边栏、输入栏） |
| `--moii-bg2` `#141A24` | 卡片背景 |
| `--moii-bg3` `#1C2432` | 按钮、控件背景 |
| `--moii-line` | 细分割线 `rgba(255,255,255,0.07)` |
| `--moii-line-strong` | 粗分割线 `rgba(255,255,255,0.14)` |
| `--moii-text0` | 主文字 `#E6ECF3` |
| `--moii-text1` | 次文字 `#8892A6` |
| `--moii-text2` | 弱文字 `#4A5468` |
| `--moii-accent` | 霓虹青强调色 `oklch(82% 0.16 195)` |
| `--moii-danger` | 危险/红色 `oklch(68% 0.22 25)` |
| `--moii-font-ui` | UI 字体（Noto Sans SC 系列） |
| `--moii-font-mono` | 等宽字体（JetBrains Mono 系列） |

---

## Mock 数据

**文件：** `src/data/moiiData.js`

导出 `MOII_DATA` 对象，包含所有演示用假数据：

| 字段 | 内容 |
|------|------|
| `user` | 用户信息：昵称、段位、余额、积分、VIP 等级 |
| `currentSession` | 当前在店会话：座位号、区域、游戏、硬件配置、时长 |
| `zones` | 场馆各区客流密度（A-E 区） |
| `matches` | 近期对局记录（游戏、KDA、数据来源） |
| `sources` | 数据来源类型定义（官方 API / AI 识别等） |
| `menu` | 点单菜单（咖啡、能量、轻食三类） |
| `happening` | 场内实时动态（观赛、组队、教练上线） |
| `billing` | 账户余额、费率、VIP 权益 |
| `services` | 管家服务列表（外设护理、座区服务） |
| `teammates` | 店内正在找队友的玩家 |
| `tournaments` | 赛事列表（报名状态、席位进度） |
| `coaches` | 陪练教练（价格、评分、档期） |

---

## 组件详解

### MoiiShell.vue — 主壳体

**文件：** `src/components/MoiiShell.vue`

整个应用的外壳框架，负责：
- **顶部标题栏：** MOII Logo + 名称 + 管家模式标签 + ONLINE 状态徽章 + 放大/关闭按钮
- **左侧 Tab 侧边栏：** 6 个导航 Tab（对话、战绩、场内、管家、点单、我的），点单和我的带 `8+` 角标
- **中间内容区：** 根据当前选中 Tab 动态渲染对应 View 组件
- **底部 Footer：** 店铺信息 + 快捷键提示

Tab 切换通过 `ref(tab)` 控制，`v-if` 条件渲染各子 View。

---

### MoiiChatView.vue — 对话 Tab

**文件：** `src/components/MoiiChatView.vue`

**功能：** 这是核心功能页面，集成了真实的 AI 对话能力。

- **接入的 API：** `streamChat`（流式对话）、`transcribeAudio`（语音转文字）
- **接入的 composable：** `useRecorder`（录音）、`useQtBridge`（Qt ASR 唤醒）
- **布局：**
  - 顶部：当前会话时间 + 历史按钮
  - 消息区：用户气泡（右侧青色）、AI 气泡（左侧深灰 + M 头像），支持流式打字光标
  - 快捷操作：三个预设问题胶囊按钮
  - 输入栏：麦克风按钮 + 拍照按钮 + 文字输入框 + 发送按钮

**关键变量：**
- `messages` — 消息数组 `[{ id, role, time, content, loading, error }]`
- `input` — 输入框文字
- `listening` — 是否正在录音
- `isStreaming` — 是否正在接收 AI 流式回复
- `conversationId` — 对话 ID，用于多轮对话

---

### MoiiStatsView.vue — 战绩 Tab

**文件：** `src/components/MoiiStatsView.vue`

**功能：** 展示跨游戏战绩数据（纯展示，mock 数据）。

- **布局：**
  - 顶部：月度综合胜率大数字 + 环比变化
  - SVG 折线图（sparkline）
  - 三个数据卡片（爆头率、首杀率、ADR）
  - 三个子 Tab：
    - **最近对局：** 对局列表卡片（竖线标识胜/负 + 游戏名 + 地图 + MVP 标签 + 数据来源徽章 + KDA + 回放按钮）
    - **数据来源：** 场馆级采集说明卡
    - **AI 复盘：** 管家观察（优势、机会点、建议）

---

### MoiiMapView.vue — 场内 Tab

**文件：** `src/components/MoiiMapView.vue`

**功能：** 场馆内实时雷达（纯展示，mock 数据）。

- **布局：**
  - 顶部：当前座位位置 + 在线时长 pill
  - 四个子 Tab：动态 / 朋友 / 邻座 / 换位
  - **动态 Tab（已实现）：**
    - 此刻正在发生：事件卡片列表（观赛/组队/教练上线）
    - 各区客流：进度条 + 百分比，当前所在区高亮，>75% 标红
  - 朋友/邻座/换位 Tab：目前显示 placeholder

---

### MoiiConciergeView.vue — 管家 Tab

**文件：** `src/components/MoiiConciergeView.vue`

**功能：** 账户管理 + VIP 权益 + 服务呼叫（纯展示，mock 数据）。

- **布局：**
  - 余额区：大数字余额 + 续费建议 pill + 费率说明
  - 充值按钮：语音充值（primary）+ 扫码充值（ghost）
  - 快捷金额：¥100 / ¥300 / ¥500 / ¥1000
  - VIP 权益卡片：OBSIDIAN 会员 4 项权益（2x2 网格）
  - 服务列表：按分类（外设护理、座区服务），每项有呼叫按钮，点击后变为"已呼叫"状态

---

### MoiiOrderView.vue — 点单 Tab

**文件：** `src/components/MoiiOrderView.vue`

**功能：** 菜单浏览 + 购物车（纯展示，mock 数据）。

- **布局：**
  - 顶部：送达机位号 + 预计时间
  - 8+ 集成标识：说明 MOII 只代下单
  - 左侧分类导航栏：咖啡 / 能量 / 轻食（竖排，选中项左边框高亮）
  - 右侧商品列表：名称 + 标签 pill + 价格 + 加减按钮
  - 底部结算栏：商品数量 + 总价 + 下单按钮

**关键变量：**
- `cart` — reactive 对象 `{ itemId: quantity }`
- `activeCat` — 当前选中分类索引
- `total` / `count` — computed 计算总价和总数

---

### MoiiProfileView.vue — 我的 Tab

**文件：** `src/components/MoiiProfileView.vue`

**功能：** 用户档案 + 社交功能（纯展示，mock 数据）。

- **布局：**
  - 顶部：用户头像（渐变方块）+ 昵称 + VIP 标签 + 段位
  - 账户三卡片：余额 / 积分 / 本月时长
  - 当前会话卡片：游戏 + 座位 + 硬件配置 + 在线时长
  - 四个子 Tab：
    - **我的：** 管家备忘录入口 + 优惠券/账单/通知偏好菜单行
    - **找队友：** 队友卡片（头像 + 昵称 + 段位 pill + 游戏座位 + 邀请按钮）
    - **赛事：** 赛事卡片（名称 + 奖池 + 状态 pill + 席位进度条 + 报名按钮）
    - **陪练：** 教练卡片（姓名 + 评分 + 游戏段位 + 档期 + 价格 + 预约按钮）

---

## 旧组件（保留未删）

| 文件 | 说明 |
|------|------|
| `VoiceAssistant.vue` | 旧语音助手全屏界面（大麦克风按钮），通过 `/#/voice` 访问 |
| `TextInputPanel.vue` | 旧文字指令面板（⌘ 输入 + 快捷指令），通过 `/#/chat` 访问 |
| `ChatHeader.vue` | 旧聊天头部（白色主题），当前未使用 |
| `ChatInput.vue` | 旧聊天输入组件，当前未使用 |
| `ChatMessages.vue` | 旧消息列表组件，当前未使用 |
| `ServerConfigPanel.vue` | 服务配置面板，当前未使用 |

---

## 修改指引

如果你需要修改某个 Tab 的 UI，直接把这个文件发给我并说明要改什么即可。常见改动：

- **改颜色/间距：** 修改对应组件 `<style scoped>` 里的 CSS
- **改 mock 数据：** 修改 `src/data/moiiData.js`
- **加新 Tab：** 在 `MoiiShell.vue` 的 `TABS` 数组加项 + 创建新 View 组件
- **接真实 API：** 参考 `MoiiChatView.vue` 如何调用 `streamChat`，在其他 View 中替换 mock 数据
