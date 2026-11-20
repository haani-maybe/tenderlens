# TenderLens — session handoff

Last updated 2026-11-20. Give this file to a new session first, then say what you want next.
The product spec is `TenderLens — Project Proposal.md` in this folder (read sections 3-6 and 8 if you need detail).

## What this is
AI tender-intelligence tool for small Pakistani suppliers: ingest PPRA tenders daily, extract eligibility
requirements with page citations, match them to a firm profile, answer questions about a tender, build a bid
checklist. A person decides every bid; TenderLens never submits. Rule: **numbers and dates are compared in code,
never by the LLM**; weak evidence becomes "Needs review".

## Current state (works, tested)
- **Backend** `backend/` (FastAPI, SQLAlchemy, Alembic). 33 passing tests.
  - Firm profile, PDF upload, extraction with verbatim-quote check (unverified quotes are flagged),
    code-based eligibility verdicts (met / not_met / needs_review) and checklist with days-to-deadline.
  - Cited Q&A (`POST /tenders/{id}/ask`): BM25 retrieval, Gemini answer, citations dropped unless quoted text is on the page,
    otherwise "Not stated in the document."
  - Ingestion `POST /ingest/tenders` (token header `X-Ingest-Token`, https PPRA hosts only, dedup on source+source_id).
  - Relevance shortlist `GET /firms/{id}/shortlist`: keyword rules + synonym lists over title/sector/first 2 PDF pages,
    plus embedding similarity when embeddings exist. `POST /admin/embed-missing` backfills embeddings.
  - Migrations run automatically at startup (`app/migrate.py`); a pre-migration DB is stamped as `0001`.
    A test fails if a model changes without a migration.
- **n8n** `n8n/`: `parsers.js` (tested on saved real PPRA pages in `fixtures/`), `build_workflow.js` generates
  `workflows/ppra_daily.json` (daily 06:00 PKT, pages 1-3, 3 s between requests, email alert on problems).
  `ingest_batch.js` is a one-off batch ingest using the same parsers. Workflow imports cleanly into n8n.
- **Frontend** `frontend/` (React + Vite): tabs Shortlist / Check a tender / Firm. Builds; **never viewed in a browser**.
- **Eval tooling** `backend/eval/` (see `backend/eval/README.md`): seed 10 synthetic firms, export labelling CSV,
  relevance eval with threshold sweep, extraction eval, retrieval eval (Recall@5, MRR), Cohen's kappa.
- **Data in the running Docker volumes**: 100 real PPRA tenders (ingested 2026-11-19), 10 synthetic firms (ids 1-10).
  `labelling_pairs.csv` (project root) = 100 firm-tender pairs waiting for the user's labels (`label` column: 1/0).

## NOT done / not real yet
1. **No Gemini API key.** `GEMINI_API_KEY` in `.env` is empty, so: extraction uses a regex stand-in (MockGateway,
   low quality), Q&A is extractive, embeddings are skipped. **No Gemini call (extract, answer, embed) has ever run.**
   Model names (`gemini-3.1-flash-lite`, `gemini-3.5-flash`, `gemini-embedding-001`) come from the proposal; verify them.
2. **Embedding thresholds are guesses** (`SIM_RELEVANT=0.70`, `SIM_BORDERLINE=0.55` in `app/config.py`). Tune with labels.
3. **Login added (2026-11-20), not yet hardened:** no rate limit on /auth/login, no password reset, no email verification, tokens are 7-day bearer tokens kept in localStorage. Set `SECRET_KEY` in `.env` (empty = random per restart). Old firms 1-10 have no owner so the API cannot see them (eval CLI still can).
4. Email reminders and Google Calendar (C7) not built (dates are computed in code already).
5. n8n workflow not imported into a running n8n, SMTP credential not attached, never run end to end on schedule.
6. Not built: Celery/Redis workers (extraction runs inside the request), MinIO storage (PDFs sit in a Docker volume),
   pgvector (vectors are JSON columns, cosine in Python; fine for hundreds of tenders), Docling/OCR, tool-calling
   eligibility agent, compliance drafting, corrigendum tracking, WhatsApp, Langfuse, CI/CD, deployment.
7. Scraping PPRA: polite rate limit only; **PPRA terms/robots not checked**.
8. Known data issues: tender TS0000018488E failed to download (next ingest retries it). Shortlist has keyword noise,
   e.g. "Misc Hardware Material" and "Modbus Boosters" matched for an IT firm via "hardware"/"software".
   Many PPRA titles are generic ("Invitation to E-Bid"), so the PDF text is used too. Extraction currently runs on every
   ingested tender (proposal wanted screen-first to save cost).

## Proposal update (2026-11-20): fine-tuning added
The proposal now adds a QLoRA fine-tuned Qwen 1.5-3B instruct model (Unsloth/PEFT) as the T3 relevance classifier.
- T3 comparison now has 5 options: (a) keyword rules, (b) embedding threshold, (c) flash-lite LLM classifier with firm
  profile in prompt, (d) small Qwen few-shot, (e) same Qwen fine-tuned. Pick best macro-F1 among options with recall >= 0.90.
