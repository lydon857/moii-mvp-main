FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir \
      -i https://pypi.tuna.tsinghua.edu.cn/simple \
      -r requirements.txt

COPY . .

# APP 环境变量决定启动哪个 API server
# billing(:8001) | maintenance(:8002) | menu(:8003) | memory(:8004) | user(:8005)
ENV APP=billing
ENV SERVER_PORT=8001

EXPOSE 8001 8002 8003 8004 8005

CMD ["sh", "-c", "uvicorn apps.${APP}.main:app --host 0.0.0.0 --port ${SERVER_PORT}"]
