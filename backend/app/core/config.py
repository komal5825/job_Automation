from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./ats_dev.db"
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    jwt_audience: str = "authenticated"
    cors_origins: str = "http://localhost:3000"

    storage_dir: str = "./storage"
    max_upload_mb: int = 5

    extractor: str = "heuristic"  # heuristic | ollama
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"

    embedder: str = "lexical"  # lexical | ollama
    ollama_embed_model: str = "nomic-embed-text"

    tailor: str = "deterministic"  # deterministic | ollama

    apify_token: str = ""  # paid job board search; empty = off
    apify_max_results: int = 20  # jobs per board per day

    enable_scheduler: bool = False
    http_timeout: float = 20.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
