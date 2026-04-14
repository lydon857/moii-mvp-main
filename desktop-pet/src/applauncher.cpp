#include "applauncher.h"

#include <QProcess>
#include <QDesktopServices>
#include <QUrl>
#include <QMap>
#include <QFileInfo>
#include <QDebug>

#ifdef Q_OS_WIN
#include <windows.h>
#include <shellapi.h>
#endif

bool AppLauncher::launch(const QString &path, const QStringList &args)
{
#ifdef Q_OS_WIN
    QString argStr;
    for (const QString &a : args) {
        if (!argStr.isEmpty()) argStr += ' ';
        argStr += a.contains(' ') ? '"' + a + '"' : a;
    }
    const std::wstring wPath = path.toStdWString();
    const std::wstring wArgs = argStr.toStdWString();
    HINSTANCE result = ShellExecuteW(
        nullptr, L"open",
        wPath.c_str(),
        wArgs.empty() ? nullptr : wArgs.c_str(),
        nullptr, SW_SHOWNORMAL
    );
    return reinterpret_cast<intptr_t>(result) > 32;
#else
    return QProcess::startDetached(path, args);
#endif
}

bool AppLauncher::launchByName(const QString &name)
{
    // ── 中文名 / 别名 → exe 文件名映射（可选，不在表里也能找）──
    static const QMap<QString, QString> kAliasMap = {
        { "微信",      "WeChat.exe"    }, { "wechat",    "WeChat.exe"    },
        { "qq",        "QQ.exe"        },
        { "钉钉",      "DingTalk.exe"  }, { "dingtalk",  "DingTalk.exe"  },
        { "企业微信",  "WXWork.exe"    }, { "wxwork",    "WXWork.exe"    },
        { "飞书",      "Feishu.exe"    }, { "feishu",    "Feishu.exe"    },
        { "lark",      "Lark.exe"      },
        { "telegram",  "Telegram.exe"  },
        { "chrome",    "chrome.exe"    }, { "谷歌浏览器","chrome.exe"    },
        { "edge",      "msedge.exe"    },
        { "firefox",   "firefox.exe"   },
        { "网易云音乐","cloudmusic.exe"}, { "网易云",    "cloudmusic.exe"},
        { "qq音乐",    "QQMusic.exe"   }, { "qqmusic",   "QQMusic.exe"   },
        { "酷狗",      "KuGou.exe"     },
        { "爱奇艺",    "iqiyi.exe"     },
        { "优酷",      "youku.exe"     },
        { "腾讯视频",  "QQLive.exe"    },
        { "bilibili",  "bili.exe"      },
        { "word",      "WINWORD.EXE"   },
        { "excel",     "EXCEL.EXE"     },
        { "ppt",       "POWERPNT.EXE"  }, { "powerpoint","POWERPNT.EXE"  },
        { "vscode",    "Code.exe"      }, { "vs code",   "Code.exe"      },
        { "记事本",    "notepad.exe"   }, { "notepad",   "notepad.exe"   },
        { "计算器",    "calc.exe"      }, { "calc",      "calc.exe"      },
    };

    const QString key     = name.trimmed().toLower();
    const QString exeName = kAliasMap.value(key); // 不在表里则为空

#ifdef Q_OS_WIN
    // ── 辅助：读取注册表字符串值 ──────────────────────────────
    auto readRegStr = [](HKEY hKey, const wchar_t *valueName) -> QString {
        wchar_t buf[1024] = {};
        DWORD size = sizeof(buf);
        if (RegQueryValueExW(hKey, valueName, nullptr, nullptr,
                             reinterpret_cast<LPBYTE>(buf), &size) != ERROR_SUCCESS)
            return {};
        return QString::fromWCharArray(buf).trimmed();
    };

    // ── 辅助：从 App Paths 注册表查完整路径 ───────────────────
    auto queryAppPaths = [&](HKEY root) -> QString {
        if (exeName.isEmpty()) return {};
        const QString regPath =
            R"(SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\)" + exeName;
        HKEY hKey = nullptr;
        if (RegOpenKeyExW(root, regPath.toStdWString().c_str(),
                          0, KEY_READ, &hKey) != ERROR_SUCCESS)
            return {};
        wchar_t buf[MAX_PATH] = {};
        DWORD size = sizeof(buf);
        LONG ret = RegQueryValueExW(hKey, nullptr, nullptr, nullptr,
                                    reinterpret_cast<LPBYTE>(buf), &size);
        RegCloseKey(hKey);
        if (ret != ERROR_SUCCESS) return {};
        return QString::fromWCharArray(buf).remove('"').trimmed();
    };

    // ── 辅助：从单个注册表子键提取 exe 完整路径 ───────────────
    // 同时支持按 exeName 匹配路径 和 按 displayName 模糊匹配
    auto extractExePath = [&](HKEY hApp,
                               const QString &targetExe,
                               const QString &displayNameHint) -> QString
    {
        const QString displayName = readRegStr(hApp, L"DisplayName");

        // 如果有 displayNameHint，先检查 DisplayName 是否包含关键字
        if (!displayNameHint.isEmpty()) {
            if (!displayName.contains(displayNameHint, Qt::CaseInsensitive))
                return {};
        }

        const QString stem = targetExe.isEmpty()
            ? QString()
            : targetExe.left(targetExe.lastIndexOf('.'));

        // a) InstallLocation
        QString location = readRegStr(hApp, L"InstallLocation").remove('"').trimmed();
        if (!location.isEmpty()) {
            if (!location.endsWith('\\')) location += '\\';
            QStringList candidates = { location + targetExe };
            if (!stem.isEmpty()) {
                candidates << location + stem + '\\' + targetExe;
                candidates << location + "Bin\\" + targetExe;
            }
            for (const QString &c : candidates)
                if (!c.trimmed().isEmpty() && QFileInfo::exists(c)) return c;
        }

        // b) DisplayIcon — 形如 "C:\path\app.exe,0"
        QString icon = readRegStr(hApp, L"DisplayIcon").remove('"');
        if (!icon.isEmpty()) {
            const int comma = icon.lastIndexOf(',');
            if (comma > 0) icon = icon.left(comma).trimmed();

            // 如果 icon 本身就是目标 exe
            if ((targetExe.isEmpty() || icon.endsWith(targetExe, Qt::CaseInsensitive))
                && icon.endsWith(".exe", Qt::CaseInsensitive)
                && QFileInfo::exists(icon))
                return icon;

            // 同目录下找目标 exe
            if (!targetExe.isEmpty()) {
                const QString candidate = QFileInfo(icon).absolutePath() + '\\' + targetExe;
                if (QFileInfo::exists(candidate)) return candidate;
            }
        }

        // c) UninstallString — 反推目录
        QString uninstStr = readRegStr(hApp, L"UninstallString").remove('"');
        if (!uninstStr.isEmpty() && !targetExe.isEmpty()) {
            const QString uninstExe = uninstStr.split(' ', Qt::SkipEmptyParts).first();
            const QString dir = QFileInfo(uninstExe).absolutePath();
            for (const QString &c : { dir + '\\' + targetExe,
                                       QFileInfo(dir + "\\..\\"+targetExe).absoluteFilePath() })
                if (QFileInfo::exists(c)) return c;
        }

        return {};
    };

    // ── 辅助：遍历某个 Uninstall 注册表节点 ───────────────────
    auto scanUninstall = [&](HKEY root, const QString &regPath,
                              const QString &targetExe,
                              const QString &displayHint) -> QString
    {
        HKEY hUninstall = nullptr;
        if (RegOpenKeyExW(root, regPath.toStdWString().c_str(),
                          0, KEY_READ, &hUninstall) != ERROR_SUCCESS)
            return {};

        DWORD subKeyCount = 0;
        RegQueryInfoKeyW(hUninstall, nullptr, nullptr, nullptr,
                         &subKeyCount, nullptr, nullptr,
                         nullptr, nullptr, nullptr, nullptr, nullptr);

        for (DWORD i = 0; i < subKeyCount; ++i) {
            wchar_t subKeyName[512] = {};
            DWORD nameLen = 512;
            if (RegEnumKeyExW(hUninstall, i, subKeyName, &nameLen,
                              nullptr, nullptr, nullptr, nullptr) != ERROR_SUCCESS)
                continue;
            HKEY hApp = nullptr;
            if (RegOpenKeyExW(hUninstall, subKeyName, 0, KEY_READ, &hApp) != ERROR_SUCCESS)
                continue;
            const QString result = extractExePath(hApp, targetExe, displayHint);
            RegCloseKey(hApp);
            if (!result.isEmpty()) {
                RegCloseKey(hUninstall);
                return result;
            }
        }
        RegCloseKey(hUninstall);
        return {};
    };

    const QString uninstallKey   = R"(SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall)";
    const QString uninstallKey32 = R"(SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall)";

    // ── 第一步：App Paths（有 exeName 时才查，最快）─────────────
    for (HKEY root : { HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER }) {
        const QString p = queryAppPaths(root);
        if (!p.isEmpty() && QFileInfo::exists(p)) {
            qDebug() << "[AppLauncher] found via App Paths:" << p;
            return launch(p);
        }
    }

    // ── 第二步：按 exeName 扫描 Uninstall（在映射表中的应用）──
    if (!exeName.isEmpty()) {
        for (auto [root, path] : {
                 std::pair{HKEY_LOCAL_MACHINE, uninstallKey},
                 std::pair{HKEY_LOCAL_MACHINE, uninstallKey32},
                 std::pair{HKEY_CURRENT_USER,  uninstallKey},
             }) {
            const QString p = scanUninstall(root, path, exeName, {});
            if (!p.isEmpty()) {
                qDebug() << "[AppLauncher] found via Uninstall(exeName):" << p;
                return launch(p);
            }
        }
    }

    // ── 第三步：按 DisplayName 模糊匹配（未在映射表中的应用）──
    // 用原始输入名字去匹配 DisplayName，找到后从 DisplayIcon 提取路径
    const QString displayHint = name.trimmed();
    for (auto [root, path] : {
             std::pair{HKEY_LOCAL_MACHINE, uninstallKey},
             std::pair{HKEY_LOCAL_MACHINE, uninstallKey32},
             std::pair{HKEY_CURRENT_USER,  uninstallKey},
         }) {
        const QString p = scanUninstall(root, path, {}, displayHint);
        if (!p.isEmpty()) {
            qDebug() << "[AppLauncher] found via Uninstall(DisplayName):" << p;
            return launch(p);
        }
    }

    qWarning() << "[AppLauncher] not found:" << name;
    return false;
#else
    if (!exeName.isEmpty()) return launch(exeName);
    qWarning() << "[AppLauncher] launchByName not supported on this platform for:" << name;
    return false;
#endif
}

bool AppLauncher::openUrl(const QString &url)
{
    if (!url.startsWith("http://") &&
        !url.startsWith("https://") &&
        !url.startsWith("file://"))
    {
        return QDesktopServices::openUrl(QUrl::fromLocalFile(url));
    }
    return QDesktopServices::openUrl(QUrl(url));
}
