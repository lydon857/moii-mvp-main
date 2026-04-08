# MOOI Desktop Pet — 项目文档

## 项目概述

MOOI Desktop Pet 是一个基于 Qt 6 的桌面宠物应用，核心功能是在桌面右下角展示一只可交互的像素猫，并通过 Dify AI 平台提供对话、时间管理、网吧场景集成等功能。

- **应用 ID:** `com.mooi.desktoppet`
- **语言:** C++17 + Qt 6.10.0+
- **目标平台:** Windows / macOS / Linux

---

## 目录结构

```
desktop-pet/
├── CMakeLists.txt
├── src/
│   ├── main.cpp
│   ├── petwidget.h / petwidget.cpp       # 主窗口，宠物逻辑
│   ├── petanimation.h / petanimation.cpp  # 精灵动画管理
│   ├── chatdialog.h / chatdialog.cpp      # 对话面板 + AI 流式展示
│   ├── minibar.h / minibar.cpp            # 右上角状态栏
│   ├── lockscreen.h / lockscreen.cpp      # 锁屏休息界面
│   ├── alertbubble.h / alertbubble.cpp    # 时间/状态警告气泡
│   ├── speechbubble.h / speechbubble.cpp  # 宠物对话气泡
│   ├── gameoverlay.h / gameoverlay.cpp    # 游戏全屏 HUD
│   └── agentclient.h / agentclient.cpp    # Dify API HTTP 客户端
└── resources/
    ├── resources.qrc
    └── sprites/                           # 54 张精灵图 (9 状态 × 6 帧)
```

---

## 架构总览

```
main.cpp
  └── PetWidget (主窗口)
        ├── PetAnimation          精灵帧管理
        ├── MiniBar               右上角状态条
        ├── LockScreen            全屏锁屏
        ├── AlertBubble           警告气泡
        ├── SpeechBubble          宠物说话气泡
        ├── GameOverlay           游戏 HUD 浮条
        └── ChatDialog            AI 对话面板
              ├── FeedItem[]      消息列表项
              ├── VoiceButton     麦克风按钮
              └── AgentClient     → Dify 后端 (SSE 流)
```

---

## 核心模块说明

### PetWidget — 主窗口

- 160×140px 无边框透明窗口，固定在屏幕右下角，始终置顶
- 管理宠物的 7 种状态：Idle / Sitting / Blinking / Stretching / Grooming / Pawing / Sleeping
- 动画帧率：10 FPS（100ms 定时器）
- 超过约 2 分钟无操作自动切换到 Sleep 状态
- 左键打开对话，右键弹出操作菜单（站起来、坐下、眨眼…）
- 内置 192 分钟倒计时（网吧场景），到 30/10 分钟时触发警报
- 每 3-6 分钟随机触发一条主动消息（SpeechBubble）

### PetAnimation — 精灵动画

- 从 Qt 资源系统加载精灵图：`:/sprites/{prefix}_{000-005}.png`
- 9 个动画状态，每个 6 帧
- `advance()` 推进帧索引，`currentFrame()` 返回当前 QPixmap

### ChatDialog — 对话面板

- 480×720px 浮动窗口，支持拖拽移动
- 首次打开时播放 Boot 序列动画（模拟系统初始化，约 4-6 秒）
- 支持文字 / 语音两种输入模式切换
- FeedItem 支持 10 种消息类型：AgentStatus / AgentThinking / AgentReply / UserMessage / UserVoice / ActionCard / SessionCard / ToolCall / ContextRecall / ChainStep
- 流式展示：逐字符打字机效果（40ms/字）
- 底部快捷操作：锁屏 / 充值 / 游戏 / 点餐 / 状态

### AgentClient — Dify API 客户端

- 通过 HTTP POST 向 Dify `/v1/chat-messages` 接口发送请求
- 响应为 SSE 流，逐事件解析：`message` / `agent_message` / `message_end` / `error`
- 自动维护 `conversation_id` 实现多轮对话
- 信号：
  - `tokenReceived(QString)` — 每个流式 token
  - `replyFinished(QString)` — 完整回复
  - `errorOccurred(QString)` — 错误信息

### MiniBar — 状态栏

- 260×40px 胶囊形窗口，置于屏幕右上角
- 展示：剩余时长 / Ping / AI 状态点
- 数值颜色：绿(良好) / 黄(警告) / 红(紧急)
- 悬停不透明，普通状态 60% 透明度，支持拖拽

### LockScreen — 锁屏

- 全屏覆盖层，400ms 淡入淡出
- 显示当前时间与剩余会话时长
- 点击任意位置 / 按键解锁

### AlertBubble — 警告气泡

- 260×56px，3 个级别：Info(蓝) / Warning(黄) / Urgent(红)
- 普通 5s、紧急 8s 后自动消失，可手动点击关闭
- OutBack 弹性弹出动画

### SpeechBubble — 宠物气泡

- 240×70px，深色渐变背景
- 逐字符流式显示，含光标闪烁
- 默认 5s 后自动消失

### GameOverlay — 游戏 HUD

- 320×36px 细条，固定在屏幕顶部居中，始终置顶
- 展示：AI 状态 / MOOI 标识 / Ping / 剩余时间 / 快捷键提示
- 支持 Toast 通知（高度从 36px 扩展至 72px）

---

## 构建配置

### 依赖

| 依赖 | 版本要求 |
|------|---------|
| Qt | 6.10.0+ |
| CMake | 3.16+ |
| C++ 标准 | C++17 |
| Qt 模块 | Core / Gui / Widgets / Network |

### 编译

```bash
cmake -B cmake-build-release -DCMAKE_BUILD_TYPE=Release
cmake --build cmake-build-release --target DesktopPet
```

Windows MSVC 需加：`-DCMAKE_CXX_FLAGS="/utf-8"`（已在 CMake 中配置 `-utf-8`）

---

## 运行时配置

应用通过环境变量读取 Dify 配置：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `DIFY_ENDPOINT` | `http://localhost/v1/chat-messages` | Dify 接口地址 |
| `DIFY_API_KEY` | _(空)_ | Bearer Token，必填 |

---

## 精灵图规范

| 状态 | 前缀 | 帧数 |
|------|------|------|
| 待机 | `idle` | 6 |
| 行走 | `walk` | 6 |
| 奔跑 | `run` | 6 |
| 坐下 | `sit` | 6 |
| 眨眼 | `blink` | 6 |
| 伸懒腰 | `stretch` | 6 |
| 舔毛 | `groom` | 6 |
| 睡觉 | `sleep` | 6 |
| 招手 | `paw` | 6 |

文件命名格式：`{prefix}_{帧序号:03d}.png`，例如 `idle_000.png`

---

## 已知问题 / 待办

- [ ] 语音输入（VoiceButton）UI 已完成，STT 接入尚未实现
- [ ] GameOverlay 热键 `⌘M` 仅作展示，实际全局快捷键未注册
- [ ] `DIFY_API_KEY` 若为空会直接报错，缺少引导配置流程
- [ ] 会话时长 192 分钟硬编码，应改为可配置
