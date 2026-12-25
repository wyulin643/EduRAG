# algorithm

算法端 / RAG 问答服务，FastAPI，默认端口 8001。

```bash
# 安装依赖（在 EduRAG conda 环境中）
pip install -r requirements.txt

# 启动 / 停止（需先启动 embedding / rerank / MySQL / Milvus）
./scripts/start.sh
./scripts/stop.sh
```

入口：`app/main.py`（`uvicorn app.main:app`），健康检查 `GET /health`。

## 依赖服务

| 依赖 | 地址 | 用途 |
|---|---|---|
| Embedding 服务 | `http://127.0.0.1:8003`（`EMBEDDING_BASE_URL`） | bge-m3 查询编码（dense + sparse） |
| Rerank 服务 | `http://127.0.0.1:8004`（`RERANK_BASE_URL`） | bge-reranker-large 父块重排 |
| MySQL | `127.0.0.1:3306`（库 `subjects_kg`） | 会话历史、FAQ、用户文档父块/文章 |
| Milvus | `127.0.0.1:19530` | `edurag_docs` 混合检索、`faq_questions` FAQ 检索 |
| DeepSeek API | `DEEPSEEK_BASE_URL` | 回答生成（`deepseek-flash`，关闭 thinking） |

## 模块

- `app/main.py`：FastAPI 入口与路由（`/api/query`、`/api/stream`、`/api/history/{session_id}`）
- `app/pipeline.py`：问答编排（问候语 → FAQ 快路径 → RAG 检索+重排 → 生成 → 写历史），记录 `qa_start` / `qa_end` / `qa_error` 等结构化日志
- `app/retriever.py`：Milvus 混合检索（dense 1.0 + sparse 0.7）→ 按 parent_id 去重 → 取父块 → 重排
- `app/embedding.py` / `app/reranker.py`：HTTP 调用 8003 / 8004（不加载本地模型）
- `app/generator.py`：DeepSeek 流式生成 + token 用量日志
- `app/db.py`：MySQL 会话历史与父块查询
- `app/faq.py`：FAQ 向量检索（阈值 0.85）+ 命中计数
- `app/timing.py`：`@timed` / `@timed_stream` 链路耗时统计

## 接口

完整请求/响应字段见 [../docs/api.md](../docs/api.md)，Swagger：http://localhost:8001/docs

- `GET /health`、`GET /info`
- `POST /api/query`：非流式问答，返回 `answer`、`source`、`citations`、`session_id`、`processing_time`、`timings`
- `POST /api/retrieve`：混合检索测试接口，支持 `collection`（默认 `edurag_docs`）、`source_filter`、`top_k`、`top_n`、`with_rerank`；返回动态非向量字段 + `similarity` + `retrieval_time` / `timings`
- `POST /api/stream`：SSE 流式问答（`start` / `token` / `end`，`end` 带 `timings`）
- `GET /api/history/{session_id}`、`DELETE /api/history/{session_id}`

响应头会返回 `X-Request-ID`；结构化日志在 `logs/algorithm.jsonl`，详见 [../docs/services.md](../docs/services.md)。
