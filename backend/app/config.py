from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite:///./tenderlens.db"
    upload_dir: str = "./uploads"
    ingest_token: str = ""
    secret_key: str = ""  # signs login tokens; set a long random value in production
    embed_model: str = "gemini-embedding-001"
    # Cosine thresholds are uncalibrated starting points; tune them on labelled firm-tender pairs.
    sim_relevant: float = 0.70
    sim_borderline: float = 0.55
    # Local relevance model served by Ollama (from Docker on Windows use http://host.docker.internal:11434).
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "tenderlens-relevance"
    ollama_embed_model: str = "bge-m3"
    # "gemini" = embed with the main gateway (Gemini when a key is set); "ollama" = local BGE-M3.
    embed_backend: str = "gemini"
    gemini_api_key: str = ""
    gemini_extract_model: str = "gemini-3.1-flash-lite"
    gemini_reason_model: str = "gemini-3.5-flash"


settings = Settings()