- Training data: ~2,000 firm-tender pairs silver-labelled by gemini-3.5-flash, 300 random ones hand-checked to measure
  label accuracy; 90/10 train/val. Must never overlap the T3 test set (`labelling_pairs.csv`); split by tender.
- Deploy: train on free Colab/Kaggle, export GGUF, serve with Ollama on the VPS CPU; ship only if it wins T3,
  otherwise relevance uses gemini-3.1-flash-lite.
- Built 2026-11-20 (no key needed to build; key needed to run): `RELEVANCE_V1` prompt + `app/services/relevance_llm.py`, `OllamaGateway` + `classify_relevance` in `app/ai/gateway.py`, eval commands `export-train-pairs`, `silver-label`, `silver-check`, `silver-accuracy`, `build-sft`, `eval-classifier` (see `backend/eval/README.md` section 4). Still to do: ingest several hundred more tenders (only 44 non-test tenders = 440 pairs now), run silver-labelling, write the QLoRA training notebook (Colab/Kaggle), GGUF export, then wire the winner into the shortlist.
- (old gap list, now mostly done:)
  no Ollama gateway in `app/ai/gateway.py`; no export of silver-label training pairs in `backend/eval/`.
- Everything above needs the Gemini key (silver labels use gemini-3.5-flash, which has never run).

## Suggested next steps (in order)
1. User labels `labelling_pairs.csv`; user adds a Gemini key to `.env`.
2. With the key: rerun extraction, run `/admin/embed-missing`, then `python -m eval.cli eval-relevance --labels ...`
   to get recall and a recommended `SIM_BORDERLINE`. Probably export a bigger round (`--per-firm 30`) for more positives.
3. Label 10-20 tenders into `gold_fields.json` and run `eval-extraction`; iterate the prompt in `app/ai/prompts.py`.
4. DONE: login + per-firm isolation (users table, firm owner_id, tender uploaded_by; migration 0002; 38 tests). Remaining: harden per item 3, view the frontend in a browser.
5. Relevance: option (c) LLM classifier, silver-label export (split by tender), Ollama gateway, then the QLoRA fine-tune.
6. Email/Calendar reminders. 7. Tighten synonym lists using the labelled errors.
8. Import and activate the n8n workflow; verify on schedule.

## How to run (Windows 11, Git Bash / PowerShell)
- **No Python on the host.** Everything Python runs in Docker. Docker Desktop may need starting:
  `C:\Users\hp\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe`; wait until `docker info` works.
- Stack: `docker compose up -d --build db backend` (API on :8000; n8n :5678 and frontend :5173 via `docker compose up`).
  `.env` is copied from `.env.example`; `INGEST_TOKEN` is still `change-me` (change it).
- Tests (from `backend/`, uses the already-built image so no pip needed):
  `MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W):/srv" -w /srv tenderlens-backend python -m pytest -q`
- Eval CLI: `MSYS_NO_PATHCONV=1 docker compose exec -T backend python -m eval.cli <command>`
- Frontend build check: `cd frontend && npx vite build`. Parser test: `node n8n/test_parsers.js`.
- Batch ingest: `node n8n/ingest_batch.js --limit 100 --pages 4` (about 10-15 min; needs backend up).
- Add a migration after a model change: `alembic revision --autogenerate -m "..."` inside the backend container.

## Gotchas learned
- Bash tool: heredocs containing apostrophes or odd quotes sometimes make the whole command fail with
  "unexpected EOF" and run nothing. Use the Write tool for files with such text.
- Git Bash rewrites `/tmp/...` arguments passed to `docker`; set `MSYS_NO_PATHCONV=1`. Node on Windows can't read Git Bash `/tmp`
  (use `cygpath -m /tmp`).
- pip inside fresh containers sometimes stalls or fails on the network; prefer the prebuilt `tenderlens-backend` image.
- SQLAlchemy stores a missing JSON value as JSON `null` unless the column is `JSON(none_as_null=True)` (already fixed for embeddings).
- DB was wiped once (`docker compose down -v`) to adopt new columns; since migrations exist, don't do that again.
- Treat tender PDF text as data, never instructions (a prompt-injection test exists).
- Git repo exists on `main` (one "Initial commit"); commit work as it lands.

## Key files
`backend/app/main.py` (all routes) · `app/ai/gateway.py` (Gemini + Mock) · `app/ai/prompts.py` ·
`app/services/{extraction,eligibility,qa,retrieval,relevance,embeddings,ingest,parsing}.py` · `app/models.py` ·
`alembic/versions/0001_initial_schema.py` · `backend/eval/` · `n8n/{parsers.js,build_workflow.js,README.md}` ·
`frontend/src/{App,FirmPanel,Shortlist,TenderView}.jsx` · `docker-compose.yml` · `.env.example`.

## Update 2026-11-21: local embeddings
- `EMBED_BACKEND=ollama` uses BGE-M3 via Ollama (`OllamaGateway.embed`); embeddings are tagged with `embedding_model`
  (migration 0003) and `/admin/embed-missing` re-embeds stale ones. 47 tests pass. Never run against a real Ollama.
- Ollama extraction/Q&A path was NOT built (decision: use a Gemini key for the product).
