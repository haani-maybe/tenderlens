# TenderLens

AI tender-intelligence tool for small Pakistani suppliers. It ingests PPRA tenders daily, extracts eligibility
requirements with page citations, matches them to a firm profile, answers questions about a tender, and builds a bid
checklist. A person decides every bid; TenderLens never submits anything.

**Design rule:** numbers and dates are compared in code, never by the LLM. Weak evidence becomes "Needs review".

## Features

- Firm profiles, tender PDF upload, and extraction of requirements with verbatim-quote checking
- Code-based eligibility verdicts (met / not met / needs review) and a checklist with days to deadline
- Cited Q&A per tender (hybrid BM25 + embedding retrieval, quotes verified against the page, otherwise "Not stated in the document.")
- Relevance shortlist per firm (keyword rules plus embedding similarity)
- Daily PPRA ingestion through n8n
- Login with per-user firm isolation (uploaded PDFs are private to the uploader)

## Structure

| Path | What it is |
|---|---|
| `backend/` | FastAPI, SQLAlchemy, Alembic. Tests in `backend/tests`, evaluation tooling in `backend/eval` |
| `frontend/` | React + Vite UI (shortlist, check a tender, firm profile) |
| `n8n/` | PPRA parsers and the daily ingest workflow |
| `training/` | QLoRA fine-tune notebook for the relevance classifier |
| `docker-compose.yml` | Postgres (pgvector), Redis, MinIO, backend, n8n, frontend |

## Getting started

Requires Docker.

```bash
cp .env.example .env
# edit .env: set SECRET_KEY, change INGEST_TOKEN, and add OPENAI_API_KEY (or GEMINI_API_KEY)
docker compose up -d --build db backend
```

The API runs on http://localhost:8000. Database migrations apply automatically at startup. To run everything
including n8n (:5678) and the frontend (:5173):

```bash
docker compose up --build
```

### AI provider

`AI_BACKEND=auto` uses OpenAI when `OPENAI_API_KEY` is set and Gemini when only `GEMINI_API_KEY` is set. Force one with
`AI_BACKEND=openai` or `AI_BACKEND=gemini`. Model names are set in `.env` (`OPENAI_EXTRACT_MODEL`, `OPENAI_REASON_MODEL`,
`OPENAI_EMBED_MODEL`). Any OpenAI-compatible server works through `OPENAI_BASE_URL`.

### Local embeddings (optional)

Set `EMBED_BACKEND=ollama` to use BGE-M3 through Ollama instead of the hosted embedding model:

```bash
ollama pull bge-m3
```

From Docker, set `OLLAMA_URL=http://host.docker.internal:11434`. Vectors from different models are never compared;
run `POST /admin/embed-missing` after switching.

## Tests and tools

```bash
# backend tests (from backend/, using the built image)
docker run --rm -v "$(pwd):/srv" -w /srv tenderlens-backend python -m pytest -q

# evaluation CLI
docker compose exec -T backend python -m eval.cli <command>

# frontend build check
cd frontend && npx vite build

# PPRA parser tests
node n8n/test_parsers.js

# one-off batch ingest (backend must be running)
node n8n/ingest_batch.js --limit 100 --pages 4
```

Evaluation and fine-tuning details: `backend/eval/README.md` and `training/README.md`.
