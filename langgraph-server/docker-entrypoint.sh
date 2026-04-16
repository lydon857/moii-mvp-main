#!/bin/sh
# docker-entrypoint.sh — 保证 /app/.cache 对 appuser 可写
#
# 为什么需要：docker-compose 在 /app/.cache 挂了 named volume
# (langgraph_model_cache)。Docker 首次创建挂点 owner 默认是 root，
# 容器以 appuser 启动时无法写入 → faster-whisper 下载模型报权限错误。
#
# 解决：容器以 root 启动，chown 挂点后 gosu 降权到 appuser 执行 CMD。
set -e

CACHE_DIR=/app/.cache

if [ "$(id -u)" = "0" ]; then
    mkdir -p "$CACHE_DIR/huggingface"
    chown -R appuser:appuser "$CACHE_DIR"
    exec gosu appuser "$@"
else
    # 已是非 root（例如外部覆盖 user），尽力而为
    mkdir -p "$CACHE_DIR/huggingface" 2>/dev/null || true
    exec "$@"
fi
