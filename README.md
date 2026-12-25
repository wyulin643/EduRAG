# EduRAG

> 面向 IT 教育的 RAG 智能问答系统 —— 支持 **多模态 PDF / 图片 / PPTX / DOCX 数据处理与 OCR**，结合 BGE-M3 稠密+稀疏混合检索、BGE-Reranker 重排、FAQ 快路径与 DeepSeek 流式生成。

EduRAG 是一个可本地部署的教学 RAG 问答系统：原始文档（PDF、Markdown、Word 等）经过清洗、切块、向量化后入 Milvus / MySQL；在线问答时先做 FAQ 向量快路径，再走「稠密 + 稀疏」混合检索、父块回表、CrossEncoder 重排，最后由 DeepSeek 流式生成答案并附带引用与全链路耗时。

系统原生保留**多模态数据处理能力**：支持从 PDF（文本 + 页面大图 OCR，兼容扫描版 PDF）、图片、PPTX、DOCX 内嵌图片中提取文字，提供独立可执行入口 `scripts/multimodal_process.py`。

---

## 前端界面

EduRAG 自带零依赖静态测试页（`frontend/`，http://localhost:5173），支持流式/非流式问答、历史管理、timings 耗时条、引用和 `request_id` 展示。

![EduRAG 前端主页面](docs/images/frontend-main.png)

![EduRAG RAG 问答结果（回答 + 引用 + timings）](docs/images/frontend-answer.png)

---

## 核心特性

### 多模态数据处理（重点）
- **PDF**：PyMuPDF 抽取文本 + 对页面大图执行 OCR（宽/高比例阈值可配置，默认 0.6/0.6），支持扫描版 PDF、图文混排资料
- **图片**：png / jpg / jpeg / bmp / webp / tiff 直接 OCR（RapidOCR）
- **PPTX**：文本框 + 表格 + 图片 OCR（支持组合形状递归）
- **DOCX**：正文段落 / 表格 + 内嵌图片 OCR
- 独立入口脚本 `scripts/multimodal_process.py`，输出文本、`multimodal_manifest.json`、`multimodal_stats.json`，可用 `--save-images` 保存提取到的图片
- 与现有纯文本处理链路解耦，可作为后续多模态/VLM 扩展的统一数据入口

### RAG 问答
- **FAQ 快路径**：Milvus `faq_questions` 向量相似度 ≥ 0.85 直接返回标准答案并累加命中计数
- **混合检索**：BGE-M3 dense（1024 维）+ sparse 稀疏词权重，WeightedRanker（dense 1.0 + sparse 0.7），默认 `top_k=5`
- **重排**：bge-reranker-large（CUDA fp16）对父块重排，默认保留 `top_n=2`
- **生成**：DeepSeek 流式输出（关闭 thinking，temperature=0.3），支持多轮历史（每会话保留最近 5 轮）
- **独立模型服务**：Embedding 服务（8003）一次返回 dense + sparse；Rerank 服务（8004）；两者启动时加载并预热模型，算法进程不再持有模型，无首问冷启动

### 工程化能力
- **检索测试 API**：`POST /api/retrieve` 支持指定任意合规 `collection`，动态返回 collection 中除向量外的所有字段 + 相似度 + 顺序耗时
- **结构化日志**：JSON Lines，一行一条完整请求记录，答案、召回/重排文本、timings、token 用量、异常全部可查；`X-Request-ID` / `X-Session-ID` 跨服务串联
- **统一配置与启停**：`.env` + `common/settings.py`（pydantic-settings），`scripts/start.sh|stop.sh|status.sh` 一键管理中间件与应用服务
- **文档齐全**：接口文档 [docs/api.md](docs/api.md)、服务接入 [docs/services.md](docs/services.md)、Milvus 结构 [docs/milvus-schema.md](docs/milvus-schema.md)

---

## 系统架构

```mermaid
flowchart LR
    subgraph Client["访问端"]
        FE["前端测试页 :5173"]
        API["curl / 业务调用方"]
    end
    subgraph App["应用服务"]
        ALG["algorithm :8001<br/>问答编排 / 检索 / 日志"]
        EMB["embedding_service :8003<br/>bge-m3 dense+sparse"]
        RRK["rerank_service :8004<br/>bge-reranker-large"]
        BE["backend :8080"]
    end
    subgraph Infra["中间件与数据"]
        MIL[(Milvus v3.0.7 :19530)]
        MY[(MySQL 8.4 :3306)]
        RDS[(Redis 8.8.6 :6379)]
        DATA["EduData/processed/<br/>clean / chunks / multimodal"]
    end
    LLM["DeepSeek API"]
    LOG["logs/*.jsonl"]

    FE --> ALG
    API --> ALG
    ALG -->|查询编码| EMB
    ALG -->|候选重排| RRK
    ALG -->|稠密+稀疏混合检索| MIL
    ALG -->|FAQ / 历史 / 父块| MY
    ALG -->|流式生成| LLM
    ALG --> LOG
    SCR["scripts/<br/>multimodal_process / clean_docs<br/>chunk_docs / ingest_*"] --> DATA
    SCR --> MIL
    SCR --> MY
```

