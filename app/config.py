from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    safety_review_model: str = ""

    chunk_size: int = 800
    chunk_overlap: int = 120

    top_k: int = 10
    rerank_top_n: int = 4
    retrieval_score_threshold: float = 0.3
    rerank_enabled: bool = True

    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    reranker_model: str = "BAAI/bge-reranker-base"

    chroma_persist_dir: str = "./data/chroma"

    # Authentication stores only SHA-256 digests of high-entropy API tokens.
    # The JSON value is a list of user_id/tenant_id/role/token_sha256 objects.
    auth_principals_json: str = "[]"
    auth_db_path: str = "./data/access.db"

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


settings = Settings()
