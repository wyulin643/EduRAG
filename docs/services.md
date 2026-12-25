# 基础服务接入信息

本文档记录本地开发环境中各服务的端口、账号密码、连接地址与健康检查。
正式环境的敏感配置请放到 `.env`（已被 `.gitignore` 忽略），文档中只写变量名。

## 端口总表

| 服务 | 宿主机地址 | 容器名 / 容器内地址 | 账号 / 密码 | 数据位置 |
|---|---|---|---|---|
| 后端 Backend（FastAPI） | http://localhost:8080 | — | 无 | `logs/backend.log` |
| 算法端 Algorithm（FastAPI） | http://localhost:8001 | — | 无 | `logs/algorithm.log` |
| Embedding 服务（bge-m3） | http://localhost:8003（`/embed`、`/health`） | —（宿主机进程） | 无 | 模型 `/home/user9763/models/bge-m3`，日志 `logs/embedding.log` |
| Rerank 服务（bge-reranker-large） | http://localhost:8004（`/rerank`、`/health`） | —（宿主机进程） | 无 | 模型 `/home/user9763/models/bge-reranker-large`，日志 `logs/rerank.log` |
| 前端 Frontend | http://localhost:5173 | — | — | 待初始化 |
| Attu（Milvus GUI） | http://localhost:8000 | `milvus-attu` / `:3000` | 首次访问自行创建管理员 | 命名卷 `edurag-infra_attu-data` |
| Milvus | `127.0.0.1:19530`（gRPC）、`127.0.0.1:9091`（健康检查） | `milvus-standalone` / `milvus-standalone:19530` | 无鉴权 | `deploy/volumes/milvus` |
| etcd | 不对外暴露 | `milvus-etcd` / `etcd:2379` | 无鉴权 | `deploy/volumes/etcd` |
| MinIO | 不对外暴露 | `milvus-minio` / `minio:9000` | `minioadmin` / `minioadmin` | `deploy/volumes/minio` |
| Redis | `127.0.0.1:6379` | `edurag-redis` / `redis:6379` | 无密码 | `deploy/volumes/redis` |
| MySQL | `127.0.0.1:3306` | `edurag-mysql` / `mysql:3306` | `root` / `123456`（库 `subjects_kg`） | `deploy/volumes/mysql` |

> 说明：宿主机地址用于在 WSL 里运行的应用（backend/algorithm）连接；容器内地址用于 Docker 网络 `milvus` 内互相访问。

## Redis

- 版本：8.8.6
- 地址：`127.0.0.1:6379`
- 密码：无（仅绑定 `127.0.0.1`，不要改成对外监听）
- 持久化：已开启 AOF（`--appendonly yes`）
- 环境变量：`REDIS_HOST`、`REDIS_PORT`（见 `.env.example`）
- 常用命令：
  ```bash
  docker exec -it edurag-redis redis-cli ping          # -> PONG
  docker exec -it edurag-redis redis-cli info server   # 查看版本等信息
  ```
- 数据目录：`deploy/volumes/redis`

## MySQL

- 版本：8.4（8.4.10）
- 地址：`127.0.0.1:3306`（仅绑定本机）
- 账号 / 密码：`root` / `123456`
- 默认数据库：`subjects_kg`（字符集 `utf8mb4` / 排序规则 `utf8mb4_unicode_ci`）
- 容器名：`edurag-mysql`，镜像 `mysql:8.4`
- 数据目录：`deploy/volumes/mysql`
- 环境变量：`MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_DATABASE`（见 `.env.example` / `common/settings.py`）
- 初始化 SQL：`deploy/mysql/init.sql`（建库 `subjects_kg` + `faq` / `conversations` 两张表；已挂载到容器 `/docker-entrypoint-initdb.d/01-init.sql`，数据目录为空时自动执行）
- 数据表：`faq`（高频 FAQ，已导入 463 条）、`conversations`（会话历史，运行时写入）、`articles`（文章，2 篇）、`doc_parents`（父块，18 条）
- FAQ 导入脚本：`scripts/import_faq.py`（从 `IT/EduData/mysql_qa/data/JP学科知识问答.csv` 导入，按 `question_hash` 幂等）
- 连接示例（Python / PyMySQL）：
  ```python
  import pymysql
  conn = pymysql.connect(host="127.0.0.1", port=3306, user="root",
                         password="123456", database="subjects_kg", charset="utf8mb4")
  ```