**问答流程**：问候语 → FAQ 向量快路径 → 知识库混合检索（dense+sparse）→ 按 `parent_id` 去重 → MySQL 取父块全文 → bge-reranker-large 重排 → DeepSeek 流式生成 → 写入会话历史。

---

## 目录结构

```text
EduRAG/
├── frontend/                  # 零依赖静态测试页（原生 HTML/CSS/JS，端口 5173）
├── backend/                   # 业务后端（FastAPI，端口 8080）
├── algorithm/                 # 算法端 / RAG 服务（FastAPI，端口 8001）
│   └── app/                   # pipeline / retriever / generator / faq / db / timing 等
├── embedding_service/         # bge-m3 向量服务（FastAPI，端口 8003，dense+sparse）
├── rerank_service/            # bge-reranker-large 重排服务（FastAPI，端口 8004）
├── common/                    # 统一配置、日志、embedding/rerank HTTP 客户端
├── scripts/                   # 数据处理、入库与运维脚本
│   ├── multimodal_process.py  # ★ 多模态数据处理入口（PDF/图片/PPTX/DOCX + OCR）
│   ├── clean_docs.py          # 纯文本清洗（PDF/DOCX/MD）
│   ├── chunk_docs.py          # 语义切块（父块 + 子块）
│   ├── ingest_mysql.py        # 文章/父块入 MySQL
│   ├── ingest_milvus.py       # 子块/FAQ 向量入 Milvus
│   ├── import_faq.py          # FAQ CSV 导入 MySQL
│   ├── bge_m3_embed.py        # embedding 服务冒烟测试
│   └── lib.sh / start.sh / stop.sh / status.sh
├── deploy/                    # Docker Compose 中间件（Milvus/etcd/MinIO/Attu/Redis/MySQL）
│   └── volumes/               # 中间件数据（不进 git）
├── docs/                      # api.md / services.md / milvus-schema.md / images/
├── logs/                      # 运行日志（不进 git）
├── .env.example               # 环境配置模板（.env 不进 git）
└── .gitignore
```

> 数据与代码分离：原始数据与处理产物默认放在 `/home/user9763/IT/EduData`（由 `EDU_DATA_DIR` 配置），模型放在 `/home/user9763/models`。

---

## 数据处理

### 1. 纯文本链路（当前在线问答使用）

```text
EduData/rag_qa/data/ai_data/ 原始文档
    │  scripts/clean_docs.py          # PDF/DOCX/MD 清洗 → processed/clean/
    ▼
EduData/processed/clean/*.txt
    │  scripts/chunk_docs.py          # 语义切块 → processed/chunks/（父块 + 子块 JSONL）
    ▼
EduData/processed/chunks/
    │  scripts/ingest_mysql.py        # articles / doc_parents
    │  scripts/ingest_milvus.py       # edurag_docs / faq_questions（dense+sparse）
    ▼
MySQL + Milvus
```

```bash
~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/clean_docs.py
~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/chunk_docs.py
~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/ingest_mysql.py
~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/ingest_milvus.py
```

### 2. 多模态数据处理入口（PDF 图片 OCR / 图片 / PPTX / DOCX）

```text
EduData/rag_qa/data/ai_data/（PDF/图片/PPTX/DOCX 等）
    │  scripts/multimodal_process.py  # PyMuPDF + RapidOCR
    ▼
EduData/processed/multimodal/
    ├── <原文件名>.txt
    ├── multimodal_manifest.json
    └── multimodal_stats.json
```

```bash
# 使用默认配置（读取 .env 中 MULTIMODAL_* 配置）
~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/multimodal_process.py

# 指定输入/输出目录
~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/multimodal_process.py \
  --input-dir /home/user9763/IT/EduData/rag_qa/data/ai_data \
  --output-dir /home/user9763/IT/EduData/processed/multimodal

# 只抽文本、不做 OCR
~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/multimodal_process.py --no-ocr

# 同时保存 PDF/PPTX/DOCX 中提取到的图片
~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/multimodal_process.py \
  --save-images --images-dir /home/user9763/IT/EduData/processed/multimodal/images
```

