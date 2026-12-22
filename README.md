# TenderLens

AI tender-intelligence tool for small Pakistani suppliers. It ingests PPRA tenders, shows a firm the ones that match its
line of business, extracts each tender's requirements with page citations, checks them against the firm's profile and
documents, answers questions about a tender, and builds a bid checklist with reminders. A person decides every bid;
TenderLens never submits anything.

**Design rules:** numbers and dates are compared in code, never by the model. Weak or conflicting evidence becomes
"Needs review". Tender text is treated as data, never as instructions.

## Features

**Finding tenders**
- Daily PPRA ingestion through n8n (public pages only, at a polite rate)
- Relevance shortlist per firm (keyword rules; the PPRA category label counts less than the title); closed tenders are hidden
- PDF upload for any tender; uploads are private to the person who uploaded them
- Screen-first extraction: an ingested tender is only read by the model when it matches a firm, or when someone opens it

**Understanding a tender**
- Mandatory requirements, required documents, evaluation criteria, bid security and dates, with quotes checked verbatim
  against their pages; every cited page opens inline
- Questions answered from the document with cited quotes, otherwise "Not stated in the document." Each question is also
  reworded in tender terms before searching, so it need not use the document's words (keyword retrieval by default, hybrid
  keyword + embeddings optional; a short document is read whole)
- Closing dates follow the PPRA listing, including later changes picked up by ingestion; a different date in the document
  is flagged

**Checking eligibility**
- Code-based verdicts (met / not met / needs review) for turnover, experience, similar contracts, EPADS registration and
  Active Taxpayer status, each with the tender clause. EPADS and Active Taxpayer requirements the model leaves out are
  picked up from the text by pattern
- Document vault per firm: certificates and statements with expiry dates (PDF, PNG, JPEG, 10 MB). An expired ATL or EPADS
  proof marks that requirement not met, one expiring before the tender closes needs review, and other documents are shown
  as support. Documents are matched by the type the owner gives them
- On request, turnover is read from a financial statement and contracts from an experience certificate. The owner confirms
  the figures before code uses them; disagreements with the profile become "Needs review"
- On request, a suggestion of which past contracts look like the "similar work" a tender asks for; the verdict stays with
  the person

**Preparing a bid**
- Checklist of documents to prepare, showing what is on file, missing or due for renewal, with items ticked off per firm
- Email reminders 7, 3 and 1 days before a tracked tender closes and 3 and 1 days before its pre-bid meeting
- Google Calendar links and a downloadable calendar file for both dates

**Running it**
- Login with per-user firm isolation and rate-limited failed logins
- Usage log of every paid model call (tokens, latency, estimated cost) with an optional spend cap, and optional self-hosted
  Langfuse tracing

## Evaluation

Small test sets, labelled by an AI assistant (Claude) and not spot-checked by a person.

- **Field accuracy 99%** (106 of 107 clearly stated closing dates, pre-bid dates and bid security amounts, 71 tenders): [labels](backend/eval/gold_fields_76.json), [extractions](backend/eval/results/extraction_v5_gpt-6-luna_2026-12-21.json)
- **Page Recall@5 0.63 → 0.87** with question rewording (100 questions, keyword search): [questions](backend/eval/qa_pairs_100.json); the rewordings and retrieval scores were not saved
- **96 of 100 answers correct**, all answerable questions: [answers and labels](backend/eval/results/qa_answers_2026-12-21_gpt-6-luna_100q_rewrite.json)
- **0 wrong "met" verdicts of 1,206** (76 tenders, 10 synthetic firms, 93% tax or EPADS registration): [labels](backend/eval/results/eligibility_met_labels_v5_2026-12-21.json)

## Structure

| Path | What it is |
|---|---|
| `backend/` | FastAPI, SQLAlchemy, Alembic. Tests in `backend/tests`, evaluation tooling in `backend/eval` |
| `frontend/` | React + Vite UI: shortlist, check a tender, tracked tenders, firm profile and documents |
| `n8n/` | PPRA parsers, the daily ingest workflow and the reminder workflow (`n8n/README.md`) |
| `langfuse/` | Optional self-hosted Langfuse stack for tracing model calls (`langfuse/README.md`) |
| `training/` | QLoRA fine-tune notebook for a relevance classifier |
| `docker-compose.yml` | PostgreSQL with pgvector, backend, frontend and n8n (Redis and MinIO are defined but not used) |

## Getting started

Requires Docker.

```bash
cp .env.example .env
# edit .env: set SECRET_KEY, change INGEST_TOKEN, and add OPENAI_API_KEY (or GEMINI_API_KEY)
docker compose up -d --build db backend frontend n8n
```

| Service | Address |
|---|---|
| App | http://localhost:5173 |
| API (interactive docs at `/docs`) | http://localhost:8000 |
| n8n | http://localhost:5678 |

Database migrations apply automatically when the backend starts. Without an API key the app runs on an offline mock model,
which is useful for development only.

**Ingestion and reminders** need the two workflows imported into n8n, an SMTP credential attached to their email nodes, and
`ALERT_EMAIL_FROM` / `ALERT_EMAIL_TO` set in `.env`. See `n8n/README.md`. For a one-off load without n8n, run
`INGEST_TOKEN=... node n8n/ingest_batch.js --limit 100 --pages 4`.

