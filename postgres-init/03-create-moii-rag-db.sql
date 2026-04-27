-- LightRAG naive 模式的专用数据库（与 dify / moii 业务库隔离）
-- 首次启动时执行。LightRAG 容器首次连接会自动建表。
CREATE DATABASE moii_rag;
\c moii_rag
CREATE EXTENSION IF NOT EXISTS vector;
