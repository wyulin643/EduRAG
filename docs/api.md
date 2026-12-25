# EduRAG 接口文档

本文档记录各服务对外接口的请求/响应约定。FastAPI 会自动生成 Swagger 文档，可与本文档对照查看：

| 服务 | 地址 | Swagger |
|---|---|---|
| 算法端 algorithm | http://localhost:8001 | http://localhost:8001/docs |
| Embedding 服务 | http://localhost:8003 | http://localhost:8003/docs |
| Rerank 服务 | http://localhost:8004 | http://localhost:8004/docs |
| 后端 backend | http://localhost:8080 | http://localhost:8080/docs |

## 接口总览

| 服务 | 方法 | 路径 | 说明 |
|---|---|---|---|
| 算法端 | GET | `/health` | 健康检查 |
| 算法端 | GET | `/info` | 模型与中间件配置 |
| 算法端 | POST | `/api/query` | 非流式问答（greeting / faq / rag） |
| 算法端 | POST | `/api/retrieve` | 混合检索测试（支持 `collection`、`source_filter`、`top_k`、`top_n`、`with_rerank`） |
| 算法端 | POST | `/api/stream` | 流式问答（SSE） |
| 算法端 | GET | `/api/history/{session_id}` | 查询最近 5 轮会话历史 |
| 算法端 | DELETE | `/api/history/{session_id}` | 清空会话历史 |
| Embedding | GET | `/health` | 模型加载状态与设备 |
| Embedding | POST | `/embed` | 文本编码：dense（1024 维）+ sparse |
| Rerank | GET | `/health` | 模型加载状态与设备 |
| Rerank | POST | `/rerank` | 候选文档重排（按分数降序） |
| 后端 | GET | `/health` | 健康检查 |
| 后端 | GET | `/info` | 模型与中间件配置 |

## 通用约定

- 协议：本地开发为 HTTP/1.1；请求和响应均为 UTF-8 JSON（SSE 接口除外，见 `/api/stream`）。
- CORS：算法端允许 `http://localhost:5173` / `http://127.0.0.1:5173`（本地静态测试页）跨域访问，并暴露响应头 `X-Request-ID`。
- 请求头 `X-Request-ID`（可选）：调用方可以传入，未传时服务自动生成 16 位十六进制字符串；响应头 `X-Request-ID` 会返回同一个值。
- 算法端调用 Embedding / Rerank 服务时会自动透传 `X-Request-ID` 和 `X-Session-ID`，用于跨服务串联结构化日志（见 [services.md](services.md) 的"结构化日志"）。
- 校验错误：HTTP 422，FastAPI 标准格式：
  ```json
  {"detail": [{"type": "missing", "loc": ["body", "query"], "msg": "Field required", "input": {}}]}
  ```
- 服务内部错误：HTTP 500，Embedding / Rerank 返回 `{"detail": "embedding failed: ..."}` / `{"detail": "rerank failed: ..."}`；算法端未捕获异常返回纯文本 `Internal Server Error`，同时写 `qa_error` 日志（含异常堆栈）。

---

## 一、算法端（algorithm，端口 8001）

### 问答流程

1. 问候语正则匹配 → `source="greeting"`
2. FAQ 向量检索（`faq_questions`，bge-m3 dense 内积相似度 ≥ 0.85）→ 命中则取 MySQL `faq.answer`，`hit_count+1`，`source="faq"`
3. 知识库混合检索（`edurag_docs`，dense 权重 1.0 + sparse 权重 0.7，取 top_k=5）→ 按 `parent_id` 去重 → MySQL 取父块全文 → bge-reranker-large 重排取 top_n=2 → DeepSeek 流式生成（关闭思考过程，temperature=0.3）→ `source="rag"`
4. 每轮问答写入 MySQL `conversations`，每个 `session_id` 只保留最近 5 轮

### GET /health

健康检查。

```json
{"status": "ok", "service": "algorithm"}
```

