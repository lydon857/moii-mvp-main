FROM python:3.12-slim

WORKDIR /app

# 安装依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 非特权用户运行
RUN useradd -m -s /bin/bash appuser

# 复制代码
COPY . .
RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8100

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8100"]
