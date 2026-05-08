-- LightRAG naive 模式的专用数据库（与 dify / moii 业务库隔离）
-- 首次启动时执行。LightRAG 容器首次连接会自动建表。
-- PostgreSQL 不支持 CREATE DATABASE IF NOT EXISTS，用条件子查询绕过；
-- 重复 init（已存在 data volume）时不会报错。
SELECT 'CREATE DATABASE moii_rag'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'moii_rag')\gexec
\c moii_rag
CREATE EXTENSION IF NOT EXISTS vector;