- 常用命令：
  ```bash
  docker exec -it edurag-mysql mysql -uroot -p123456 -e "SHOW DATABASES;"
  docker exec -it edurag-mysql mysql -uroot -p123456 subjects_kg
  ```

## Milvus（standalone）

- 版本：v3.0.7
- gRPC 地址：`127.0.0.1:19530`（应用连这个）
- 健康检查：`http://127.0.0.1:9091/healthz`
- 鉴权：本地默认无鉴权（未开启 Milvus 账号密码）
- 依赖：etcd（元数据）+ MinIO（对象存储），均由 compose 管理
- 容器内：`milvus-standalone:19530`，`etcd:2379`，`minio:9000`
- 环境变量：`MILVUS_HOST`、`MILVUS_PORT`
- 写入数据位置：`deploy/volumes/milvus`
- 启动后约 30 秒才能就绪（`scripts/start.sh` 已带 `--wait` 等待健康）

## Attu（Milvus 可视化管理界面）

- 版本：v3.2.0（zilliz/attu:v3.2.0）
- 地址：http://localhost:8000（容器内 3000 端口映射到宿主机 8000）
- 账号／密码：**没有默认账号**。首次打开会显示 "Create admin account" 页面，自行创建管理员账号密码；之后登录使用
- 添加 Milvus 连接：登录后在界面中添加连接，Host 填 `milvus-standalone`，Port 填 `19530`（Attu 与 Milvus 在同一个 docker 网络 `milvus` 内）
- 数据：管理员账号、连接配置存于命名卷 `edurag-infra_attu-data`
- 说明：v3 起连接信息在界面里管理；compose 里的 `MILVUS_URL` 环境变量不生效，可忽略

## Embedding 服务（bge-m3，FastAPI）

- 目录：`embedding_service/`，端口 **8003**，已纳入 `scripts/start.sh` / `stop.sh` / `status.sh`
- 模型：`BAAI/bge-m3`，本地路径 `/home/user9763/models/bge-m3`（`BGE_M3_MODEL_PATH`）
- 地址：`http://127.0.0.1:8003`
  - `POST /embed`：入参 `{"texts": ["...", ...]}`，返回 dense（1024 维，已 L2 归一化）+ sparse（`{token_id: weight}`，JSON 里 key 为字符串）
  - `GET /health`：返回模型加载状态与设备
- 启动（lifespan）时加载并预热模型（约 15s，`start.sh` 会轮询 `/health` 等就绪），算法端和入库脚本都不再各自加载模型
- 调用方：算法端 `algorithm/app/embedding.py`、入库脚本 `scripts/ingest_milvus.py`（统一走 `common/embedding_client.py`）
- 测试：`~/miniconda3/envs/EduRAG/bin/python scripts/bge_m3_embed.py`
- 日志：`logs/embedding.log`，PID 文件：`.run/embedding.pid`
- 历史说明：之前用 vLLM（8002，OpenAI 兼容 `/v1/embeddings`）只能返回 dense，不支持混合检索需要的 sparse，已停用；vLLM 环境与命令保留在 [backend/README.md](../backend/README.md) 备查

## Rerank 服务（bge-reranker-large，FastAPI）

- 目录：`rerank_service/`，端口 **8004**，已纳入 `scripts/start.sh` / `stop.sh` / `status.sh`
- 模型：`bge-reranker-large`，本地路径 `/home/user9763/models/bge-reranker-large`（`BGE_RERANKER_MODEL_PATH`），CUDA 时 fp16、`max_length=512`
- 地址：`http://127.0.0.1:8004`
  - `POST /rerank`：入参 `{"query": "...", "documents": ["...", ...], "top_n": 2}`，返回 `{"results": [{"index": 原下标, "score": 分数}], "count": N, "elapsed": 秒}`（按分数降序）
  - `GET /health`：返回模型加载状态与设备