### GET /info

返回当前模型与中间件连接配置。

```json
{
  "llm_model": "deepseek-flash",
  "embedding_model": "BAAI/bge-m3",
  "reranker_model": "/home/user9763/models/bge-reranker-large",
  "milvus": "127.0.0.1:19530",
  "redis": "127.0.0.1:6379",
  "mysql": "127.0.0.1:3306"
}
```

### POST /api/query（非流式问答）

请求体：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | string | 是 | 用户问题 |
| `source_filter` | string \| null | 否 | 按 Milvus `edurag_docs.source` 字段精确过滤（如 `"pdf"` / `"md"`） |
| `session_id` | string \| null | 否 | 会话 id，不传则自动生成 UUID，并在响应中返回 |

请求示例：

```bash
curl -s -X POST http://127.0.0.1:8001/api/query \
  -H "Content-Type: application/json" \
  -d '{"query": "AI学科的课程内容是什么", "session_id": "demo-001"}'
```

响应体：

| 字段 | 类型 | 说明 |
|---|---|---|
| `answer` | string | 模型回复/FAQ 答案/问候语 |
| `source` | string | `greeting` / `faq` / `rag` |
| `citations` | array | 引用列表；greeting 为空数组 |
| `session_id` | string | 会话 id |
| `processing_time` | number | 服务端处理总耗时（秒） |
| `timings` | array | 各环节耗时明细，元素为 `{"name": string, "seconds": number}`，`llm_stream` 额外带 `ttft`（首 token 延迟，秒） |

`citations` 元素结构：

- RAG 文档引用：
  ```json
  {
    "type": "doc",
    "parent_id": "a2_p0",
    "article_id": 2,
    "title": "人工智能就业课课程大纲",
    "file_name": "...",
    "source": "md",
    "score": 0.7351,
    "rerank_score": 0.9688
  }
  ```
  `score` 为 Milvus 混合检索融合分数，`rerank_score` 为 bge-reranker-large 重排分数。
- FAQ 引用：
  ```json
  {
    "type": "faq",
    "faq_id": 12,
    "question": "用上下文管理器实现函数运行时间的计算?",
    "subject_name": "Python",
    "score": 0.9999
  }
  ```

`timings` 中可能出现的 `name`：

| name | 说明 |
|---|---|
| `faq_search` | FAQ 检索（内部包含一次 `embed_query`） |
| `embed_query` | 调 Embedding 服务编码查询（dense + sparse） |
| `mysql_get_history` | 读取会话历史 |
| `milvus_hybrid_search` | Milvus dense+sparse 混合检索 |
| `mysql_fetch_parents` | 按 parent_id 取父块全文 |
| `rerank` | 调 Rerank 服务重排 |
| `retrieve_documents` | 检索总计（内部包含 `embed_query` / `milvus_hybrid_search` / `mysql_fetch_parents` / `rerank`） |
| `llm_stream` | LLM 流式生成总耗时 + `ttft` |
| `mysql_add_history` | 写入会话历史 |

> 注意嵌套关系：顶层顺序是 `faq_search` → `mysql_get_history` → `retrieve_documents` → `llm_stream` → `mysql_add_history`，求和时不要重复累加被嵌套的子项（如 `embed_query`、`rerank`）。

响应示例（RAG）：

