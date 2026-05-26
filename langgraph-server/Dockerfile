FROM python:3.12-slim

WORKDIR /app

# 国内构建：apt + pip 都换清华源（deb.debian.org / pypi.org 在国内不稳）
# Debian 13 (trixie) 用 DEB822 格式 /etc/apt/sources.list.d/debian.sources，安全源也合并到 deb.debian.org/debian-security
RUN sed -i 's|http://deb.debian.org|https://mirrors.tuna.tsinghua.edu.cn|g' /etc/apt/sources.list.d/debian.sources

# 系统依赖：libgomp1 for ctranslate2, ffmpeg for faster-whisper 音频解码
# gosu: entrypoint 里降权到 appuser，同时保证能 chown 已挂载的 docker volume
# gcc/python3-dev: arm64 上 psutil 等部分 transitive dep 无 aarch64 wheel 需源码编译
RUN apt-get update && apt-get install -y --no-install-recommends \
      libgomp1 ffmpeg ca-certificates gosu gcc python3-dev \
    && rm -rf /var/lib/apt/lists/*

# 安装依赖
COPY requirements.txt .
RUN pip install --no-cache-dir \
      -i https://pypi.tuna.tsinghua.edu.cn/simple \
      -r requirements.txt

# 非特权用户运行
RUN useradd -m -s /bin/bash appuser

# 复制代码
COPY . .
# HF / whisper 模型缓存目录（docker-compose 挂 volume 持久化）
RUN mkdir -p /app/.cache/huggingface && chown -R appuser:appuser /app
ENV HF_HOME=/app/.cache/huggingface \
    XDG_CACHE_HOME=/app/.cache

# entrypoint 负责 chown 挂载卷后 gosu 降权到 appuser
COPY docker-entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# 保持 root 启动，交由 entrypoint 降权；不再硬编码 USER appuser
# APP 环境变量决定启动哪个 server（moii 或 bot8p）
ENV APP=moii

EXPOSE 8100 8200

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["sh", "-c", "uvicorn apps.${APP}.main:app --host 0.0.0.0 --port ${SERVER_PORT:-8100}"]
