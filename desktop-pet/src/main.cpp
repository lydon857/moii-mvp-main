#include <QApplication>
#include <QStandardPaths>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QDateTime>
#include <QTextStream>
#include <QMutex>
#include "petwidget.h"

// ─── 用户日志（写入文件，按天滚动，保留 7 天）────────────────────────────────
// qDebug/qWarning 等仍输出到 IDE 控制台，同时写入日志文件供用户上报 bug

static QFile  g_logFile;
static QMutex g_logMutex;

// 只把 Info / Warning / Critical / Fatal 写入用户日志文件，忽略 Debug 噪音
static void fileMessageHandler(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    // Debug 级别只输出到 IDE 控制台，不写文件
    if (type == QtDebugMsg) {
        QT_DEFAULT_MESSAGE_HANDLER(type, ctx, msg);
        return;
    }

    // 其他级别：先交给默认 handler 输出到控制台，再写文件
    QT_DEFAULT_MESSAGE_HANDLER(type, ctx, msg);

    QMutexLocker lock(&g_logMutex);
    if (!g_logFile.isOpen()) return;

    const char *level = "INFO ";
    switch (type) {
    case QtInfoMsg:     level = "INFO ";  break;
    case QtWarningMsg:  level = "WARN ";  break;
    case QtCriticalMsg: level = "ERROR";  break;
    case QtFatalMsg:    level = "FATAL";  break;
    default: break;
    }

    QTextStream out(&g_logFile);
    out << QDateTime::currentDateTime().toString("yyyy-MM-dd HH:mm:ss.zzz")
        << " [" << level << "] " << msg << "\n";
    out.flush();

    if (type == QtFatalMsg)
        abort();
}

// 清理超过 7 天的旧日志
static void cleanOldLogs(const QString &logDir)
{
    const QDateTime cutoff = QDateTime::currentDateTime().addDays(-7);
    const QDir dir(logDir);
    const QStringList files = dir.entryList({"desktop-pet-*.log"}, QDir::Files);
    for (const QString &name : files) {
        QFileInfo fi(dir.filePath(name));
        if (fi.lastModified() < cutoff)
            QFile::remove(fi.absoluteFilePath());
    }
}

static void setupLogging()
{
    // 优先写到可执行文件同级的 logs/ 目录，失败则写到 C:\ProgramData\8claw\DesktopPet\logs\
    const QString exeLogsDir  = QCoreApplication::applicationDirPath() + "/logs";
    const QString sysLogsDir  = QStandardPaths::writableLocation(
                                    QStandardPaths::GenericDataLocation)
                                + "/8claw/DesktopPet/logs";

    QString logDir;
    QDir d;
    if (d.mkpath(exeLogsDir) && QFileInfo(exeLogsDir).isWritable()) {
        logDir = exeLogsDir;
    } else {
        d.mkpath(sysLogsDir);
        logDir = sysLogsDir;
    }

    cleanOldLogs(logDir);

    // 文件名按日期命名：desktop-pet-2026-04-09.log
    const QString today   = QDate::currentDate().toString("yyyy-MM-dd");
    const QString logPath = logDir + "/desktop-pet-" + today + ".log";

    g_logFile.setFileName(logPath);
    if (!g_logFile.open(QIODevice::Append | QIODevice::Text))
        return;  // 写不了就静默跳过，不影响主程序

    qInstallMessageHandler(fileMessageHandler);

    qInfo() << "=== DesktopPet started ===" << QDateTime::currentDateTime().toString(Qt::ISODate);
    qInfo() << "Log file:" << logPath;
}

// ─────────────────────────────────────────────────────────────────────────────

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName("DesktopPet");
    app.setOrganizationName("8claw");
    app.setQuitOnLastWindowClosed(false);

    setupLogging();

    PetWidget pet;
    pet.show();

    return app.exec();
}