```json
{
  "answer": "根据《人工智能就业课课程大纲》资料，AI学科（人工智能开发学科）的课程内容主要包括……",
  "source": "rag",
  "citations": [
    {"type": "doc", "parent_id": "a2_p0", "article_id": 2, "title": "人工智能就业课课程大纲",
     "file_name": null, "source": "md", "score": 0.7351, "rerank_score": 0.9688},
    {"type": "doc", "parent_id": "a2_p1", "article_id": 2, "title": "人工智能就业课课程大纲",
     "file_name": null, "source": "md", "score": 0.6363, "rerank_score": 0.5742}
  ],
  "session_id": "demo-001",
  "processing_time": 1.9,
  "timings": [
    {"name": "embed_query", "seconds": 0.0966},
    {"name": "faq_search", "seconds": 0.1046},
    {"name": "mysql_get_history", "seconds": 0.0053},
    {"name": "embed_query", "seconds": 0.1001},
    {"name": "milvus_hybrid_search", "seconds": 0.0088},
    {"name": "mysql_fetch_parents", "seconds": 0.0053},
    {"name": "rerank", "seconds": 0.0382},
    {"name": "retrieve_documents", "seconds": 0.153},
    {"name": "llm_stream", "seconds": 1.5884, "ttft": 0.5701},
    {"name": "mysql_add_history", "seconds": 0.0486}
  ]
}
```

### POST /api/retrieve（混合检索测试接口）

只做检索（不调用 LLM），可指定任意符合 schema 的 collection，便于用测试 collection 验证混合检索效果。

请求体：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | string | 是 | 检索问题 |
| `collection` | string \| null | 否 | 目标 collection，默认 `edurag_docs` |
| `source_filter` | string \| null | 否 | 按 `source` 字段精确过滤（collection 需有 `source` 字段） |
| `top_k` | int \| null | 否 | 混合检索召回子块数，默认 5（范围 1~100） |
| `top_n` | int \| null | 否 | 去重 + 取父块后的返回数，默认 2（范围 1~100） |
| `with_rerank` | bool | 否 | 是否调用 rerank 服务，默认 `true`；`false` 时 `docs` 按 `similarity` 降序取前 `top_n` 个 |

请求示例：

```bash
# 默认 collection
curl -s -X POST http://127.0.0.1:8001/api/retrieve \
  -H "Content-Type: application/json" \
  -d '{"query": "AI学科的课程内容是什么"}'

# 指定测试 collection + 关闭 rerank
curl -s -X POST http://127.0.0.1:8001/api/retrieve \
  -H "Content-Type: application/json" \
  -d '{"query": "向量检索与重排", "collection": "edurag_docs_test", "top_k": 3, "top_n": 1, "with_rerank": false}'
```

响应体：

| 字段 | 类型 | 说明 |
|---|---|---|
| `query` | string | 请求问题 |
| `collection` | string | 实际查询的 collection |
| `source_filter` | string \| null | 请求的过滤条件 |
| `top_k` / `top_n` | int | 实际使用的参数 |
| `with_rerank` | bool | 是否重排 |
| `retrieval_time` | number | 本次检索总耗时（秒） |
| `timings` | array | 各阶段耗时：`embed_query`、`milvus_hybrid_search`、`mysql_fetch_parents`、`rerank`（若开启）、`retrieve_with_details` |
| `hits` | array | Milvus 混合检索原始命中（最多 `top_k` 条） |
| `docs` | array | 按 `parent_id` 去重、取父块全文、重排后的文档（最多 `top_n` 条） |

字段说明：

- `hits[]`：**动态返回 collection 中除向量字段外的所有字段**（通过 `describe_collection` 自动读取 schema，例如 `edurag_docs` 为 `id`、`article_id`、`parent_id`、`text`、`source`；测试 collection 新增的标量字段也会自动返回），并额外带：
  - `similarity`：Milvus 混合检索 WeightedRanker 融合分数（原 `distance`，保留 4 位小数）
- `docs[]`：父块信息（`parent_id`、`article_id`、`seq`、`text`、`title`、`file_name`、`source`、`url`、`publish_date`）+ 公开字段：
  - `similarity`：该 parent 下子块的最高混合检索相似度
  - `rerank_score`：重排分数（仅 `with_rerank=true` 时返回，保留 4 位小数）

响应示例（默认 `edurag_docs`，`with_rerank=true`）：

