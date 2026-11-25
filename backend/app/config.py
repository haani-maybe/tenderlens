from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite:///./tenderlens.db"
    upload_dir: str = "./uploads"
    ingest_token: str = ""
    # Which ingested PPRA tenders are read by the LLM right away (it costs money): relevant = only those the keyword rules
    # rate "relevant" for some user's firm; all; none. Anything else is read the first time someone opens it.
    extract_on_ingest: str = "relevant"  # relevant | all | none
    # Spend cap: at most this many PPRA tenders are read at ingest per rolling 24 hours (0 = no cap). The rest wait for a first open.
    max_eager_extractions_per_day: int = 20
    secret_key: str = ""  # signs login tokens; set a long random value in production
    embed_model: str = "gemini-embedding-001"
    # Cosine thresholds are uncalibrated starting points; tune them on labelled firm-tender pairs.
    sim_relevant: float = 0.90
    sim_borderline: float = 0.90
    # Local relevance model served by Ollama (from Docker on Windows use http://host.docker.internal:11434).
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "tenderlens-relevance"
    ollama_embed_model: str = "bge-m3"
    # "ollama" = local BGE-M3; anything else embeds with the main gateway (OpenAI/Gemini).
    embed_backend: str = "hosted"
    # "auto" picks OpenAI if its key is set, else Gemini if its key is set, else the offline mock.
    ai_backend: str = "auto"  # auto | openai | gemini | mock
    # Q&A retrieval. BM25 beat hybrid on our 18-question set (R@5 0.67 vs 0.61) and needs no embedding calls.
    qa_retrieval: str = "bm25"  # bm25 | hybrid
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_extract_model: str = "gpt-5-nano"  # extraction, relevance (cheap, high volume)
    openai_reason_model: str = "gpt-5-mini"  # Q&A and the extraction fallback
    openai_embed_model: str = "text-embedding-3-small"
    # Spend guard. The usage log sums estimated cost of every paid call; with SPEND_CAP_USD > 0 further paid calls are refused
    # once total (logged + SPEND_BASELINE_USD, spend from before logging existed) reaches it. 0 = no cap.
    spend_cap_usd: float = 0.0
    spend_baseline_usd: float = 0.0
    gemini_api_key: str = ""
    gemini_extract_model: str = "gemini-3.1-flash-lite"
    gemini_reason_model: str = "gemini-3.5-flash"


settings = Settings()
