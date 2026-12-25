# EduRAG

教学 RAG 系统，采用 **前端 / 后端 / 算法端** 三端分离结构，中间件（Milvus、Redis、Attu 等）由 Docker Compose 管理。

## 目录结构

```
EduRAG/
├── frontend/                  # 静态交互测试页（原生 HTML/JS，端口 5173）
├── backend/                   # 业务后端（FastAPI，端口 8080）
│   ├── app/main.py
│   ├── requirements.txt
│   └── scripts/{start,stop}.sh
├── algorithm/                 # 算法端 / RAG 服务（FastAPI，端口 8001）
│   ├── app/main.py
│   ├── requirements.txt
│   └── scripts/{start,stop}.sh
├── embedding_service/         # bge-m3 向量服务（FastAPI，端口 8003，dense+sparse）
│   ├── app/main.py
│   └── scripts/{start,stop}.sh
├── rerank_service/            # bge-reranker-large 重排服务（FastAPI，端口 8004）
│   ├── app/main.py
│   └── scripts/{start,stop}.sh
├── deploy/                    # 基础设施
│   ├── docker-compose.yml     # Milvus v3.0.7 / etcd / MinIO / Attu v3.2.0 / Redis 8.8.6
│   ├── volumes/               # 中间件数据（不进 git）
│   └── scripts/{start,stop,status}-infra.sh
├── scripts/                   # 项目级一键启停脚本
│   ├── lib.sh
│   ├── start.sh
│   ├── stop.sh
│   └── status.sh
├── docs/
├── logs/                      # 运行日志（不进 git）
├── .run/                      # PID 文件（不进 git）
├── .env.example
└── .gitignore
```

## 快速开始

```bash
cd ~/IT/EduRAG
cp .env.example .env        # 可选，按需修改端口/环境名

./scripts/start.sh          # 启动全部：中间件 → embedding 服务 → rerank 服务 → 算法端 → 后端 → 前端
./scripts/status.sh         # 查看状态和健康检查
./scripts/stop.sh           # 停止全部
```

也可以只启动某个部分：

```bash
./scripts/start.sh infra        # 只启动 Milvus/etcd/MinIO/Attu/Redis
./scripts/start.sh embedding    # 只启动 bge-m3 embedding 服务（8003）
./scripts/start.sh rerank       # 只启动 bge-reranker-large rerank 服务（8004）
./scripts/start.sh algorithm    # 只启动算法端
./scripts/start.sh backend      # 只启动后端
./scripts/start.sh frontend     # 只启动前端
./scripts/stop.sh backend       # 只停止后端
```

## 服务地址

| 服务 | 地址 | 说明 |
|---|---|---|
| 后端 Backend | http://localhost:8080 | 健康检查 `/health` |
| 算法端 Algorithm | http://localhost:8001 | 健康检查 `/health` |
| Embedding 服务（bge-m3） | http://localhost:8003 | FastAPI：`POST /embed` 一次返回 dense（1024 维）+ sparse，`GET /health`；启动时加载并预热模型 |
| Rerank 服务（bge-reranker-large） | http://localhost:8004 | FastAPI：`POST /rerank` 对候选文本重排，`GET /health`；启动时加载并预热模型 |
| 前端 Frontend | http://localhost:5173 | 零依赖静态测试页（问答/流式/历史/timings 可视化），调用算法端 8001 |
| Attu（Milvus GUI） | http://localhost:8000 | 首次打开需创建管理员账号，再添加 Milvus 连接：host `milvus-standalone`，port `19530` |
| Milvus | 127.0.0.1:19530（gRPC）、9091（健康检查） | |
| Redis | 127.0.0.1:6379 | 无密码（仅本机），AOF 已开启 |
| MySQL | 127.0.0.1:3306 | 用户 `root` / 密码 `123456`，数据库 `subjects_kg`（仅本机） |

## 配置

- 统一配置源：根目录 `.env`（不提交 git，模板见 `.env.example`）
  - 应用端口：`BACKEND_PORT`、`ALGORITHM_PORT`、`FRONTEND_PORT`
  - DeepSeek LLM：`DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`
  - Embedding 服务：`EMBEDDING_HOST`、`EMBEDDING_PORT`、`EMBEDDING_BASE_URL`、`BGE_M3_MODEL`、`BGE_M3_MODEL_PATH`
  - Rerank 服务：`RERANK_HOST`、`RERANK_PORT`、`RERANK_BASE_URL`、`BGE_RERANKER_MODEL_PATH`
  - 中间件：`MILVUS_HOST` / `MILVUS_PORT`、`REDIS_HOST` / `REDIS_PORT`
  - MySQL：`MYSQL_HOST` / `MYSQL_PORT` / `MYSQL_USER` / `MYSQL_PASSWORD` / `MYSQL_DATABASE`
  - 数据目录：`EDU_DATA_DIR`（默认 `/home/user9763/IT/EduData`，输入数据和处理输出都在这里，与代码项目分离）
  - 日志：`LOG_LEVEL`、`LOG_DIR`、`LOG_MAX_BYTES`、`LOG_BACKUP_COUNT`
