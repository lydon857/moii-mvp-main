# MOOI Desktop Pet — 项目文档

## 项目概述

MOOI Desktop Pet 是一个基于 Qt 6 的桌面宠物应用。桌面右下角展示一个可拖动的宠物图标，点击后弹出基于 Vue 的 Web 聊天界面，通过 QWebChannel 实现 Qt 与 Vue 双向通信。

- **应用 ID:** `com.mooi.desktoppet`
- **语言:** C++17 + Qt 6.10.0+
- **目标平台:** Windows / macOS / Linux

---

## 目录结构

```
desktop-pet/
├── CMakeLists.txt
├── dist/                               # Vue 前端打包产物（npm run build 输出）
│   ├── index.html
│   └── assets/
├── src/
│   ├── main.cpp                        # 入口
│   ├── petwidget.h / petwidget.cpp     # 桌面图标主窗口
│   ├── webchatwindow.h / webchatwindow.cpp  # Web 聊天弹窗
│   ├── chathttpserver.h / chathttpserver.cpp # 本地静态文件 HTTP 服务器
└── resources/
    ├── resources.qrc
    └── sprites/                        # idle 动画帧 (6 张)
        ├── idle_000.png
        └── ...
```

---

## 架构总览

```
main.cpp
  └── PetWidget                 桌面图标（可拖动，点击开关聊天）
        └── WebChatWindow       QWebEngineView 弹窗
              ├── ChatHttpServer    本地 HTTP 服务器（伺服 dist/）
              ├── QWebChannel       Qt ↔ Vue 双向通信
              └── ChatBridge        JS 调用 Qt / Qt 推送 Vue 的桥接对象
```

---

## 核心模块说明

### PetWidget — 桌面图标

- 120×120px 无边框透明窗口，默认停靠右下角，始终置顶
- idle 6 帧动画，150ms/帧
- **左键拖动**：自由移动到任意位置，松手时判断是否发生位移
- **左键点击**（未拖动）：弹出 / 收起 Web 聊天窗口
- **右键菜单**：退出

### WebChatWindow — Web 聊天弹窗

- 480×720px 无边框圆角窗口
- 淡入 / 淡出动画（200ms，OutCubic 缓动）
- 定位在宠物图标左侧，自动避免超出屏幕边界
- 启动时创建本地 HTTP 服务器，WebEngineView 加载 `http://127.0.0.1:19527/`
- 麦克风权限自动授权（`MediaAudioCapture`）

### ChatBridge — Qt ↔ Vue 通信桥

Vue 侧接入：

```js
new QWebChannel(qt.webChannelTransport, (ch) => {
  const bridge = ch.objects.bridge

  // Vue → Qt
  bridge.sendMessage('hello')          // 触发 messageFromJS 信号
  bridge.triggerAction('close')        // 关闭窗口；其他 action 触发 actionTriggered 信号

  // Qt → Vue（监听推送）
  bridge.pushToJS.connect((event, data) => {
    console.log(event, data)
  })
})
```

Qt 侧向 Vue 推送：

```cpp
emit m_chat->bridge()->pushToJS("eventName", "payload");
```

### ChatHttpServer — 本地静态文件服务器

- 基于 `QTcpServer`，无第三方依赖
- 监听 `127.0.0.1:19527`，伺服 `dist/` 目录
- Vue Router history 模式兜底：找不到文件时返回 `index.html`
- 自动处理常见 MIME 类型：html / js / css / png / svg / woff2 等
- CORS 头全放行，方便前端调用外部 API

---

## 构建配置

### 依赖

| 依赖 | 版本要求 |
|------|---------|
| Qt | 6.10.0+ |
| CMake | 3.19+ |
| C++ 标准 | C++17 |
| Qt 模块 | Core / Gui / Widgets / Network / WebEngineWidgets / WebChannel |

### 编译

```bash
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target DesktopPet
```

编译后会自动将 `dist/` 目录复制到正确位置：
- **macOS bundle**：`DesktopPet.app/Contents/Resources/dist/`
- **Windows / Linux**：可执行文件同级 `dist/`

### 前端打包

```bash
cd your-vue-project
npm run build
cp -r dist/ path/to/desktop-pet/dist/
```

---

## dist/ 加载优先级

运行时按以下顺序查找 `dist/`：

1. `<AppBundle>/Contents/Resources/dist/`（macOS 打包后）
2. `<可执行文件目录>/dist/`（构建目录）
3. `<源码目录>/dist/`（编译期宏 `DIST_SOURCE_DIR` 注入，开发模式）

---

## 精灵图规范

当前只使用 idle 状态（6 帧），文件命名：`idle_{帧序号:03d}.png`

如需扩展动画状态，在 `petwidget.h` 增加帧数组、在 `resources.qrc` 添加文件即可。

---

## 待办

- [ ] Vue 前端与 ChatBridge 对接（`sendMessage` / `pushToJS`）
- [ ] 自定义 `actionTriggered` 业务逻辑
- [ ] 应用图标配置（Windows `.ico` / macOS `.icns`）
- [ ] 开机自启（注册表 / LaunchAgent）
