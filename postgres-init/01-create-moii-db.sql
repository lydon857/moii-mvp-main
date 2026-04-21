-- 首次启动时自动执行:在 dify 数据库之外,额外创建 moii 数据库
-- Postgres 官方镜像会在 POSTGRES_DB(dify) 创建完成后,执行这个目录下的 *.sql
CREATE DATABASE moii;
\c moii
CREATE EXTENSION IF NOT EXISTS vector;
