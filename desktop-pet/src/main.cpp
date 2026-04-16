#include <QApplication>
#include <QStandardPaths>
#include <QDir>
#include <QDateTime>
#include <QFile>
#include <QTextStream>
#include <QtMessageHandler>
#include "petwidget.h"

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
    // 同时保留控制台输出
    fprintf(stderr, "%s", line.toLocal8Bit().constData());
}

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName("DesktopPet");
    app.setOrganizationName("8claw");
    app.setQuitOnLastWindowClosed(false);

    // 日志文件写到桌面，方便查看
    QString logDir = QStandardPaths::writableLocation(QStandardPaths::DesktopLocation);
    g_logFile = new QFile(logDir + "/DesktopPet.log");
    if (g_logFile->open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Text)) {
        qInstallMessageHandler(messageHandler);
        qDebug() << "=== DesktopPet started ===" << QDateTime::currentDateTime().toString();
    }

    PetWidget pet;
    pet.show();

    return app.exec();
}
