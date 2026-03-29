"""
config/settings.py — Central application settings via pydantic-settings.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Ollama
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "phi3.5:3.8b"

    # Embedding
    embedding_model: str = "all-MiniLM-L6-v2"

    # Database (absolute to project root)
    db_path: str = str(Path(__file__).parent.parent / "data" / "emails.db")

    # Index paths (absolute to project root)
    faiss_index_path: str = str(Path(__file__).parent.parent / "models" / "emails.faiss")
    bm25_index_path: str = str(Path(__file__).parent.parent / "models" / "bm25.pkl")
    id_map_path: str = str(Path(__file__).parent.parent / "models" / "id_map.pkl")

    # Behaviour
    default_fetch_k: int = 100
    cache_ttl_seconds: int = 300
    max_context_tokens: int = 1500
    log_level: str = "INFO"

    @property
    def db_url(self) -> str:
        path = Path(self.db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path.resolve()}"

    @property
    def models_dir(self) -> Path:
        path = Path(self.faiss_index_path).parent
        path.mkdir(parents=True, exist_ok=True)
        return path


settings = Settings()
