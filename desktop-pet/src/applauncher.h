#pragma once

#include <QString>
#include <QStringList>

// ============================================================
//  AppLauncher — Windows 启动外部应用工具类
// ============================================================
class AppLauncher
{
public:
    AppLauncher() = delete;

    /**
     * 启动可执行文件（支持完整路径、PATH 中的程序名、.lnk 快捷方式）
     * @param path  如 R"(C:\Program Files\WeChat\WeChat.exe)" 或 "notepad.exe"
     * @param args  传给目标程序的参数列表（可选）
     * @return 是否成功发起启动
     */
    static bool launch(const QString &path, const QStringList &args = {});

    /**
     * 按应用名称启动（支持中文名 / 英文名，大小写不敏感）
     * 内置常见应用映射，再通过注册表查找实际安装路径
     *
     * 示例：
     *   AppLauncher::launchByName("微信");
     *   AppLauncher::launchByName("QQ");
     *   AppLauncher::launchByName("钉钉");
     *   AppLauncher::launchByName("网易云音乐");
     *
     * @return 找到并成功发起启动返回 true，未找到返回 false
     */
    static bool launchByName(const QString &name);

    /**
     * 用系统默认程序打开文件、文件夹或 URL
     * @param url  本地路径 或 http(s):// 链接
     */
    static bool openUrl(const QString &url);
};