- 启动（lifespan）时加载并预热模型（约 10~15s，`start.sh` 会轮询 `/health` 等就绪），算法端不再加载 reranker
- 调用方：算法端 `algorithm/app/reranker.py`（走 `common/rerank_client.py`）
- 日志：`logs/rerank.log`，PID 文件：`.run/rerank.pid`

## MinIO

- 仅由 Milvus 内部使用，**未映射到宿主机**
- 容器内地址：`minio:9000`（Console `:9001` 未对外发布）
- 账号 / 密码：`minioadmin` / `minioadmin`（compose 中的本地默认值，仅限本地开发）
- 数据目录：`deploy/volumes/minio`

## etcd

- 仅由 Milvus 内部使用，**未映射到宿主机**
- 容器内地址：`etcd:2379`
- 鉴权：无
- 数据目录：`deploy/volumes/etcd`

## 项目配置

- 统一配置源：根目录 `.env`（模板 `.env.example`，不提交 git），由 `common/settings.py`（pydantic-settings）统一读取
- 包含：应用端口、DeepSeek LLM（`DEEPSEEK_*`）、Embedding 服务（`EMBEDDING_*`、`BGE_M3_*`）、Rerank 服务（`RERANK_*`、`BGE_RERANKER_*`）、Milvus / Redis 地址、日志（`LOG_*`）
- backend / algorithm：`from app.config import settings`；脚本：`from common.settings import settings`

## 结构化日志

- 接入服务：algorithm / embedding / rerank / backend（统一在 `common/logging_config.py` 配置）
- 文件：
  - `logs/<service>.log`：文本日志（stdout 重定向，含 uvicorn 访问日志 + 每次请求一行摘要）
  - `logs/<service>.jsonl`：JSON Lines 结构化日志，一行一条完整记录，按 `LOG_MAX_BYTES`（默认 10MB）轮转，保留 `LOG_BACKUP_COUNT`（默认 5）份
- 通用元字段：`timestamp`、`level`、`service`、`event`、`request_id`、`session_id`、`message`

### 算法端 `logs/algorithm.jsonl`（每次请求一条完整记录）

- `event: "retrieval"`（`POST /api/retrieve`）：
  ```json
  {
    "timestamp": "...", "level": "INFO", "service": "algorithm", "event": "retrieval",
    "request_id": "...", "message": "retrieval collection=edurag_docs hits=5 docs=2 time=0.500s",
    "request": {"query": "...", "collection": "edurag_docs", "source_filter": null, "top_k": 5, "top_n": 2, "with_rerank": true},
    "recall": {"count": 5, "items": [{"id": "...", "article_id": 2, "parent_id": "a2_p0", "text": "原 chunk 文本", "source": "ai", "similarity": 0.7351}]},
    "reranked": {"count": 2, "items": [{"parent_id": "a2_p0", "article_id": 2, "title": "...", "text": "父块全文", "source": "ai", "similarity": 0.7351, "rerank_score": 0.9688}]},
    "timings": {"total": 0.5, "stages": [
      {"name": "validate_collection", "seconds": 0.029},
      {"name": "embed_query", "seconds": 0.1623},
      {"name": "milvus_hybrid_search", "seconds": 0.2217},
      {"name": "mysql_fetch_parents", "seconds": 0.0094},
      {"name": "rerank", "seconds": 0.0776}
    ]}
  }
  ```