- 代码里统一通过 [common/settings.py](common/settings.py)（pydantic-settings）读取，优先级：环境变量 > `.env` > 默认值
  - backend / algorithm：`from app.config import settings`
  - scripts：`from common.settings import settings`

## Python 环境

后端与算法端共用 conda 环境 `EduRAG`（Python 3.12），完整依赖锁定在根目录 [requirements.txt](requirements.txt)（复现项目的全量依赖清单，用 uv + 阿里云 PyPI 源安装）：

```bash
conda activate EduRAG

# 全量安装/重装（uv，快）
~/miniconda3/envs/EduRAG/bin/uv pip install --python ~/miniconda3/envs/EduRAG/bin/python \
  --index-url https://mirrors.aliyun.com/pypi/simple/ -r requirements.txt
```

> 相对原始清单做了两处 Python 3.12 适配：`Pillow 9.5.0 → 10.4.0`、`rapidocr-onnxruntime 1.3.8 → 1.4.4`
> （原版 1.3.8 声明 `Requires-Python < 3.12` 且要求 `Pillow<=9.5.0`，9.5.0 没有 cp312 wheel）。
> 其余依赖按清单版本安装，`uv pip check` 已确认全部兼容。

`backend/requirements.txt`、`algorithm/requirements.txt` 只列各自最少依赖，供单独安装参考。

## 文档

- [docs/README.md](docs/README.md)：文档索引
- [docs/api.md](docs/api.md)：接口文档（算法端含 `/api/retrieve` 混合检索测试 / Embedding / Rerank / 后端接口字段、SSE 事件、timings、错误约定）
- [docs/services.md](docs/services.md)：基础服务接入信息（端口、账号、连接地址、健康检查、结构化日志等）
- 接口文档（FastAPI 自动生成）：后端 http://localhost:8080/docs 、算法端 http://localhost:8001/docs 、Embedding http://localhost:8003/docs 、Rerank http://localhost:8004/docs

## 日志

每个应用服务（algorithm / embedding / rerank / backend）同时输出两类日志：

- `logs/<服务名>.log`：文本日志（uvicorn 访问日志 + 每次请求一行摘要），用于直接 `tail`
- `logs/<服务名>.jsonl`：**结构化日志**（JSON Lines，一行一条完整记录，自动按 10MB × 5 份轮转）
  - 通用元字段：`timestamp`、`level`（INFO/WARNING/ERROR）、`service`（哪个服务）、`event`（记录类型）、`request_id`、`session_id`、`message`
  - **算法端每次请求一条完整独立 JSON**：
    - `event: "retrieval"`（`/api/retrieve`）：嵌套 `request`（query/collection/参数）、`recall`（初步召回：chunk 全部非向量字段 + `text` + `similarity`）、`reranked`（重排后父块 `text` + `similarity` + `rerank_score`）、`timings`（`total` + 顺序 `stages`：validate_collection / embed_query / milvus_hybrid_search / mysql_fetch_parents / rerank）
    - `event: "qa"`（`/api/query`、`/api/stream`）：嵌套 `request`（question/source_filter/stream）、`route`（source + citations）、`answer`（text/chars）、`timings`（total + 顺序 stages：faq_search / mysql_get_history / retrieval / llm_stream / mysql_add_history）、`retrieval`（RAG 时同上的 recall/reranked/timings）、`llm`（model/seconds/ttft/tokens）
    - `event: "error"`：异常（operation=qa/retrieve、error、exception 堆栈）
    - `event: "service_start" / "service_stop"`：服务生命周期
  - **embedding / rerank**：每次请求一条 `embed_request` / `rerank_request`（含 preview/doc_previews、elapsed 等），出错写 `embed_error` / `rerank_error`，模型加载写 `model_loaded`
  - `request_id` 通过响应头 `X-Request-ID` 返回，并由算法端透传到 embedding / rerank 服务（同时透传 `X-Session-ID`）
  - 常用查询（没装 jq 可直接用 python3）：
    ```bash
    # 查看最近一次检索（含初步召回、重排文本、各阶段耗时）
    python3 -c 'import json; rows=[json.loads(l) for l in open("logs/algorithm.jsonl",encoding="utf-8") if l.strip()]; print(json.dumps([r for r in rows if r["event"]=="retrieval"][-1], ensure_ascii=False, indent=2))'

    # 查看最近一次问答记录
    python3 -c 'import json; rows=[json.loads(l) for l in open("logs/algorithm.jsonl",encoding="utf-8") if l.strip()]; print(json.dumps([r for r in rows if r["event"]=="qa"][-1], ensure_ascii=False, indent=2))'

    # 某个 request_id 跨服务串联（算法 + embedding + rerank）
    RID=xxxx; grep -h "$RID" logs/algorithm.jsonl logs/embedding.jsonl logs/rerank.jsonl
    ```
- 中间件日志：`cd deploy && docker compose logs -f <服务名>`
