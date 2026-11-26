# TenderLens

AI tender-intelligence tool for small Pakistani suppliers. It ingests PPRA tenders daily, extracts eligibility
requirements with page citations, matches them to a firm profile, answers questions about a tender, and builds a bid
checklist. A person decides every bid; TenderLens never submits anything.

**Design rule:** numbers and dates are compared in code, never by the LLM. Weak evidence becomes "Needs review".

## Features

- Firm profiles (create, edit, delete), tender PDF upload, and extraction of mandatory requirements, required documents,
  evaluation criteria, bid security and dates, each with a quote checked verbatim against its page
- Code-based eligibility verdicts (met / not met / needs review) and a checklist with days to deadline that can be ticked
  off per firm; every cited page opens inline
- Cited Q&A per tender (BM25 retrieval by default, hybrid BM25 + embeddings optional; quotes verified against the page, otherwise "Not stated in the document.")
- Relevance shortlist per firm (keyword rules; the PPRA category label counts less than the title); closed tenders are hidden
- Deadlines follow the PPRA listing, including later changes picked up by ingestion; a different date in the document is flagged
- Daily PPRA ingestion through n8n, with screen-first extraction: a tender is only read by the LLM when it matches a firm (or when someone opens it), capped per day
- Document vault per firm: certificates and statements with expiry dates (PDF, PNG, JPEG). An expired ATL or EPADS proof
  marks that requirement not met, other documents are shown as support, and checklist items show what is on file, missing
  or due for renewal. Documents are matched by the type the user gives them
- On request only, figures are read from a financial statement (turnover by year) or experience certificate (contracts).
  The owner confirms them before code compares them with a tender's thresholds; disagreements become "Needs review"
- Suggestion of which past contracts look like the "similar work" a tender asks for; a person still decides
- Email reminders 7, 3 and 1 days before a tracked tender closes and 3 and 1 days before its pre-bid meeting, plus Google
  Calendar links and a downloadable calendar file for both dates
- Usage log of every paid model call (tokens, latency, estimated cost) with an optional spend cap, and optional self-hosted Langfuse tracing
- Login with per-user firm isolation (uploaded PDFs are private to the uploader) and rate-limited failed logins

## Structure

| Path | What it is |
|---|---|
| `backend/` | FastAPI, SQLAlchemy, Alembic. Tests in `backend/tests`, evaluation tooling in `backend/eval` |
| `frontend/` | React + Vite UI (shortlist, check a tender, tracked tenders, firm profile) |
| `n8n/` | PPRA parsers, the daily ingest workflow and the deadline-reminder workflow |
| `langfuse/` | Optional self-hosted Langfuse stack for tracing model calls (`langfuse/README.md`) |
| `training/` | QLoRA fine-tune notebook for the relevance classifier |
| `docker-compose.yml` | Postgres (with pgvector for embeddings), Redis, MinIO, backend, n8n, frontend |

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
`OPENAI_EMBED_MODEL`). Any OpenAI-compatible server works through `OPENAI_BASE_URL`. For reasoning models,
`OPENAI_EFFORT_EXTRACT`, `OPENAI_EFFORT_QA` and `OPENAI_EFFORT_RELEVANCE` set `reasoning_effort` per task (empty = the
model's default).

### Local embeddings (optional)

Set `EMBED_BACKEND=ollama` to use BGE-M3 through Ollama instead of the hosted embedding model:

```bash
ollama pull bge-m3
```

From Docker, set `OLLAMA_URL=http://host.docker.internal:11434`. Vectors from different models are never compared;
run `POST /admin/embed-missing` after switching.

## Tests and tools

```bash
# backend tests (from backend/, using the built image); SQLite by default
docker run --rm -v "$(pwd):/srv" -w /srv tenderlens-backend python -m pytest -q
# calendar file and links (from frontend/)
node test_calendar.mjs
# the same tests on PostgreSQL + pgvector (create an empty database first)
docker run --rm --network tenderlens_default -e TEST_DATABASE_URL=postgresql+psycopg://tenderlens:tenderlens@db:5432/tl_test \
  -v "$(pwd):/srv" -w /srv tenderlens-backend python -m pytest -q

# evaluation CLI
docker compose exec -T backend python -m eval.cli <command>

# frontend build check
cd frontend && npx vite build

# PPRA parser tests
node n8n/test_parsers.js

# one-off batch ingest (backend must be running)
node n8n/ingest_batch.js --limit 100 --pages 4
```

### Cost controls

Every paid model call is logged to the `llm_calls` table (model, tokens, latency, estimated cost; never the prompt). See the
totals with `docker compose exec -T backend python -m eval.cli usage`, or `GET /admin/usage` (needs `X-Ingest-Token`).
Set `SPEND_CAP_USD` to refuse further paid calls once the estimated total reaches it (the API answers 402).
Prices in `backend/app/ai/usage.py` are list-price estimates; check them against the provider's pricing page.

Reading a tender with the LLM is the main cost. `EXTRACT_ON_INGEST` (`relevant` | `all` | `none`) decides which ingested
tenders are read immediately, `MAX_EAGER_EXTRACTIONS_PER_DAY` caps that per rolling 24 hours, and anything else is read the
first time someone opens it. Q&A uses keyword retrieval by default (`QA_RETRIEVAL=bm25`), so it makes no embedding calls.

Evaluation and fine-tuning details: `backend/eval/README.md` and `training/README.md`.
