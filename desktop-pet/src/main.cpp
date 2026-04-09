#include <QApplication>
#include <QStandardPaths>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QDateTime>
#include <QTextStream>
#include <QMutex>
#include "petwidget.h"

// ─── 全局日志文件 ─────────────────────────────────────────────────────────────

static QFile  g_logFile;
static QMutex g_logMutex;

static void messageHandler(QtMsgType type, const QMessageLogContext &, const QString &msg)
{
    QMutexLocker lock(&g_logMutex);
    if (!g_logFile.isOpen()) return;

    const char *level = "DEBUG";
    switch (type) {
    case QtInfoMsg:     level = "INFO ";  break;
    case QtWarningMsg:  level = "WARN ";  break;
    case QtCriticalMsg: level = "ERROR";  break;
    case QtFatalMsg:    level = "FATAL";  break;
    default:            level = "DEBUG";  break;
    }

    QTextStream out(&g_logFile);
    out << QDateTime::currentDateTime().toString("yyyy-MM-dd HH:mm:ss.zzz")
        << " [" << level << "] " << msg << "\n";
    out.flush();

    if (type == QtFatalMsg)
        abort();
}

static void setupLogging()
{
    // 优先写到可执行文件同级目录，失败则写到 AppData
    const QString exeDir      = QCoreApplication::applicationDirPath();
    const QString programData = QStandardPaths::writableLocation(
                                    QStandardPaths::GenericDataLocation)
                                + "/8claw/DesktopPet";

    QString logPath;
    if (QFileInfo(exeDir).isWritable()) {
        logPath = exeDir + "/desktop-pet.log";
    } else {
        QDir().mkpath(programData);
        logPath = programData + "/desktop-pet.log";
    }

    g_logFile.setFileName(logPath);
    if (!g_logFile.open(QIODevice::Append | QIODevice::Text)) {
        // 两个路径都失败，静默跳过
        return;
    }

    qInstallMessageHandler(messageHandler);
    qInfo() << "=== DesktopPet started ===" << QDateTime::currentDateTime().toString();
    qInfo() << "Log:" << logPath;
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
