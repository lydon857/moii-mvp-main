#include "updatemanager.h"

#include <QNetworkAccessManager>
#include <QNetworkRequest>
#include <QNetworkReply>
#include <QUrlQuery>
#include <QJsonDocument>
#include <QJsonObject>
#include <QFile>
#include <QDir>
#include <QFileInfo>
#include <QProcess>
#include <QCoreApplication>
#include <QMessageBox>
#include <QProgressDialog>
#include <QApplication>
#include <QVersionNumber>
#include <QDebug>

// ── 工具函数 ──────────────────────────────────────────────────

namespace {

/// 递归复制目录
bool copyRecursively(const QString &srcDir, const QString &dstDir)
{
    QDir src(srcDir);
    if (!src.exists()) return false;
    if (!QDir().mkpath(dstDir)) return false;
    for (const QString &name : src.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
        if (!copyRecursively(src.absoluteFilePath(name),
                             QDir(dstDir).absoluteFilePath(name)))
            return false;
    }
    for (const QString &name : src.entryList(QDir::Files)) {
        QString dst = QDir(dstDir).absoluteFilePath(name);
        QFile::remove(dst);  // 覆盖
        if (!QFile::copy(src.absoluteFilePath(name), dst))
            return false;
    }
    return true;
}

/// 在 rootDir 下递归查找名为 dirName 的目录
QString findSubdirRecursively(const QDir &rootDir, const QString &dirName, int maxDepth = 3)
{
    if (maxDepth <= 0) return QString();
    for (const QString &name : rootDir.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
        QString path = rootDir.absoluteFilePath(name);
        if (name == dirName) return path;
        QString found = findSubdirRecursively(QDir(path), dirName, maxDepth - 1);
        if (!found.isEmpty()) return found;
    }
    return QString();
}

} // namespace

// ── UpdateManager ─────────────────────────────────────────────

UpdateManager::UpdateManager(QObject *parent)
    : QObject(parent)
{
    m_nam = new QNetworkAccessManager(this);
}

UpdateManager::~UpdateManager()
{
    if (m_downloadReply) {
        m_downloadReply->abort();
        m_downloadReply->deleteLater();
    }
    if (m_progress) {
        m_progress->close();
        m_progress->deleteLater();
    }
}

QString UpdateManager::findConfigPath() const
{
    QStringList candidates;
    candidates << QCoreApplication::applicationDirPath() + QStringLiteral("/config.json")
               << QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/config.json");
    for (const QString &p : candidates) {
        if (QFile::exists(p)) return p;
    }
    return QString();
}

QString UpdateManager::findDistPath() const
{
    QStringList candidates;
#ifdef Q_OS_MAC
    candidates << QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/dist");
#endif
    candidates << QCoreApplication::applicationDirPath() + QStringLiteral("/dist");
    for (const QString &p : candidates) {
        if (QDir(p).exists()) return p;
    }
    // 返回默认路径（可能不存在，更新时会创建）
#ifdef Q_OS_MAC
    return QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/dist");
#else
    return QCoreApplication::applicationDirPath() + QStringLiteral("/dist");
#endif
}

QString UpdateManager::readLocalVersion() const
{
    QString path = findConfigPath();
    if (path.isEmpty()) return QStringLiteral("0.0.0");

    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) return QStringLiteral("0.0.0");

    QJsonObject obj = QJsonDocument::fromJson(f.readAll()).object();
    QString ver = obj.value("version").toString();
    return ver.isEmpty() ? QStringLiteral("0.0.0") : ver;
}

void UpdateManager::writeVersionToConfig(const QString &newVersion)
{
    QString path = findConfigPath();
    if (path.isEmpty()) return;

    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) return;
    QJsonObject obj = QJsonDocument::fromJson(f.readAll()).object();
    f.close();

    obj["version"] = newVersion;

    if (f.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        f.write(QJsonDocument(obj).toJson(QJsonDocument::Indented));
        f.close();
        qDebug() << "[UpdateManager] 版本已更新为" << newVersion;
    }
}

