# rerank_service

bge-reranker-large 重排服务（FastAPI，默认端口 8004），供算法端检索后对父块重排。

```bash
./scripts/start.sh    # 启动（含等待模型加载就绪）
./scripts/stop.sh     # 停止
```

- 入口：`app/main.py`（`uvicorn app.main:app`），启动时（lifespan）加载并预热 CrossEncoder（CUDA 时 fp16，max_length=512）
- 模型：`/home/user9763/models/bge-reranker-large`（`BGE_RERANKER_MODEL_PATH`）
- 请求头：支持 `X-Request-ID` / `X-Session-ID` 透传（写入结构化日志，响应头回写 `X-Request-ID`）
- 日志：`logs/rerank.log`（文本）、`logs/rerank.jsonl`（JSON Lines）；PID：`.run/rerank.pid`

## 接口

Swagger：http://localhost:8004/docs；完整约定见 [../docs/api.md](../docs/api.md)

- `GET /health`：返回 `status`、`service`、`model_path`、`device`、`loaded`
- `POST /rerank`：
  - 入参：`{"query": "...", "documents": ["...", ...], "top_n": 2}`（`top_n` 可选，≥ 1；`documents` 可为空数组）
  - 返回：`{"results": [{"index": 原下标, "score": 分数}, ...], "count": N, "elapsed": 秒}`，按 `score` 降序
  - 空 `documents` 返回 `{"results": [], "count": 0, "elapsed": 0.0}`
  - 错误：入参错误 422；推理失败 500 `{"detail": "rerank failed: ..."}`
