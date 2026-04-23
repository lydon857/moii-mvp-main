#include <QApplication>
#include <QDir>
#include <QDateTime>
#include <QFile>
#include <QTextStream>
#include <QtMessageHandler>
#include "petwidget.h"
#ifdef Q_OS_WIN
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#endif

static QFile *g_logFile = nullptr;

static void messageHandler(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    QString level;
    switch (type) {
    case QtDebugMsg:    level = "D"; break;
    case QtInfoMsg:     level = "I"; break;
    case QtWarningMsg:  level = "W"; break;
    case QtCriticalMsg: level = "C"; break;
    case QtFatalMsg:    level = "F"; break;
    }
    QString line = QString("[%1][%2] %3\n")
        .arg(QDateTime::currentDateTime().toString("yyyy-MM-dd HH:mm:ss.zzz"))
        .arg(level)
        .arg(msg);

    if (g_logFile && g_logFile->isOpen()) {
        QTextStream(g_logFile) << line;
        g_logFile->flush();
    }
    // 同时保留控制台输出（Windows 用宽字符避免乱码）
#ifdef Q_OS_WIN
    fwprintf(stderr, L"%s", line.toStdWString().c_str());
#else
    fprintf(stderr, "%s", line.toUtf8().constData());
#endif
}

int main(int argc, char *argv[])
{
#ifdef Q_OS_WIN
    _setmode(_fileno(stderr), _O_U16TEXT);  // 宽字符模式，正确显示中文
#endif
    QApplication app(argc, argv);
    app.setApplicationName("DesktopPet");
    app.setOrganizationName("8claw");
    app.setQuitOnLastWindowClosed(false);

    // 日志写到项目目录下的 log/ 文件夹（由 CMake 注入 LOG_DIR 宏）
    // 用户不需要日志时直接删除 log/ 文件夹即可，不存在则不写日志
#ifdef LOG_DIR
    QString logDir = QStringLiteral(LOG_DIR);
#else
    QString logDir = QCoreApplication::applicationDirPath() + "/log";
#endif
    QDir dir(logDir);
    if (dir.exists() || dir.mkpath(".")) {
        QString logPath = logDir + "/DesktopPet_"
            + QDateTime::currentDateTime().toString("yyyyMMdd") + ".log";
        g_logFile = new QFile(logPath);
        if (g_logFile->open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Text)) {
            qInstallMessageHandler(messageHandler);
            qDebug() << "=== DesktopPet started ===" << QDateTime::currentDateTime().toString();
        }
    }

    PetWidget pet;
    pet.show();

    return app.exec();
}
