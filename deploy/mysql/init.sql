-- EduRAG MySQL 初始化脚本（数据库 + 表结构）
-- 说明：MySQL 镜像只会在数据目录为空时自动执行 /docker-entrypoint-initdb.d 下的脚本；
--       已有数据卷时手动执行：docker exec -i edurag-mysql mysql -uroot -p123456 < deploy/mysql/init.sql

CREATE DATABASE IF NOT EXISTS subjects_kg
    DEFAULT CHARACTER SET utf8mb4
    DEFAULT COLLATE utf8mb4_unicode_ci;

USE subjects_kg;

-- ---------- 高频 FAQ 问答表 ----------
CREATE TABLE IF NOT EXISTS faq (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键，与 Milvus faq_questions.id 对应',
    subject_name  VARCHAR(50)  NOT NULL COMMENT '学科名称',
    question      VARCHAR(500) NOT NULL COMMENT '标准问题',
    answer        TEXT         NOT NULL COMMENT '标准答案',
    question_hash CHAR(32)     NOT NULL COMMENT 'md5(question)，唯一键防重复导入',
    hit_count     INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '命中次数',
    is_enabled    TINYINT(1)   NOT NULL DEFAULT 1 COMMENT '1 启用 / 0 停用',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (id),
    UNIQUE KEY uk_question_hash (question_hash),
    KEY idx_subject (subject_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='高频 FAQ 问答表';

-- ---------- 会话历史表 ----------
CREATE TABLE IF NOT EXISTS conversations (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    session_id VARCHAR(36) NOT NULL COMMENT '会话 ID',
    question   TEXT NOT NULL COMMENT '用户问题',
    answer     TEXT NOT NULL COMMENT '系统回答',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (id),
    KEY idx_session_created (session_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='会话历史表';

-- ---------- 文章/文档表 ----------
CREATE TABLE IF NOT EXISTS articles (
    id            BIGINT UNSIGNED NOT NULL COMMENT 'article_id（与 Milvus 中 article_id 一致）',
    title         VARCHAR(255) NOT NULL COMMENT '标题',
    source        VARCHAR(50)  NOT NULL COMMENT '学科来源，如 ai',
    file_name     VARCHAR(255) NOT NULL COMMENT '原始文件名',
    file_type     VARCHAR(16)  NOT NULL COMMENT 'pdf / md ...',
    url           VARCHAR(500) NULL COMMENT '原文链接（可选）',
    publish_date  DATE NULL COMMENT '发布日期（可选）',
    content       MEDIUMTEXT NOT NULL COMMENT '清洗后全文',
    content_hash  CHAR(32) NOT NULL COMMENT 'md5(去空白后的全文)，用于去重',
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_content_hash (content_hash),
    KEY idx_source (source)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='文章/文档表';

-- ---------- 父块表 ----------
CREATE TABLE IF NOT EXISTS doc_parents (
    parent_id  VARCHAR(64) NOT NULL COMMENT '父块ID，如 a1_p0',
    article_id BIGINT UNSIGNED NOT NULL COMMENT '所属文章 id',
    seq        INT UNSIGNED NOT NULL COMMENT '文章内顺序（从 0 开始）',
    text       TEXT NOT NULL COMMENT '父块文本（≤1200 字）',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (parent_id),
    KEY idx_article_seq (article_id, seq),
    CONSTRAINT fk_parent_article FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='父块表';
