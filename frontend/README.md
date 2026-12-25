# frontend

零依赖静态交互测试页（原生 HTML/CSS/JS），默认由 `python3 -m http.server` 跑在 **5173** 端口，直接调用算法端 `http://127.0.0.1:8001` 的接口。

```bash
# 在项目根目录
./scripts/start.sh frontend    # 启动静态页（http://localhost:5173）
./scripts/stop.sh frontend
```

## 功能

- 会话：自动生成 / 新建 `session_id`，加载历史（`GET /api/history/{session_id}`）、清空历史（`DELETE`）
- 提问：输入问题，切换流式（`POST /api/stream`，逐 token 显示）或非流式（`POST /api/query`）
- `source_filter` 下拉（当前知识库 `source` 值为 `ai`，可选"全部"或 `ai`）
- 回答下方展示：`source` 徽标（greeting / faq / rag）、`processing_time`、`timings` 耗时条、`citations`（父块 id / 标题 / rerank 分数）、`request_id`（来自响应头 `X-Request-ID`）
- 页面右上角可修改 API 地址（默认 `http://127.0.0.1:8001`，保存在 localStorage）；圆点显示 `/health` 状态
- 每次请求自动生成 `X-Request-ID` 请求头，方便对照 `logs/algorithm.jsonl` 排查

## 说明

- 算法端已配置 CORS 允许 `http://localhost:5173` / `http://127.0.0.1:5173`，并暴露 `X-Request-ID` 响应头
- 如果以后初始化了 Vite 等项目（存在 `package.json` 且安装了 `node_modules`），`scripts/start.sh` 会优先走 `npm run dev -- --host --port "$FRONTEND_PORT"`
- 接口约定见 [../docs/api.md](../docs/api.md)
