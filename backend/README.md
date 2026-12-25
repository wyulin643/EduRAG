# backend

业务后端，FastAPI，默认端口 8080。

```bash
# 安装依赖（在 EduRAG conda 环境中）
pip install -r requirements.txt

# 启动 / 停止
./scripts/start.sh
./scripts/stop.sh
```

入口：`app/main.py`（`uvicorn app.main:app`），健康检查 `GET /health`。

## 接口

Swagger：http://localhost:8080/docs；完整约定见 [../docs/api.md](../docs/api.md)

- `GET /health` → `{"status": "ok", "service": "backend"}`
- `GET /info` → 返回当前 LLM / embedding 模型名及 Milvus、Redis 地址

请求头支持 `X-Request-ID` 透传（响应头回写）；结构化日志见 `logs/backend.log` / `logs/backend.jsonl`。

## vLLM / bge-m3 环境（uv，已停用，保留备查）

> 当前 bge-m3 由项目根 `embedding_service/`（FastAPI，8003，一次返回 dense+sparse）提供，已纳入 `scripts/start.sh embedding`。
> vLLM 的 `/v1/embeddings` 只能返回 dense，不支持混合检索需要的 sparse，因此 8002 的 vLLM 服务已停用；下面内容仅保留备查。

vLLM 用 `uv` 单独装在一个隔离的 venv 里，不和 `EduRAG` conda 环境混用。

- `uv` 0.14.0：`~/miniconda3/envs/EduRAG/bin/uv`
- 独立 venv：`~/venvs/vllm`（Python 3.12.16）
  - `vllm 0.35.0`、`torch 2.14.0+cu130`
  - 已验证 `torch.cuda.is_available() == True`（NVIDIA GeForce RTX 5070 Laptop GPU）

### 切换环境

```bash
source ~/venvs/vllm/bin/activate     # 进入 vLLM 环境（提示符前会显示 (vllm)）
deactivate                           # 退出，回到原来的环境
```

不想激活也可以直接用绝对路径：`~/venvs/vllm/bin/vllm ...`、`~/venvs/vllm/bin/python ...`

查看 vLLM 环境里的包（不用激活）：

```bash
UV=~/miniconda3/envs/EduRAG/bin/uv
$UV pip list  --python ~/venvs/vllm/bin/python
$UV pip show  --python ~/venvs/vllm/bin/python vllm
$UV pip tree  --python ~/venvs/vllm/bin/python
$UV pip check --python ~/venvs/vllm/bin/python
```

### 用 vLLM 启动 bge-m3（Dense-only，已停用，保留备查）

模型路径：`/home/user9763/models/bge-m3`，约定端口 **8002**：

```bash
~/venvs/vllm/bin/vllm serve /home/user9763/models/bge-m3 \
  --served-model-name BAAI/bge-m3 \
  --runner pooling \
  --hf-overrides '{"architectures": ["BgeM3EmbeddingModel"]}' \
  --pooler-config.task embed \
  --attention-config '{"backend": "TRITON_ATTN"}' \
  --port 8002 \
  --gpu-memory-utilization 0.6
```

- `--hf-overrides` 是必须的：bge-m3 的 config 里架构是 `XLMRobertaModel`，不覆盖的话会丢 sparse / ColBERT 权重
- `--attention-config '{"backend": "TRITON_ATTN"}'`：当前 WSL + RTX 5070 Laptop 环境下必须加。默认 FlashAttention 预编译内核会报
  `CUDA error: the provided PTX was compiled with an unsupported toolchain.`，换 Triton attention 后端解决（Triton 支持 encoder attention）
- 运行前提：系统需装 `gcc` / `g++`（`sudo apt-get install -y gcc g++`），否则 Triton 编译 CUDA 辅助模块时报 `Failed to find C compiler`
- `--pooler-config.task` 三选一：`embed`（Dense，走 `/v1/embeddings`）、`token_classify`（Sparse 词法权重，走 `/pooling`）、`token_embed`（ColBERT 多向量，走 `/pooling`）
- bge-m3 dense 输出固定 1024 维，不支持 `dimensions` 参数
- 实测（2026-12-23）：启动约 95 秒（首次含 Triton 内核编译），`/health` 返回 200，`/v1/embeddings` 返回 1024 维 L2 归一化向量（两条测试文本余弦相似度 0.4116），显存占用约 1.5GB / 8GB
- 日志：`logs/vllm.log`，PID 文件：`.run/vllm.pid`

调用示例（OpenAI 兼容）：

```bash
curl -s http://localhost:8002/v1/embeddings \
  -H "Content-Type: application/json" \
  -d '{"model": "BAAI/bge-m3", "input": ["What is BGE M3?", "Definition of BM25"]}'
```

### 安装 / 重装 vLLM 依赖

```bash
$UV pip install --python ~/venvs/vllm/bin/python \
  --index-url https://mirrors.aliyun.com/pypi/simple/ \
  vllm==0.35.0
```

（阿里云 PyPI 源实测 ~14–19 MB/s；模型下载走 ModelScope，hf 直连和 hf-mirror 都不通）

