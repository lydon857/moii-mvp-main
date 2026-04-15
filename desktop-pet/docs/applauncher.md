# AppLauncher — 应用启动工具类

## 概述

`AppLauncher` 是一个 Windows 平台的静态工具类，用于通过名称或路径启动任意已安装的应用程序。

---

## 方法说明

### `launchByName(name)` — 按名称启动（推荐）

```cpp
static bool launchByName(const QString &name);
```

传入应用名称（中文、英文均可），自动查找安装路径并启动。

**查找逻辑（按顺序）：**

1. **App Paths 注册表** — 系统级快速查找
2. **Uninstall 注册表（按 exe 名）** — 覆盖非标准安装路径
3. **Uninstall 注册表（按 DisplayName 模糊匹配）** — 支持任意未知应用

只要软件在 Windows 上正常安装过，无论装在 C 盘还是 D/E 盘，都能找到。

**内置别名（中文名直接使用）：**

| 传入名称 | 对应软件 |
|---------|---------|
| `微信` / `wechat` | WeChat |
| `qq` | QQ |
| `钉钉` / `dingtalk` | 钉钉 |
| `企业微信` / `wxwork` | 企业微信 |
| `飞书` / `feishu` / `lark` | 飞书 |
| `telegram` | Telegram |
| `chrome` / `谷歌浏览器` | Chrome |
| `edge` | Edge |
| `firefox` | Firefox |
| `网易云音乐` / `网易云` | 网易云音乐 |
| `qq音乐` / `qqmusic` | QQ 音乐 |
| `酷狗` | 酷狗音乐 |
| `bilibili` | 哔哩哔哩 |
| `爱奇艺` | 爱奇艺 |
| `腾讯视频` | 腾讯视频 |
| `word` / `excel` / `ppt` | Office 套件 |
| `vscode` / `vs code` | VS Code |
| `记事本` / `notepad` | 记事本 |
| `计算器` / `calc` | 计算器 |

> **不在表中的软件**，直接传安装时的名称（DisplayName）也能找到，例如 `"MQTT"` `"Postman"` `"Figma"` 等。

---

### `launch(path, args)` — 按路径启动

```cpp
static bool launch(const QString &path, const QStringList &args = {});
```

直接指定可执行文件路径启动，支持传参。

```cpp
// 完整路径
AppLauncher::launch(R"(C:\Program Files\WeChat\WeChat.exe)");

// PATH 中的系统程序
AppLauncher::launch("notepad.exe");

// 带参数
AppLauncher::launch("notepad.exe", { R"(C:\log.txt)" });
```

---

### `openUrl(url)` — 打开 URL / 文件 / 文件夹

```cpp
static bool openUrl(const QString &url);
```

用系统默认程序打开网页、本地文件或文件夹。

```cpp
AppLauncher::openUrl("https://example.com");              // 浏览器打开
AppLauncher::openUrl(R"(C:\Users\user\Desktop)");         // 资源管理器打开
AppLauncher::openUrl(R"(C:\report.pdf)");                 // 默认 PDF 阅读器打开
```

---

## 使用示例

```cpp
#include "applauncher.h"

// 中文名启动
AppLauncher::launchByName("微信");
AppLauncher::launchByName("飞书");
AppLauncher::launchByName("钉钉");

// 英文名启动（无需加入映射表）
AppLauncher::launchByName("MQTT");
AppLauncher::launchByName("Postman");
AppLauncher::launchByName("Figma");

// 完整路径启动
AppLauncher::launch(R"(D:\Software\MyApp\MyApp.exe)");

// 打开网页
AppLauncher::openUrl("https://example.com");
```

---

## 与前端（Vue）联动

Qt 侧监听 `actionFromJS`：

```cpp
// webchatwindow.cpp
connect(m_bridge, &ChatBridge::actionFromJS, this, [](const QString &action) {
    if (action.startsWith("launch:")) {
        AppLauncher::launchByName(action.mid(7));
    }
});
```

Vue 侧调用：

```js
bridge.triggerAction('launch:微信')
bridge.triggerAction('launch:MQTT')
bridge.triggerAction('launch:飞书')
```

---

## 返回值说明

| 返回值 | 含义 |
|-------|------|
| `true` | 成功发起启动（不代表软件一定打开成功） |
| `false` | 未找到应用或启动失败，终端会打印原因 |

终端调试输出示例：
```
[AppLauncher] found via Uninstall(DisplayName): C:/Users/xxx/AppData/Local/Feishu/Feishu.exe
[AppLauncher] not found: MQTT
```
