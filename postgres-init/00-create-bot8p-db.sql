-- bot8p M1 / F7：独立 bot8p 库
-- 该文件让 langgraph-bot8p 容器 lifespan ensure 能找到目标库（实际表 DDL 由 01-create-bot8p-tables.sql 提供）
-- 注意：Postgres 官方镜像按字母序跑 *.sql；该 00- 前缀确保比 01-create-moii-db.sql 更早执行
--      （历史上 01-create-moii-db.sql 同样含 CREATE DATABASE moii，互相独立）
SELECT 'CREATE DATABASE bot8p'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'bot8p')\gexec
