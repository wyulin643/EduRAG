"""项目统一配置（pydantic-settings）。

配置来源优先级：进程环境变量 > 项目根目录 .env 文件 > 这里的默认值。
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # 忽略 .env 里与本模块无关的项（如 CONDA_SH）
    )

    # ---- 数据目录（数据与代码分离，输出也放这里）----
    edu_data_dir: str = "/home/user9763/IT/EduData"

    # ---- 多模态数据处理（PDF 图片 OCR / 图片 / PPTX / DOCX 内嵌图）----
    multimodal_enabled: bool = True
    multimodal_input_dir: str = "/home/user9763/IT/EduData/rag_qa/data/ai_data"
    multimodal_output_dir: str = "/home/user9763/IT/EduData/processed/multimodal"
    multimodal_ocr_enabled: bool = True
    multimodal_pdf_ocr_width_ratio: float = 0.6
    multimodal_pdf_ocr_height_ratio: float = 0.6
    multimodal_save_images: bool = False
    multimodal_images_dir: str = "/home/user9763/IT/EduData/processed/multimodal/images"

    # ---- 应用服务端口 ----
    backend_host: str = "0.0.0.0"
    backend_port: int = 8080
    algorithm_host: str = "0.0.0.0"
    algorithm_port: int = 8001
    frontend_port: int = 5173

    # ---- LLM（DeepSeek，OpenAI 兼容格式）----
    deepseek_api_key: str = "sk-XXXXXX"
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"

    # ---- Embedding 服务（bge-m3，FastAPI，dense+sparse）----
    embedding_host: str = "0.0.0.0"
    embedding_port: int = 8003
    embedding_base_url: str = "http://127.0.0.1:8003"
    embedding_timeout: float = 60.0
    bge_m3_model: str = "BAAI/bge-m3"
    bge_m3_model_path: str = "/home/user9763/models/bge-m3"

    # ---- Rerank 服务（bge-reranker-large，FastAPI）----
    rerank_host: str = "0.0.0.0"
    rerank_port: int = 8004
    rerank_base_url: str = "http://127.0.0.1:8004"
    rerank_timeout: float = 60.0
    bge_reranker_model_path: str = "/home/user9763/models/bge-reranker-large"

    # ---- 检索参数 ----
    faq_similarity_threshold: float = 0.85
    retrieval_top_k: int = 5
    rerank_top_n: int = 2

    # ---- 中间件 ----
    milvus_host: str = "127.0.0.1"
    milvus_port: int = 19530
    milvus_docs_collection: str = "edurag_docs"
    milvus_faq_collection: str = "faq_questions"
    redis_host: str = "127.0.0.1"
    redis_port: int = 6379

    # ---- MySQL ----
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = "123456"
    mysql_database: str = "subjects_kg"

    # ---- 日志 ----
    log_level: str = "INFO"
    log_dir: str = str(ROOT_DIR / "logs")
    log_max_bytes: int = 10 * 1024 * 1024
    log_backup_count: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