```json
{
  "query": "AI学科的课程内容是什么",
  "collection": "edurag_docs",
  "source_filter": null,
  "top_k": 5,
  "top_n": 2,
  "with_rerank": true,
  "hits": [
    {
      "id": "a2_p0_c2",
      "article_id": 2,
      "parent_id": "a2_p0",
      "text": "……",
      "source": "ai",
      "similarity": 0.7351
    }
  ],
  "docs": [
    {
      "parent_id": "a2_p0",
      "article_id": 2,
      "seq": 0,
      "text": "……",
      "title": "人工智能就业课课程大纲",
      "file_name": null,
      "source": "ai",
      "url": null,
      "publish_date": null,
      "similarity": 0.7351,
      "rerank_score": 0.9688
    }
  ],
  "retrieval_time": 0.168,
  "timings": [
    {"name": "embed_query", "seconds": 0.1},
    {"name": "milvus_hybrid_search", "seconds": 0.01},
    {"name": "mysql_fetch_parents", "seconds": 0.005},
    {"name": "rerank", "seconds": 0.04},
    {"name": "retrieve_with_details", "seconds": 0.168}
  ]
}
```

错误：
- `404`：`{"detail": "collection not found: xxx"}`
- `400`：collection 缺少 `dense_vector` / `sparse_vector` 向量字段、字段类型不是向量，或传入 `source_filter` 但 collection 没有 `source` 字段
- `500`：其他检索异常 `{"detail": "retrieve failed: ..."}`

> 说明：`docs` 来自 MySQL `doc_parents`；如果测试 collection 的 `parent_id` 在 MySQL 中不存在，`docs` 为空，但 `hits` 仍会完整返回。

### POST /api/stream（流式问答，SSE）

与 `/api/query` 相同的请求体；响应为 `Content-Type: text/event-stream`，每个事件一行 `data: {json}\n\n`。

事件类型：

| type | 字段 | 说明 |
|---|---|---|
| `start` | `session_id` | 流开始 |
| `token` | `token` | 文本增量，多次推送；FAQ/问候语路径只推一次完整文本 |
| `end` | `session_id`、`source`、`citations`、`processing_time`、`timings` | 流结束；`timings` 同 `/api/query` |

请求示例：

```bash
curl -N -X POST http://127.0.0.1:8001/api/stream \
  -H "Content-Type: application/json" \
  -d '{"query": "AI学科的课程内容是什么", "session_id": "demo-stream"}'
```

响应示例：

```
data: {"type": "start", "session_id": "demo-stream"}

data: {"type": "token", "token": "根据"}

data: {"type": "token", "token": "《人工智能就业课课程大纲》"}

data: {"type": "end", "session_id": "demo-stream", "source": "rag", "citations": [...], "processing_time": 1.55, "timings": [...]}
```

> 流式响应可由 Nginx/Caddy 反代到 HTTPS，需关闭代理缓冲（`proxy_buffering off`）。

### GET /api/history/{session_id}

返回该会话最近 5 轮对话（按时间正序）。

```json
{
  "session_id": "demo-001",
  "history": [
    {"question": "上一轮问题", "answer": "上一轮回答"},
    {"question": "本轮问题", "answer": "本轮回答"}
  ]
}
```

### DELETE /api/history/{session_id}

清空该会话历史。

```json
{"status": "success", "session_id": "demo-001"}
```

---

## 二、Embedding 服务（embedding_service，端口 8003）

模型：`BAAI/bge-m3`（本地 `/home/user9763/models/bge-m3`，CUDA fp16）；一次前向同时返回 dense 与 sparse。

### GET /health

```json
{
  "status": "ok",
  "service": "embedding",
  "model": "BAAI/bge-m3",
  "model_path": "/home/user9763/models/bge-m3",
  "device": "cuda",
  "loaded": true
}
```

### POST /embed

请求体：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `texts` | string[] | 是 | 待编码文本列表，至少 1 条；单条/批量均可 |

请求示例：

