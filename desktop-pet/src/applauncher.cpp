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
    // 将参数列表拼成空格分隔的字符串，含空格的参数自动加引号
    QString argStr;
    for (const QString &a : args) {
        if (!argStr.isEmpty()) argStr += ' ';
        argStr += a.contains(' ') ? '"' + a + '"' : a;
    }

    const std::wstring wPath = path.toStdWString();
    const std::wstring wArgs = argStr.toStdWString();

    HINSTANCE result = ShellExecuteW(
        nullptr,
        L"open",
        wPath.c_str(),
        wArgs.empty() ? nullptr : wArgs.c_str(),
        nullptr,
        SW_SHOWNORMAL
    );

    // ShellExecuteW 返回值 > 32 表示成功
    return reinterpret_cast<intptr_t>(result) > 32;
#else
    return QProcess::startDetached(path, args);
#endif
}

bool AppLauncher::launchByName(const QString &name)
{
    // ── 应用名 → 可执行文件名映射表 ──────────────────────────
    static const QMap<QString, QString> kAppMap = {
        // 社交通讯
        { "微信",       "WeChat.exe"          },
        { "wechat",     "WeChat.exe"          },
        { "qq",         "QQ.exe"              },
        { "钉钉",       "DingTalk.exe"         },
        { "dingtalk",   "DingTalk.exe"         },
        { "企业微信",    "WXWork.exe"           },
        { "wxwork",     "WXWork.exe"           },
        { "飞书",       "Feishu.exe"           },
        { "feishu",     "Feishu.exe"           },
        { "lark",       "Lark.exe"             },
        { "telegram",   "Telegram.exe"         },
        // 浏览器
        { "chrome",     "chrome.exe"           },
        { "谷歌浏览器",  "chrome.exe"           },
        { "edge",       "msedge.exe"           },
        { "firefox",    "firefox.exe"          },
        // 音乐
        { "网易云音乐",  "cloudmusic.exe"       },
        { "网易云",     "cloudmusic.exe"        },
        { "cloudmusic", "cloudmusic.exe"        },
        { "qq音乐",     "QQMusic.exe"           },
        { "qqmusic",    "QQMusic.exe"           },
        { "酷狗",       "KuGou.exe"             },
        // 视频
        { "爱奇艺",     "iqiyi.exe"             },
        { "优酷",       "youku.exe"             },
        { "腾讯视频",    "QQLive.exe"           },
        { "bilibili",   "bili.exe"              },
        // 办公
        { "word",       "WINWORD.EXE"           },
        { "excel",      "EXCEL.EXE"             },
        { "ppt",        "POWERPNT.EXE"          },
        { "powerpoint", "POWERPNT.EXE"          },
        { "vscode",     "Code.exe"              },
        { "vs code",    "Code.exe"              },
        { "记事本",     "notepad.exe"           },
        { "notepad",    "notepad.exe"           },
        { "计算器",     "calc.exe"              },
        { "calc",       "calc.exe"              },
    };

    const QString key = name.trimmed().toLower();
    if (!kAppMap.contains(key)) {
        qWarning() << "[AppLauncher] launchByName: unknown app name:" << name;
        return false;
    }

    const QString exeName = kAppMap.value(key);

#ifdef Q_OS_WIN
    // ── 辅助：从注册表 App Paths 查 exe 完整路径 ─────────────
    auto queryAppPaths = [](HKEY root, const QString &exeName) -> QString {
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

    // 1. HKLM App Paths（系统级安装，如微信）
    QString fullPath = queryAppPaths(HKEY_LOCAL_MACHINE, exeName);
    if (!fullPath.isEmpty() && QFileInfo::exists(fullPath)) {
        qDebug() << "[AppLauncher] found via HKLM App Paths:" << fullPath;
        return launch(fullPath);
    }

    // 2. HKCU App Paths（用户级安装，部分应用只写这里）
    fullPath = queryAppPaths(HKEY_CURRENT_USER, exeName);
    if (!fullPath.isEmpty() && QFileInfo::exists(fullPath)) {
        qDebug() << "[AppLauncher] found via HKCU App Paths:" << fullPath;
        return launch(fullPath);
    }

    // 3. 扫描卸载注册表（覆盖任意盘符，最全面）
    // 所有正规软件安装时都会在 Uninstall 下写 InstallLocation
    auto scanUninstall = [&](HKEY root, const QString &uninstallPath) -> QString {
        HKEY hUninstall = nullptr;
        if (RegOpenKeyExW(root, uninstallPath.toStdWString().c_str(),
                          0, KEY_READ, &hUninstall) != ERROR_SUCCESS)
            return {};

        DWORD subKeyCount = 0;
        RegQueryInfoKeyW(hUninstall, nullptr, nullptr, nullptr,
                         &subKeyCount, nullptr, nullptr,
                         nullptr, nullptr, nullptr, nullptr, nullptr);

        for (DWORD i = 0; i < subKeyCount; ++i) {
            wchar_t subKeyName[256] = {};
            DWORD nameLen = 256;
            if (RegEnumKeyExW(hUninstall, i, subKeyName, &nameLen,
                              nullptr, nullptr, nullptr, nullptr) != ERROR_SUCCESS)
                continue;

            HKEY hApp = nullptr;
            if (RegOpenKeyExW(hUninstall, subKeyName, 0, KEY_READ, &hApp) != ERROR_SUCCESS)
                continue;

            // 读取 InstallLocation
            wchar_t locationBuf[MAX_PATH] = {};
            DWORD locationSize = sizeof(locationBuf);
            LONG ret = RegQueryValueExW(hApp, L"InstallLocation", nullptr, nullptr,
                                        reinterpret_cast<LPBYTE>(locationBuf), &locationSize);
            RegCloseKey(hApp);

            if (ret != ERROR_SUCCESS) continue;

            QString location = QString::fromWCharArray(locationBuf).trimmed();
            if (location.isEmpty()) continue;
            if (!location.endsWith('\\')) location += '\\';

            // 直接拼 exeName
            QString candidate = location + exeName;
            if (QFileInfo::exists(candidate))
                return candidate;

            // 部分应用有一层同名子目录，如 ..\Feishu\Feishu\Feishu.exe
            const QString stem2 = exeName.left(exeName.lastIndexOf('.'));
            candidate = location + stem2 + '\\' + exeName;
            if (QFileInfo::exists(candidate))
                return candidate;

            // 腾讯系有 Bin 子目录
            candidate = location + "Bin\\" + exeName;
            if (QFileInfo::exists(candidate))
                return candidate;
        }
        RegCloseKey(hUninstall);
        return {};
    };

    const QString uninstallKey     = R"(SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall)";
    const QString uninstallKey32   = R"(SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall)";

    // HKLM 系统安装（64 位 + 32 位兼容层）
    fullPath = scanUninstall(HKEY_LOCAL_MACHINE, uninstallKey);
    if (fullPath.isEmpty())
        fullPath = scanUninstall(HKEY_LOCAL_MACHINE, uninstallKey32);
    // HKCU 用户安装（飞书、钉钉等常见）
    if (fullPath.isEmpty())
        fullPath = scanUninstall(HKEY_CURRENT_USER, uninstallKey);

    if (!fullPath.isEmpty()) {
        qDebug() << "[AppLauncher] found via Uninstall registry:" << fullPath;
        return launch(fullPath);
    }

    // 4. 兜底：直接用 exe 名（在 PATH 中时有效）
    qDebug() << "[AppLauncher] all lookups failed, trying exe name directly:" << exeName;
    return launch(exeName);
#else
    return launch(exeName);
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