- `event: "qa"`（`POST /api/query`、`POST /api/stream`）：
  ```json
  {
    "timestamp": "...", "level": "INFO", "service": "algorithm", "event": "qa",
    "request_id": "...", "session_id": "...", "message": "qa source=rag time=3.088s chars=497 stream=False",
    "request": {"question": "...", "source_filter": null, "stream": false},
    "route": {"source": "rag", "citations": [{"type": "doc", "parent_id": "a2_p0", "score": 0.7351, "rerank_score": 0.9688}]},
    "answer": {"text": "完整回答", "chars": 497},
    "timings": {"total": 3.088, "stages": [
      {"name": "faq_search", "seconds": 0.1094},
      {"name": "mysql_get_history", "seconds": 0.0057},
      {"name": "retrieval", "seconds": 0.2241},
      {"name": "llm_stream", "seconds": 2.7325, "ttft": 0.8238},
      {"name": "mysql_add_history", "seconds": 0.0156}
    ]},
    "retrieval": {"collection": "edurag_docs", "params": {"source_filter": null, "top_k": 5, "top_n": 2, "with_rerank": true},
                  "recall": {"count": 5, "items": ["..."]}, "reranked": {"count": 2, "items": ["..."]},
                  "timings": {"total": 0.224, "stages": ["validate_collection", "embed_query", "milvus_hybrid_search", "mysql_fetch_parents", "rerank"]}},
    "llm": {"model": "deepseek-flash", "seconds": 2.7325, "ttft": 0.8238,
            "tokens": {"prompt": 1394, "completion": 291, "total": 1685, "reasoning": 0, "cached_prompt": 1152, "cache_hit": 1152}}
  }
  ```
  （greeting/faq 路径没有 `retrieval` / `llm` 字段，`timings.stages` 只有 `faq_search`、`mysql_add_history` 或为空）
- `event: "error"`：异常记录（`level` 为 WARNING/ERROR，含 `operation`（qa/retrieve）、`question`/`collection`、`error`、`exception`）
- `event: "service_start"` / `"service_stop"`：服务生命周期
- 注意：旧的碎片事件（逐阶段 `timing`、`http_request`、`llm_usage`、`qa_start`、`qa_end`、`retrieval_done`、`retrieve_start`、`retrieve_api`）已不再写入 JSONL；各阶段耗时统一放在每条记录的 `timings.stages` 中

### embedding / rerank / backend

- `logs/embedding.jsonl`：`embed_request`（`count`、`elapsed`、`preview`、`text_chars`）、`embed_error`、`model_loaded`、`service_start/stop`
- `logs/rerank.jsonl`：`rerank_request`（`query`、`doc_count`、`top_n`、`returned`、`elapsed`、`results`、`doc_previews`）、`rerank_error`、`model_loaded`、`service_start/stop`
- `logs/backend.jsonl`：`service_start/stop`（后续接入业务事件）
- 链路串联：每个 HTTP 请求生成 `X-Request-ID`（也接受客户端传入），响应头回写；算法端调用 embedding / rerank 时自动透传 `X-Request-ID` 和 `X-Session-ID`
- 旧日志已归档到 `logs/archive_before_log_restructure/`

## 业务接口文档（自动生成）

后端和算法端都是 FastAPI，接口文档随代码自动生成：

- 后端 Swagger：http://localhost:8080/docs （ReDoc：`/redoc`，OpenAPI JSON：`/openapi.json`）
- 算法端 Swagger：http://localhost:8001/docs
- 当前健康检查接口：`GET /health`，返回 `{"status":"ok","service":"backend"}`

## 常用运维命令

```bash
cd ~/IT/EduRAG

./scripts/start.sh            # 全部启动
./scripts/status.sh           # 查看容器状态 + 应用进程 + 健康检查
./scripts/stop.sh             # 全部停止（数据保留）

./scripts/start.sh backend    # 单独启动某一项：infra / embedding / rerank / algorithm / backend / frontend
./scripts/stop.sh backend

# 查看中间件日志
cd deploy && docker compose logs -f standalone   # 或 etcd / minio / redis / attu
```

## 安全注意事项

- Redis 无密码，目前只绑定 `127.0.0.1`；如需对外访问必须先设密码并修改绑定地址
- MinIO 的 `minioadmin/minioadmin` 是本地开发默认值，不要用于生产
- 以后如需添加真实密码、令牌，统一放根目录 `.env`（不被 git 跟踪），文档和代码里只引用环境变量名
- `deploy/volumes/` 和命名卷 `edurag-infra_attu-data` 保存了中间件数据，删除前确认已备份
