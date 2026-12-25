# 文档索引

- [api.md](api.md) —— 接口文档：算法端 / Embedding / Rerank / 后端接口的请求响应格式、SSE 事件、timings 字段、通用请求头与错误约定
- [services.md](services.md) —— 基础服务接入信息：端口总表、Redis / MySQL / Milvus / Attu / Embedding / Rerank / MinIO / etcd 的连接地址、健康检查、结构化日志与查询示例、常用命令
- [milvus-schema.md](milvus-schema.md) —— Milvus 集合结构设计（`edurag_docs` / `faq_questions` 字段、索引、检索方式）

## 接口文档

- 人工维护的接口约定：[api.md](api.md)
- FastAPI 自动生成 Swagger（可直接在线调试）：
  - 后端：http://localhost:8080/docs
  - 算法端：http://localhost:8001/docs
  - Embedding 服务：http://localhost:8003/docs
  - Rerank 服务：http://localhost:8004/docs

各服务的单独说明：
- [../algorithm/README.md](../algorithm/README.md)
- [../backend/README.md](../backend/README.md)
- [../embedding_service/README.md](../embedding_service/README.md)
- [../rerank_service/README.md](../rerank_service/README.md)
