# embedding_service

bge-m3 向量服务（FastAPI，默认端口 8003），一次返回 **dense（1024 维）+ sparse（`{token_id: weight}`）**，供算法端在线检索和 `scripts/ingest_milvus.py` 入库共用。

```bash
./scripts/start.sh    # 启动（含等待模型加载就绪）
./scripts/stop.sh     # 停止
```

- 入口：`app/main.py`（`uvicorn app.main:app`），启动时（lifespan）加载并预热 bge-m3，首问无冷启动
- 模型：`/home/user9763/models/bge-m3`（`BGE_M3_MODEL_PATH`），设备自动选择 cuda（fp16）/ cpu
- 请求头：支持 `X-Request-ID` / `X-Session-ID` 透传（写入结构化日志，响应头回写 `X-Request-ID`）
- 日志：`logs/embedding.log`（文本）、`logs/embedding.jsonl`（JSON Lines）；PID：`.run/embedding.pid`

## 接口

Swagger：http://localhost:8003/docs；完整约定见 [../docs/api.md](../docs/api.md)

- `GET /health`：返回 `status`、`service`、`model`、`model_path`、`device`、`loaded`
- `POST /embed`：
  - 入参：`{"texts": ["...", ...]}`（至少 1 条）
  - 返回：`{"dense": [[1024 维 float]], "sparse": [{"token_id": weight}], "count": N, "elapsed": 秒}`
  - 注意：JSON 里 sparse 的 key 是字符串，客户端使用 `common/embedding_client.py` 会自动转回 int
  - 错误：入参错误 422；推理失败 500 `{"detail": "embedding failed: ..."}`
