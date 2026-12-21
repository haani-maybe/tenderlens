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
    openai_extract_model: str = "gpt-6-luna"  # extraction, relevance (cheap, high volume)
    openai_qa_model: str = "gpt-6-luna"  # gpt-5-nano was retired; this one is not yet measured on the Q&A set
    openai_reason_model: str = "gpt-6-luna"  # extraction fallback, document reading, similar work
    openai_embed_model: str = "text-embedding-3-small"
    qa_rewrite: bool = True  # also search with the question reworded in tender terms (one small extra model call)
    # reasoning_effort per task, sent only to reasoning models. Empty = not sent (the model's default). Accepted values
    # depend on the model; a rejected value is an HTTP 400.
    openai_effort_extract: str = ""
    openai_effort_qa: str = ""
    openai_effort_relevance: str = ""
    # Spend guard. The usage log sums estimated cost of every paid call; with SPEND_CAP_USD > 0 further paid calls are refused
    # once total (logged + SPEND_BASELINE_USD, spend from before logging existed) reaches it. 0 = no cap.
    spend_cap_usd: float = 0.0
    spend_baseline_usd: float = 0.0
    # Langfuse tracing of every model call (see app/ai/tracing.py). Off unless both keys are set. Self-hosted by default:
    # start it with `docker compose -f langfuse/docker-compose.yml up -d`. From Docker use host.docker.internal.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "http://host.docker.internal:3000"
    langfuse_capture_content: bool = True  # send prompts/outputs (tender text, firm profiles); false = metadata only
    langfuse_max_chars: int = 20000
    gemini_api_key: str = ""
    gemini_extract_model: str = "gemini-3.1-flash-lite"
    gemini_reason_model: str = "gemini-3.5-flash"


settings = Settings()
