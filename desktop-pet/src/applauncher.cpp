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
        wArgs.isEmpty() ? nullptr : wArgs.c_str(),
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
    // ── 从注册表 App Paths 查找安装路径 ──────────────────────
    // 注册表路径：HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\<exe>
    const QString regPath = R"(SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\)" + exeName;

    HKEY hKey = nullptr;
    LONG ret = RegOpenKeyExW(HKEY_LOCAL_MACHINE,
                             regPath.toStdWString().c_str(),
                             0, KEY_READ, &hKey);
    if (ret == ERROR_SUCCESS) {
        wchar_t buf[MAX_PATH] = {};
        DWORD size = sizeof(buf);
        DWORD type = REG_SZ;
        ret = RegQueryValueExW(hKey, nullptr, nullptr, &type,
                               reinterpret_cast<LPBYTE>(buf), &size);
        RegCloseKey(hKey);

        if (ret == ERROR_SUCCESS) {
            const QString fullPath = QString::fromWCharArray(buf).remove('"');
            if (QFileInfo::exists(fullPath)) {
                qDebug() << "[AppLauncher] launching via registry:" << fullPath;
                return launch(fullPath);
            }
        }
    }

    // ── 注册表未找到，直接用 exe 名称（需在 PATH 中）────────
    qDebug() << "[AppLauncher] registry not found, trying by exe name:" << exeName;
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