```bash
curl -s -X POST http://127.0.0.1:8003/embed \
  -H "Content-Type: application/json" \
  -d '{"texts": ["AI学科的课程内容是什么"]}'
```

响应体：

| 字段 | 类型 | 说明 |
|---|---|---|
| `dense` | number[][] | 每条的 dense 向量，1024 维，已 L2 归一化 |
| `sparse` | object[] | 每条的稀疏词法权重 `{token_id: weight}`；**JSON 里 key 是字符串**，客户端需转回 int（见 `common/embedding_client.py`） |
| `count` | int | 输入条数 |
| `elapsed` | number | 服务端推理耗时（秒） |

响应示例：

```json
{
  "dense": [[0.0123, -0.0456, "…共 1024 维"]],
  "sparse": [{"12345": 0.4321, "67890": 0.1234}],
  "count": 1,
  "elapsed": 0.095
}
```

错误：入参为空/缺失返回 422；推理异常返回 500 `{"detail": "embedding failed: ..."}`。

---

## 三、Rerank 服务（rerank_service，端口 8004）

模型：`bge-reranker-large`（本地 `/home/user9763/models/bge-reranker-large`，CUDA fp16，max_length=512）。

### GET /health

```json
{
  "status": "ok",
  "service": "rerank",
  "model_path": "/home/user9763/models/bge-reranker-large",
  "device": "cuda",
  "loaded": true
}
```

### POST /rerank

请求体：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | string | 是 | 查询文本 |
| `documents` | string[] | 是 | 候选文档文本列表，可为空数组 |
| `top_n` | int \| null | 否 | 只返回前 top_n 条，需 ≥ 1；不传返回全部 |

请求示例：

```bash
curl -s -X POST http://127.0.0.1:8004/rerank \
  -H "Content-Type: application/json" \
  -d '{"query": "AI学科课程内容", "documents": ["今天天气很好", "AI学科涵盖自然语言处理和大模型开发"], "top_n": 2}'
```

响应体：

| 字段 | 类型 | 说明 |
|---|---|---|
| `results` | array | 按 `score` 降序；元素 `{"index": int, "score": number}`，`index` 为原 `documents` 下标 |
| `count` | int | 返回条数 |
| `elapsed` | number | 服务端推理耗时（秒） |

`documents` 为空数组时返回 `{"results": [], "count": 0, "elapsed": 0.0}`。

响应示例：

```json
{
  "results": [{"index": 1, "score": 0.992188}, {"index": 0, "score": 0.000117}],
  "count": 2,
  "elapsed": 0.0811
}
```

错误：缺失字段/`top_n < 1` 返回 422；推理异常返回 500 `{"detail": "rerank failed: ..."}`。

---

## 四、后端（backend，端口 8080）

当前仅提供基础接口，业务聚合接口后续接入。

### GET /health

```json
{"status": "ok", "service": "backend"}
```

### GET /info

```json
{
  "llm_model": "deepseek-flash",
  "embedding_model": "BAAI/bge-m3",
  "milvus": "127.0.0.1:19530",
  "redis": "127.0.0.1:6379"
}
```

---

## 相关配置默认值

配置统一在 `common/settings.py` 定义，可在项目根 `.env` 中用同名大写环境变量覆盖：

| 环境变量 / 字段 | 默认值 | 说明 |
|---|---|---|
| `FAQ_SIMILARITY_THRESHOLD` / `faq_similarity_threshold` | 0.85 | FAQ 命中阈值 |
| `RETRIEVAL_TOP_K` / `retrieval_top_k` | 5 | 混合检索召回数 |
| `RERANK_TOP_N` / `rerank_top_n` | 2 | 重排后保留父块数 |
| `EMBEDDING_PORT` / `embedding_port` | 8003 | Embedding 服务端口 |
| `RERANK_PORT` / `rerank_port` | 8004 | Rerank 服务端口 |
| `DEEPSEEK_MODEL` / `deepseek_model` | deepseek-flash | 生成模型（关闭 thinking） |