bool UpdateManager::extractZip(const QString &zipPath, const QString &destDir)
{
    QDir().mkpath(destDir);
#ifdef Q_OS_WIN
    // Windows 10+ 自带 tar，比 PowerShell Expand-Archive 快
    int ec = QProcess::execute("tar", {"-xf", zipPath, "-C", destDir});
    if (ec != 0) {
        // 兜底用 PowerShell
        ec = QProcess::execute("powershell", {
            "-NoProfile", "-Command",
            QString("Expand-Archive -Path '%1' -DestinationPath '%2' -Force")
                .arg(zipPath, destDir)
        });
    }
#else
    int ec = QProcess::execute("unzip", {"-o", zipPath, "-d", destDir});
#endif
    return ec == 0;
}

// ── 版本检查 ──────────────────────────────────────────────────

void UpdateManager::checkForUpdate()
{
    m_configPath = findConfigPath();
    QString localVer = readLocalVersion();
    qDebug() << "[UpdateManager] 本地版本:" << localVer;

    // 从 config.json 读取 API 配置
    QString apiBaseUrl;
    QString apiToken;
    if (!m_configPath.isEmpty()) {
        QFile f(m_configPath);
        if (f.open(QIODevice::ReadOnly)) {
            QJsonObject obj = QJsonDocument::fromJson(f.readAll()).object();
            apiBaseUrl = obj.value("apiBaseUrl").toString();
            apiToken = obj.value("apiToken").toString();
        }
    }

    if (apiBaseUrl.isEmpty()) {
        qDebug() << "[UpdateManager] 无 API 配置，跳过版本检查";
        emit finished();
        return;
    }

    // 请求最新版本
    QUrl url(apiBaseUrl + "/program-version/latest");
    QUrlQuery query;
    query.addQueryItem("fileType", "1");  // 1=客户端
    url.setQuery(query);

    QNetworkRequest req(url);
    req.setRawHeader("token", apiToken.toUtf8());
    req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
    req.setTransferTimeout(10000);  // 10 秒超时

    QNetworkReply *reply = m_nam->get(req);
    connect(reply, &QNetworkReply::finished, this, &UpdateManager::onVersionReply);
}

void UpdateManager::onVersionReply()
{
    auto *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply) { emit finished(); return; }
    reply->deleteLater();

    if (reply->error() != QNetworkReply::NoError) {
        qWarning() << "[UpdateManager] 版本检查失败:" << reply->errorString();
        emit finished();
        return;
    }

    QJsonObject data = QJsonDocument::fromJson(reply->readAll())
                           .object().value("data").toObject();
    m_remoteVersion = data.value("version").toString();
    m_downloadUrl   = data.value("url").toString();

    if (m_remoteVersion.isEmpty()) {
        qDebug() << "[UpdateManager] 服务端未返回版本号";
        emit finished();
        return;
    }

    QString localVer = readLocalVersion();
    qDebug() << "[UpdateManager] 服务端版本:" << m_remoteVersion
             << "本地版本:" << localVer;

    // 语义化版本比较
    QVersionNumber remote = QVersionNumber::fromString(m_remoteVersion);
    QVersionNumber local  = QVersionNumber::fromString(localVer);
    if (remote <= local) {
        qDebug() << "[UpdateManager] 已是最新版本";
        emit finished();
        return;
    }

    // 提示用户
    int ret = QMessageBox::question(nullptr,
        QStringLiteral("版本更新"),
        QString("发现新版本 %1（当前 %2）\n\n是否立即更新？")
            .arg(m_remoteVersion, localVer),
        QMessageBox::Yes | QMessageBox::No,
        QMessageBox::Yes);

    if (ret != QMessageBox::Yes) {
        qDebug() << "[UpdateManager] 用户跳过更新";
        emit finished();
        return;
    }

    // 开始下载
    if (m_downloadUrl.isEmpty()) {
        qWarning() << "[UpdateManager] 无下载地址";
        emit finished();
        return;
    }

    QString exeDir = QCoreApplication::applicationDirPath();
    m_tempZipPath    = QDir(exeDir).absoluteFilePath("update_temp.zip");
    m_tempExtractDir = QDir(exeDir).absoluteFilePath("update_temp_extract");

    m_progress = new QProgressDialog(
        QStringLiteral("正在下载更新包..."), nullptr, 0, 0);
    m_progress->setWindowTitle(QStringLiteral("版本更新"));
    m_progress->setWindowModality(Qt::ApplicationModal);
    m_progress->setMinimumDuration(0);
    m_progress->show();
    QApplication::processEvents();

    QUrl dlUrl(m_downloadUrl);
    QNetworkRequest dlReq(dlUrl);
    m_downloadReply = m_nam->get(dlReq);
    connect(m_downloadReply, &QNetworkReply::downloadProgress,
            this, &UpdateManager::onDownloadProgress);
    connect(m_downloadReply, &QNetworkReply::finished,
            this, &UpdateManager::onDownloadFinished);
}

