# Milvus 集合结构设计

Milvus v3.0.7（standalone，`127.0.0.1:19530`），默认 database，两个 collection：

| Collection | 用途 | 数据来源 | 当前条数 |
|---|---|---|---|
| `edurag_docs` | 知识库子块向量（RAG 检索） | `EduData/processed/chunks/edurag_docs_chunks.jsonl` | 98 |
| `faq_questions` | 高频 FAQ 问题向量（相似度 ≥ 0.85 直接返回答案） | MySQL `subjects_kg.faq` | 463 |

向量：bge-m3 dense 1024 维（已 L2 归一化，IP 内积 = 余弦相似度）+ bge-m3 sparse 稀疏向量（词表 250002，`{token_id: weight}`）。
嵌入方式：独立 embedding 服务 `embedding_service/`（FastAPI 8003，`POST /embed`，模型 `/home/user9763/models/bge-m3`，dense+sparse 一次生成）；入库走 `scripts/ingest_milvus.py`，查询走 `algorithm/app/embedding.py`。

---

## 1. `edurag_docs`（知识库子块）

### 字段（enable_dynamic_field=false）

| 字段 | 类型 | 长度 | 说明 |
|---|---|---|---|
| `id` | VARCHAR | 64 | 主键 = `chunk_id`，如 `a1_p0_c0` |
| `article_id` | INT64 | — | 所属文章 id（对应 MySQL `articles.id`） |
| `parent_id` | VARCHAR | 64 | 父块 id，如 `a1_p0`（对应 MySQL `doc_parents.parent_id`） |
| `text` | VARCHAR | 1024 | 子块正文（≤300 字，实际最长 300） |
| `dense_vector` | FLOAT_VECTOR | dim=1024 | bge-m3 dense 向量 |
| `sparse_vector` | SPARSE_FLOAT_VECTOR | — | bge-m3 sparse 词法权重 `{token_id: weight}` |
| `source` | VARCHAR | 50 | 学科来源，如 `ai`（检索过滤用） |

**不再存 `parent_content`**：父块全文在 MySQL `doc_parents` 表，检索按 `parent_id` 回表取（避免每个子块复制一份父块）。

### 索引

| 字段 | 索引类型 | 度量 | 参数 |
|---|---|---|---|
| `dense_vector` | HNSW | IP | `M=16, efConstruction=200`（搜索 `ef=64`） |
| `sparse_vector` | SPARSE_INVERTED_INDEX | IP | `drop_ratio_build=0.2` |

### 检索方式

1. 查询文本用 bge-m3 编码为 dense + sparse
2. `hybrid_search`：dense(`IP`, `ef=64`) + sparse(`IP`)，`WeightedRanker(1.0, 0.7)`，`limit=k`（参考 3~5），`expr = source == '<filter>'`（可选）
3. 命中子块后按 `parent_id` 去重（保留最高分）→ 查 MySQL `doc_parents` 取父块全文（或启动时加载进内存字典）
4. `bge-reranker-large`（`/home/user9763/models/bge-reranker-large`）对（query, 父块）重排 → 取前 `candidate_m=2` 个父块送 LLM

---

## 2. `faq_questions`（高频问题向量）

### 字段（enable_dynamic_field=false）

| 字段 | 类型 | 长度 | 说明 |
|---|---|---|---|
| `id` | INT64 | — | 主键，与 MySQL `faq.id` 一一对应 |
| `question` | VARCHAR | 1024 | 标准问题（展示/调试用） |
| `subject_name` | VARCHAR | 50 | 学科名称（Python学科 / JAVA学科） |
| `dense_vector` | FLOAT_VECTOR | dim=1024 | bge-m3 问题向量 |

### 索引

| 字段 | 索引类型 | 度量 | 参数 |
|---|---|---|---|
| `dense_vector` | HNSW | IP | `M=16, efConstruction=200`（搜索 `ef=64`） |

### 检索方式（FAQ 快路径）

1. 用户问题用 bge-m3 编码成 dense 向量（与入库同一模型）
2. `faq_questions` 检索 top1（可取 top2 看分差）
3. `IP（余弦）≥ 0.85` → 用 `id` 回 MySQL 查 `faq.answer`（`is_enabled=1`）并 `hit_count+1`，直接返回，不调 LLM
4. `< 0.85` → 走 `edurag_docs` 的 RAG 流程

> 实测：问题与库中原文完全一致时 top1 = 0.9999；阈值 0.85 较严格，同义改写一般低于 0.85，后续可按真实日志调阈值。

---

## 3. 相关存储

| 存储 | 内容 |
|---|---|
| MySQL `articles` | 文章级：id、title、source、file_name、file_type、url、publish_date、content（清洗全文）、content_hash |
| MySQL `doc_parents` | 父块：parent_id、article_id、seq、text（≤1200 字） |
| `EduData/processed/clean/` | 清洗后的纯文本（`*.txt` + manifest + stats） |
| `EduData/processed/chunks/` | 构建产物：`edurag_docs_chunks.jsonl`（98 条，不带 parent_content）、`edurag_docs_parents.jsonl`（18 条）、`chunk_stats.json` |

入库脚本：
- `scripts/clean_docs.py`：原始文档 → 清洗文本
- `scripts/chunk_docs.py`：清洗文本 → 父/子块 JSONL（docx 跳过，article_id 顺序分配）
- `scripts/ingest_mysql.py`：写入 MySQL `articles`、`doc_parents`
- `scripts/ingest_milvus.py`：重建 `edurag_docs`、`faq_questions` 并写入 dense+sparse 向量