## Using the app

1. Register, then create a firm on the **Firm** tab: sectors, experience, staff, turnover by year, past contracts and
   registrations.
2. Add the firm's documents below the profile, with their type and expiry date. For financial statements and experience
   certificates, **Read figures from this file**, check them against the file and confirm the right ones.
3. Open **Shortlist** and choose **Check eligibility** on a tender, or upload a PDF under **Check a tender**. The first
   reading of a long tender takes up to a minute or so.
4. Review the verdicts, their cited pages and the evaluation criteria; tick off checklist items; ask questions.
5. Press **Track deadline** to get reminders, or add the dates to a calendar.

## Configuration

All settings are environment variables in `.env`; `.env.example` lists them.

### AI provider

`AI_BACKEND=auto` uses OpenAI when `OPENAI_API_KEY` is set and Gemini when only `GEMINI_API_KEY` is set. Force one with
`AI_BACKEND=openai`, `gemini` or `mock`. `OPENAI_EXTRACT_MODEL` reads tenders; `OPENAI_QA_MODEL` rewords and answers
questions; `OPENAI_REASON_MODEL` reads firm documents, compares contracts and retries a failed extraction;
`OPENAI_EMBED_MODEL` makes embeddings. Any
OpenAI-compatible server works through `OPENAI_BASE_URL`. For reasoning models, `OPENAI_EFFORT_EXTRACT`,
`OPENAI_EFFORT_QA` and `OPENAI_EFFORT_RELEVANCE` set `reasoning_effort` per task (empty = the model's default; lower
extraction effort misses requirements).

### Local embeddings (optional)

Set `EMBED_BACKEND=ollama` to use BGE-M3 through Ollama instead of the hosted embedding model:

```bash
ollama pull bge-m3
```

From Docker, set `OLLAMA_URL=http://host.docker.internal:11434`. Vectors from different models are never compared; run
`POST /admin/embed-missing` after switching.

### Cost controls

Every paid model call is logged to the `llm_calls` table (model, tokens, latency, estimated cost; never the prompt). See the
totals with `docker compose exec -T backend python -m eval.cli usage`, or `GET /admin/usage` (needs `X-Ingest-Token`).
Set `SPEND_CAP_USD` to refuse further paid calls once the estimated total reaches it (the API answers 402). Prices in
`backend/app/ai/usage.py` are list-price estimates; check them against the provider's pricing page.

Reading a tender with the model is the main cost. `EXTRACT_ON_INGEST` (`relevant` | `all` | `none`) decides which ingested
tenders are read immediately, `MAX_EAGER_EXTRACTIONS_PER_DAY` caps that per rolling 24 hours, and anything else is read the
first time someone opens it. Questions use keyword retrieval by default (`QA_RETRIEVAL=bm25`), so they make no embedding
calls. Rewording adds one small model call and a few seconds to each question; `QA_REWRITE=false` turns it off, at the
cost of missing answers worded differently from the question.

## What leaves your machine

| Data | Sent to | When |
|---|---|---|
| Tender text, including uploaded PDFs | AI provider | The tender is read or embedded |
| A question and the matching passages (the whole document if it is short) | AI provider | Someone asks about a tender |
| A firm's sectors and past contract titles | AI provider (embeddings) | The shortlist is opened for a new or changed profile |
| Text of one firm document | AI provider | Only when its owner asks to read its figures |
| A requirement and the firm's contract titles | AI provider | Only when someone asks to compare them |
| Reminder emails | Your SMTP server | A reminder is due |
| Tender title, date and link | Google | Only when someone opens a calendar link |

Verdicts, dates and amounts are compared locally. With `EMBED_BACKEND=ollama`, embeddings stay on the machine. If Langfuse
tracing is enabled, prompts and answers are sent to the configured instance, except for firm documents and contract
comparisons.

## Limitations

- Decision support only, not legal advice. Read the tender before deciding, and submit bids yourself on EPADS.
- Extraction can miss or mislabel requirements. The list of required documents in particular varies between readings.
- Documents are matched to checklist items by type and common wording; "on file" does not mean a document satisfies the clause.
- Scanned or image-only PDFs have no text to read.
- A changed deadline is only noticed for tenders on the PPRA listing pages that ingestion fetches.
- Calendar entries are added by the person; TenderLens does not write to anyone's calendar.
- Uploaded files are not encrypted on disk, there is no password reset or email verification, and the default configuration is
  meant for local use.

## Tests and tools

```bash
# backend tests, SQLite (from backend/, using the built image)
docker run --rm -v "$(pwd):/srv" -w /srv tenderlens-backend python -m pytest -q

# the same tests on PostgreSQL + pgvector
docker compose exec -T db psql -U tenderlens -c "create database tl_test"
docker run --rm --network tenderlens_default -e TEST_DATABASE_URL=postgresql+psycopg://tenderlens:tenderlens@db:5432/tl_test \
  -v "$(pwd):/srv" -w /srv tenderlens-backend python -m pytest -q

# frontend (from frontend/)
node test_calendar.mjs && npx vite build

# PPRA parser tests
node n8n/test_parsers.js

# evaluation CLI
docker compose exec -T backend python -m eval.cli <command>
```

Evaluation and fine-tuning details: `backend/eval/README.md` and `training/README.md`.
