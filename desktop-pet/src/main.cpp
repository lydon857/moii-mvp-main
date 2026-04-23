#include <QApplication>
#include <QDir>
#include <QDateTime>
#include <QFile>
#include <QTextStream>
#include <QtMessageHandler>
#include "petwidget.h"
#ifdef Q_OS_WIN
#include <windows.h>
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
    fprintf(stderr, "%s", line.toUtf8().constData());
}

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName("DesktopPet");
    app.setOrganizationName("8claw");
    app.setQuitOnLastWindowClosed(false);

    // 日志始终写在可执行文件旁边的 log/ 目录
    QString logDir = QCoreApplication::applicationDirPath() + "/log";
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
