FROM python:3.12-slim

WORKDIR /app

# 系统依赖：libgomp1 for ctranslate2, ffmpeg for faster-whisper 音频解码
RUN apt-get update && apt-get install -y --no-install-recommends \
      libgomp1 ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# 安装依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 非特权用户运行
RUN useradd -m -s /bin/bash appuser

# 复制代码
COPY . .
# HF / whisper 模型缓存目录（docker-compose 挂 volume 持久化）
RUN mkdir -p /app/.cache/huggingface && chown -R appuser:appuser /app
ENV HF_HOME=/app/.cache/huggingface \
    XDG_CACHE_HOME=/app/.cache

USER appuser

EXPOSE 8100

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8100"]
