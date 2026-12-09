-- MySQL 建表脚本（MCP 工具服务的数据源）
CREATE DATABASE IF NOT EXISTS doc_agent DEFAULT CHARSET utf8mb4;
USE doc_agent;

-- 文档元信息表：query_doc_meta 工具的数据源
-- doc_id = 文件名 md5 前 8 位，由 ingest 流水线生成并 upsert，无需手工维护
CREATE TABLE IF NOT EXISTS documents (
  doc_id     VARCHAR(16) PRIMARY KEY,
  title      VARCHAR(200) NOT NULL,
  author     VARCHAR(50)  DEFAULT '我自己',
  directory  VARCHAR(200) DEFAULT '',
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- chunk 原文表：count_keyword 工具的数据源（source of truth；Chroma 只做向量索引）
CREATE TABLE IF NOT EXISTS doc_chunks (
  id      BIGINT PRIMARY KEY AUTO_INCREMENT,
  doc_id  VARCHAR(16) NOT NULL,
  locator VARCHAR(200),           -- page=3 或 heading=xxx
  content TEXT,
  KEY idx_doc (doc_id)
);

-- 只读账号（口径："只读连接控制"）：应用/MCP 用这个账号连库，只有 SELECT 权限，
-- 即使模型被诱导生成写语句也执行不了——与工具白名单、入参校验构成纵深防御
-- CREATE USER 'doc_reader'@'localhost' IDENTIFIED BY '自己改密码';
-- GRANT SELECT ON doc_agent.* TO 'doc_reader'@'localhost';