void UpdateManager::onDownloadProgress(qint64 received, qint64 total)
{
    if (!m_progress) return;
    if (total > 0) {
        m_progress->setMaximum(static_cast<int>(total));
        m_progress->setValue(static_cast<int>(received));
        m_progress->setLabelText(
            QString("正在下载更新包... %1 / %2 MB (%3%)")
                .arg(received / (1024.0 * 1024.0), 0, 'f', 1)
                .arg(total / (1024.0 * 1024.0), 0, 'f', 1)
                .arg(qRound(100.0 * received / total)));
    } else {
        m_progress->setMaximum(0);
        m_progress->setLabelText(
            QString("正在下载更新包... %1 MB")
                .arg(received / (1024.0 * 1024.0), 0, 'f', 1));
    }
}

void UpdateManager::onDownloadFinished()
{
    if (!m_downloadReply) { emit finished(); return; }

    bool ok = (m_downloadReply->error() == QNetworkReply::NoError);
    if (ok) {
        QFile out(m_tempZipPath);
        if (out.open(QIODevice::WriteOnly)) {
            out.write(m_downloadReply->readAll());
            out.close();
        } else {
            ok = false;
            qWarning() << "[UpdateManager] 写入临时文件失败";
        }
    } else {
        qWarning() << "[UpdateManager] 下载失败:" << m_downloadReply->errorString();
    }

    m_downloadReply->deleteLater();
    m_downloadReply = nullptr;

    if (!ok) {
        if (m_progress) { m_progress->close(); m_progress->deleteLater(); m_progress = nullptr; }
        emit finished();
        return;
    }

    // 解压
    qDebug() << "[UpdateManager] 下载完成，开始解压";
    if (m_progress) {
        m_progress->setLabelText(QStringLiteral("正在解压并替换..."));
        m_progress->setMaximum(0);
        QApplication::processEvents();
    }

    if (!extractZip(m_tempZipPath, m_tempExtractDir)) {
        qWarning() << "[UpdateManager] 解压失败";
        QFile::remove(m_tempZipPath);
        QDir(m_tempExtractDir).removeRecursively();
        if (m_progress) { m_progress->close(); m_progress->deleteLater(); m_progress = nullptr; }
        emit finished();
        return;
    }
    QFile::remove(m_tempZipPath);

    // 在解压目录中查找 dist 文件夹
    QDir extractRoot(m_tempExtractDir);
    QString zipDistPath = findSubdirRecursively(extractRoot, "dist");
    if (zipDistPath.isEmpty()) {
        // 如果解压根目录直接包含 index.html，把整个目录当作 dist
        if (QFile::exists(extractRoot.absoluteFilePath("index.html"))) {
            zipDistPath = m_tempExtractDir;
        } else {
            qWarning() << "[UpdateManager] 解压包中未找到 dist 目录";
            QDir(m_tempExtractDir).removeRecursively();
            if (m_progress) { m_progress->close(); m_progress->deleteLater(); m_progress = nullptr; }
            emit finished();
            return;
        }
    }

    // 备份旧 dist，替换，失败时恢复
    QString distPath = findDistPath();
    QString backupPath = distPath + "_backup";
    QDir().rename(distPath, backupPath);

    if (copyRecursively(zipDistPath, distPath)) {
        qDebug() << "[UpdateManager] dist 替换成功";
        QDir(backupPath).removeRecursively();
        writeVersionToConfig(m_remoteVersion);
    } else {
        qWarning() << "[UpdateManager] dist 替换失败，恢复备份";
        QDir(distPath).removeRecursively();
        QDir().rename(backupPath, distPath);
    }

    QDir(m_tempExtractDir).removeRecursively();
    if (m_progress) { m_progress->close(); m_progress->deleteLater(); m_progress = nullptr; }
    emit finished();
}
