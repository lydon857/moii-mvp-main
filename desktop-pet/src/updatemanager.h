#ifndef UPDATEMANAGER_H
#define UPDATEMANAGER_H

#include <QObject>
#include <QString>

class QNetworkAccessManager;
class QNetworkReply;
class QProgressDialog;

/**
 * UpdateManager — 启动时版本检查 + 自动更新
 *
 * 流程：读取 config.json 中的 version → 请求服务端最新版本 →
 *       若有新版本则提示用户 → 下载 zip → 解压替换 dist/ → 写回版本号
 *
 * 在 PetWidget 创建之前执行，完成后发 finished() 信号。
 */
class UpdateManager : public QObject
{
    Q_OBJECT
public:
    explicit UpdateManager(QObject *parent = nullptr);
    ~UpdateManager();

    /// 启动版本检查（异步），完成后发 finished()
    void checkForUpdate();

signals:
    void finished();

private:
    void onVersionReply();
    void onDownloadProgress(qint64 received, qint64 total);
    void onDownloadFinished();

    QString findConfigPath() const;
    QString findDistPath() const;
    QString readLocalVersion() const;
    void writeVersionToConfig(const QString &newVersion);
    bool extractZip(const QString &zipPath, const QString &destDir);

    QNetworkAccessManager *m_nam          = nullptr;
    QNetworkReply         *m_downloadReply = nullptr;
    QProgressDialog       *m_progress      = nullptr;

    QString m_configPath;
    QString m_remoteVersion;
    QString m_downloadUrl;
    QString m_tempZipPath;
    QString m_tempExtractDir;
};

#endif // UPDATEMANAGER_H