多模态环境变量（见 `.env.example` / `common/settings.py`）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MULTIMODAL_ENABLED` | `true` | 多模态处理入口总开关 |
| `MULTIMODAL_INPUT_DIR` | `/home/user9763/IT/EduData/rag_qa/data/ai_data` | 默认输入目录 |
| `MULTIMODAL_OUTPUT_DIR` | `/home/user9763/IT/EduData/processed/multimodal` | 文本与清单输出目录 |
| `MULTIMODAL_OCR_ENABLED` | `true` | 是否启用 RapidOCR |
| `MULTIMODAL_PDF_OCR_WIDTH_RATIO` | `0.6` | PDF 图片宽 / 页面宽 OCR 阈值 |
| `MULTIMODAL_PDF_OCR_HEIGHT_RATIO` | `0.6` | PDF 图片高 / 页面高 OCR 阈值 |
| `MULTIMODAL_SAVE_IMAGES` | `false` | 是否默认保存提取到的图片 |
| `MULTIMODAL_IMAGES_DIR` | `/home/user9763/IT/EduData/processed/multimodal/images` | 图片保存目录 |

> 说明：多模态入口独立保留，不会修改现有 `processed/clean` 与 Milvus 数据；输出的 `processed/multimodal/*.txt` 可直接作为后续切块/入库或接入多模态大模型的输入。

---

## 快速开始

### 环境要求

- WSL2 Ubuntu + Docker Engine / Docker Compose（中间件）
- Conda 环境 `EduRAG`（Python 3.12），完整依赖见 [requirements.txt](requirements.txt)
- 本地模型：`/home/user9763/models/bge-m3`、`/home/user9763/models/bge-reranker-large`
- DeepSeek API Key（写入 `.env` 的 `DEEPSEEK_API_KEY`）

```bash
cd ~/IT/EduRAG
cp .env.example .env        # 按需修改端口/路径/API Key（.env 不提交 git）

./scripts/start.sh          # 启动全部：中间件 → embedding → rerank → algorithm → backend → frontend
./scripts/status.sh         # 查看容器状态、应用进程、健康检查
./scripts/stop.sh           # 停止全部（数据保留）
```

单独启动某一项：

```bash
./scripts/start.sh infra        # Milvus/etcd/MinIO/Attu/Redis/MySQL
./scripts/start.sh embedding    # bge-m3 embedding 服务（8003）
./scripts/start.sh rerank       # bge-reranker-large rerank 服务（8004）
./scripts/start.sh algorithm    # 算法端（8001）
./scripts/start.sh backend      # 后端（8080）
./scripts/start.sh frontend     # 前端测试页（5173）
```

重新安装 Python 依赖（uv + 阿里云源）：

```bash
~/miniconda3/envs/EduRAG/bin/uv pip install --python ~/miniconda3/envs/EduRAG/bin/python \
  --index-url https://mirrors.aliyun.com/pypi/simple/ -r requirements.txt
```

> 相对原始依赖清单做了两处 Python 3.12 适配：`Pillow 9.5.0 → 10.4.0`、`rapidocr-onnxruntime 1.3.8 → 1.4.4`（原 1.3.8 声明 `Requires-Python < 3.12` 且要求 `Pillow<=9.5.0`）。OCR 相关依赖 `PyMuPDF`、`rapidocr-onnxruntime`、`Pillow`、`opencv-python`、`python-pptx`、`python-docx` 已包含在清单中。

---

## 服务地址

| 服务 | 地址 | 说明 |
|---|---|---|
| 前端测试页 | http://localhost:5173 | 问答 / 流式 / 历史 / timings / citations 可视化 |
| 算法端 Algorithm | http://localhost:8001 | `/api/query`、`/api/retrieve`、`/api/stream`、`/api/history/{session_id}` |
| Embedding 服务 | http://localhost:8003 | bge-m3 `POST /embed`（dense+sparse）、`GET /health` |
| Rerank 服务 | http://localhost:8004 | bge-reranker-large `POST /rerank`、`GET /health` |
| 后端 Backend | http://localhost:8080 | `/health`、`/info` |
| Milvus | `127.0.0.1:19530`（gRPC）、`9091`（健康检查） | 集合 `edurag_docs` / `faq_questions` |
| MySQL | `127.0.0.1:3306` | `root / 123456`，库 `subjects_kg`（仅本机） |
| Redis | `127.0.0.1:6379` | 无密码，AOF 持久化（仅本机） |
| Attu（Milvus GUI） | http://localhost:8000 | 首次访问创建管理员；连接 Host `milvus-standalone`，Port `19530`，Auth None |

---

## 接口速览

完整字段、示例与 curl 测试见 [docs/api.md](docs/api.md)；各服务 Swagger 见下。

| 接口 | 方法 | 说明 |
|---|---|---|
| `http://127.0.0.1:8001/api/query` | POST | 非流式问答，返回 `answer/source/citations/processing_time/timings` |
| `http://127.0.0.1:8001/api/retrieve` | POST | 混合检索测试，支持 `collection` / `source_filter` / `top_k` / `top_n` / `with_rerank` |
| `http://127.0.0.1:8001/api/stream` | POST | SSE 流式问答：`start` → `token`* → `end`（带 `timings`） |
| `http://127.0.0.1:8001/api/history/{session_id}` | GET / DELETE | 查询 / 清空最近 5 轮历史 |
| `http://127.0.0.1:8003/embed` | POST | 文本 → `dense`（1024 维）+ `sparse` |
| `http://127.0.0.1:8004/rerank` | POST | 候选文档重排，按 `score` 降序返回 |
| `http://127.0.0.1:8080/health`、`/info` | GET | 后端基础信息 |

Swagger：algorithm http://localhost:8001/docs 、embedding http://localhost:8003/docs 、rerank http://localhost:8004/docs 、backend http://localhost:8080/docs

---

## 配置说明

统一配置源为项目根目录 `.env`（不提交 git，模板 [.env.example](.env.example)），由 [common/settings.py](common/settings.py) 读取（优先级：环境变量 > `.env` > 默认值）：

- 应用端口：`BACKEND_PORT`、`ALGORITHM_PORT`、`FRONTEND_PORT`
- DeepSeek：`DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`
- Embedding：`EMBEDDING_HOST/PORT/BASE_URL/TIMEOUT`、`BGE_M3_MODEL`、`BGE_M3_MODEL_PATH`
- Rerank：`RERANK_HOST/PORT/BASE_URL/TIMEOUT`、`BGE_RERANKER_MODEL_PATH`
- 多模态处理：`MULTIMODAL_*`（见上文「多模态数据处理入口」表）
- 中间件：`MILVUS_HOST/PORT`、`REDIS_HOST/PORT`、`MYSQL_HOST/PORT/USER/PASSWORD/DATABASE`
- 数据目录：`EDU_DATA_DIR`（默认 `/home/user9763/IT/EduData`）
- 日志：`LOG_LEVEL`、`LOG_DIR`、`LOG_MAX_BYTES`、`LOG_BACKUP_COUNT`

---

## 结构化日志

每个应用服务（algorithm / embedding / rerank / backend）同时输出：

- `logs/<service>.log`：文本日志（uvicorn 访问日志 + 每次请求一行摘要）
- `logs/<service>.jsonl`：JSON Lines 结构化日志（10MB × 5 份轮转），**每次请求一条完整独立 JSON**
  - 算法端 `event: "retrieval"`（`/api/retrieve`）：嵌套 `request`、`recall`（初步召回原 chunk 全部非向量字段 + `text` + `similarity`）、`reranked`（重排后父块 + `text` + `similarity` + `rerank_score`）、`timings`（`total` + 顺序 `stages`）
  - 算法端 `event: "qa"`（`/api/query`、`/api/stream`）：嵌套 `request`、`route`、`answer`、`timings`，RAG 路径带 `retrieval`（同上的 recall/reranked/timings）与 `llm`（model / seconds / ttft / tokens）
  - `event: "error"`：异常记录（含异常堆栈）；`event: "service_start"/"service_stop"`：生命周期
  - embedding / rerank：`embed_request` / `rerank_request` 每次请求一条；出错写 `embed_error` / `rerank_error`
- `X-Request-ID` 响应头（支持客户端传入）与 `X-Session-ID` 透传到下游服务，可跨服务串联同一次请求

详细字段与查询命令见 [docs/services.md](docs/services.md) 的「结构化日志」一节。

---

## 文档

- [docs/README.md](docs/README.md)：文档索引
- [docs/api.md](docs/api.md)：接口文档（含 `/api/retrieve`、SSE、错误约定与 curl 测试）
- [docs/services.md](docs/services.md)：中间件与基础服务接入信息、结构化日志
- [docs/milvus-schema.md](docs/milvus-schema.md)：Milvus 集合字段与索引设计
- 各服务说明：[algorithm/README.md](algorithm/README.md)、[backend/README.md](backend/README.md)、[embedding_service/README.md](embedding_service/README.md)、[rerank_service/README.md](rerank_service/README.md)、[frontend/README.md](frontend/README.md)
