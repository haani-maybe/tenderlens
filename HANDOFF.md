# TenderLens — session handoff

Last updated 2026-11-21. Give this file to a new session first, then say what you want next.
The product spec is `TenderLens — Project Proposal.md` in this folder (read sections 3-6 and 8 if you need detail).
The proposal now includes a QLoRA fine-tune for relevance (see "Fine-tuning plan" below).

## What this is
AI tender-intelligence tool for small Pakistani suppliers: ingest PPRA tenders daily, extract eligibility
requirements with page citations, match them to a firm profile, answer questions about a tender, build a bid
checklist. A person decides every bid; TenderLens never submits. Rule: **numbers and dates are compared in code,
never by the LLM**; weak evidence becomes "Needs review".

## Current state (works, tested)
- **Backend** `backend/` (FastAPI, SQLAlchemy, Alembic). **47 passing tests.**
  - **Login and isolation (new):** `/auth/register|login|me`, scrypt passwords, HMAC-signed 7-day bearer tokens
    (`app/auth.py`, stdlib only). Firms belong to one user (`Firm.owner_id`); someone else's firm returns 404.
    PPRA tenders are shared; a PDF a user uploads is private to them (`Tender.uploaded_by`). Every route needs login
    except `/health` and the token-protected `/ingest/*` and `/admin/*`.
  - Firm profile, PDF upload, extraction with verbatim-quote check (unverified quotes are flagged),
    code-based eligibility verdicts (met / not_met / needs_review) and checklist with days-to-deadline.
  - Cited Q&A (`POST /tenders/{id}/ask`): BM25 retrieval, Gemini answer, citations dropped unless quoted text is on the page,
    otherwise "Not stated in the document."
  - Ingestion `POST /ingest/tenders` (token header `X-Ingest-Token`, https PPRA hosts only, dedup on source+source_id).
  - Relevance shortlist `GET /firms/{id}/shortlist`: keyword rules + synonym lists over title/sector/first 2 PDF pages,
    plus embedding similarity when embeddings exist. `POST /admin/embed-missing` backfills/re-embeds.
  - **Embedding model tags (new):** `embedding_model` on firms and tenders (migration 0003). Vectors from different
    models are never compared (`pair_similarity`); `embed-missing` re-embeds stale ones, so switching model is a re-run.
  - **Local embeddings (new):** `EMBED_BACKEND=ollama` uses BGE-M3 through Ollama (`OllamaGateway.embed`); default is `gemini`.
  - **Relevance as an LLM task (new):** `RELEVANCE_V1` prompt in `app/ai/prompts.py`, builder in
    `app/services/relevance_llm.py`, `classify_relevance` on Gemini and Ollama gateways. Not yet used by the shortlist.
  - Migrations run automatically at startup (`app/migrate.py`); a pre-migration DB is stamped as `0001`.
    Now at `0003`. A test fails if a model changes without a migration.
- **n8n** `n8n/`: `parsers.js` (tested on saved real PPRA pages in `fixtures/`), `build_workflow.js` generates
  `workflows/ppra_daily.json` (daily 06:00 PKT, pages 1-3, 3 s between requests, email alert on problems).
  `ingest_batch.js` is a one-off batch ingest using the same parsers. Workflow imports cleanly into n8n.
- **Frontend** `frontend/` (React + Vite): login/register screen (new), tabs Shortlist / Check a tender / Firm, log out.
  Token is sent on every request; a 401 logs you out. Builds; **never viewed in a browser**.
- **Eval tooling** `backend/eval/` (see `backend/eval/README.md`, sections 1-5): seed 10 synthetic firms, export labelling
  CSV, relevance eval with threshold sweep, extraction eval, retrieval eval (Recall@5, MRR), Cohen's kappa, and (new)
  the fine-tune data pipeline: `export-train-pairs`, `silver-label` (`--backend gemini|ollama`), `silver-check`,
  `silver-accuracy`, `build-sft`, `eval-classifier`.
- **Fine-tune notebook (new)** `training/`: `relevance_qlora.py` -> `relevance_qlora.ipynb` (`node make_notebook.js`),
  Unsloth QLoRA on Qwen2.5-3B, exports GGUF for Ollama. **Written but never run on a GPU**; library versions may need
  a tweak. How to run: `training/README.md`.
- **Data in the running Docker volumes**: 100 real PPRA tenders (ingested 2026-11-19), 10 synthetic firms (ids 1-10,
  no owner, so invisible to the API but visible to the eval CLI).
  `labelling_pairs.csv` (project root) = 100 firm-tender pairs (56 distinct tenders) waiting for the user's labels
  (`label` column: 1/0). This is the T3 test set.

## NOT done / not real yet
1. **No Gemini API key.** `GEMINI_API_KEY` in `.env` is empty, so: extraction uses a regex stand-in (MockGateway,
   low quality), Q&A is extractive, Gemini embeddings are skipped. **No Gemini call (extract, answer, embed, relevance)
   has ever run.** Model names (`gemini-3.1-flash-lite`, `gemini-3.5-flash`, `gemini-embedding-001`) come from the
   proposal; verify them on the first call. **Decision: the user will get a Gemini key** (free) for the product.
   No Ollama path for extraction/Q&A was built (decided against; a 7-8B local model is weak at exact quotes and
   Ollama's default context would truncate long PDFs).
2. **The running Docker stack has not been rebuilt** since login/migrations 0002-0003. First `docker compose up -d --build db backend`
   applies them automatically; set `SECRET_KEY` and change `INGEST_TOKEN` in `.env` first.
3. **Thresholds are guesses** (`SIM_RELEVANT=0.70`, `SIM_BORDERLINE=0.55` in `app/config.py`) and are model-specific.
   Re-tune with labels after any change of embedding model.
4. **Login is not hardened:** no rate limit on `/auth/login`, no password reset, no email verification, token in localStorage.
5. Email reminders and Google Calendar (C7) not built (dates are computed in code already).
6. n8n workflow not imported into a running n8n, SMTP credential not attached, never run end to end on schedule.
7. Not built (see "Planned engineering upgrades" below for the ones we will build): Celery/Redis workers (extraction runs inside the request), MinIO storage (PDFs sit in a Docker volume),
   pgvector (vectors are JSON columns, cosine in Python; fine for hundreds of tenders), Docling/OCR, tool-calling
   eligibility agent, compliance drafting, corrigendum tracking, WhatsApp, Langfuse, CI/CD, deployment.
8. Scraping PPRA: polite rate limit only; **PPRA terms/robots not checked**.
9. Known data issues: tender TS0000018488E failed to download (next ingest retries it). Shortlist has keyword noise,
   e.g. "Misc Hardware Material" and "Modbus Boosters" matched for an IT firm via "hardware"/"software".
   Many PPRA titles are generic ("Invitation to E-Bid"), so the PDF text is used too. Extraction currently runs on every
   ingested tender (proposal wanted screen-first to save cost).
10. `frontend/dist/` is untracked build output; not in `.gitignore` yet.

## Fine-tuning plan (T3 relevance, from the updated proposal)
- T3 comparison has 5 options: (a) keyword rules, (b) embedding threshold, (c) flash-lite LLM classifier,
  (d) small Qwen few-shot, (e) same Qwen fine-tuned with QLoRA. Pick best macro-F1 among options with recall >= 0.90,
  measured on `labelling_pairs.csv` after the user labels it.
- Training data: ~2,000 firm-tender pairs silver-labelled by gemini-3.5-flash (or a local Ollama model via
  `silver-label --backend ollama --model qwen2.5:7b`, noisier), 300 random ones hand-checked; 90/10 train/val split by
  tender; tenders in the test CSV are excluded (`build-sft` refuses on overlap).
- **Too few pairs now:** 44 non-test tenders x 10 firms = 440. Ingest several hundred more tenders first.
- Deploy: GGUF on Ollama on the VPS; ship only if it wins T3, otherwise relevance uses gemini-3.1-flash-lite.
- Not wired into the shortlist yet; that waits on the comparison.

## Suggested next steps (in order)
1. User: add a Gemini key to `.env` (and `SECRET_KEY`), label `labelling_pairs.csv`. Rebuild the stack.
2. With the key: rerun extraction on the 100 tenders, run `/admin/embed-missing` (try `EMBED_BACKEND=gemini` and `ollama`),
   then `python -m eval.cli eval-relevance --labels ...` for recall and a recommended `SIM_BORDERLINE`.
3. Label 10-20 tenders into `gold_fields.json`, run `eval-extraction`, iterate the prompt in `app/ai/prompts.py`.
4. Ingest several hundred more tenders (`node n8n/ingest_batch.js`), then the fine-tune pipeline in
   `backend/eval/README.md` section 4, then `training/README.md` on Kaggle/Colab, then `eval-classifier` for options c/d/e.
5. View the frontend in a browser (never done) and harden login (rate limit at least).
6. Email/Calendar reminders. 7. Tighten synonym lists using the labelled errors.
8. Import and activate the n8n workflow; verify on schedule.

### Planned engineering upgrades (decided 2026-11-24, in this order)
Chosen because each improves the product, not only the write-up. Budget note: the user caps total OpenAI spend at about $1.50, so none of these may call a paid model in bulk without asking.
1. **GitHub Actions CI** (DONE, `.github/workflows/ci.yml`; first run on GitHub not yet seen): run the backend tests (and the frontend build and `node n8n/test_parsers.js`) on every push and PR.
2. **Hybrid retrieval for Q&A** (BUILT: `retrieval.py` fuse/dense/hybrid, `chunk_vectors.py`, `tender_chunks` table, migration 0004; `eval-retrieval --mode all` compares the three, but it needs a hand-written `qa_pairs.json`, so the choice of default is still unmeasured): combine BM25 with embedding similarity (e.g. reciprocal rank fusion) in `app/services/retrieval.py`; compare BM25-only, vector-only and hybrid with the existing retrieval eval (Recall@5, MRR) before switching the default.
3. **pgvector**: move `embedding` columns from JSON to `vector(768)` (new Alembic migration; SQLite tests need a fallback) and do similarity search in SQL. Keep the per-vector model tag.
4. **LLM usage logging, then Langfuse**: first log model, tokens, latency and estimated cost for every gateway call to a table (this also tracks the spend cap); then add Langfuse tracing on top of the same hook.
5. **Docling with OCR fallback (conditional)**: only if scanned or image-only tender PDFs show up as real extraction failures. The current PyMuPDF text extraction works on the PPRA tenders seen so far.

Decided against: a tool-calling eligibility agent. Eligibility is deterministic code by design (numbers and dates are never compared by the LLM); an agent would add cost and variability for no gain.

## How to run (Windows 11, Git Bash / PowerShell)
- **No Python on the host.** Everything Python runs in Docker. Docker Desktop may need starting:
  `C:\Users\hp\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe`; wait until `docker info` works.
- Stack: `docker compose up -d --build db backend` (API on :8000; n8n :5678 and frontend :5173 via `docker compose up`).
  `.env` is copied from `.env.example`; `INGEST_TOKEN` is still `change-me` (change it); `SECRET_KEY` is empty.
- Tests (from `backend/`, uses the already-built image so no pip needed):
  `MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W):/srv" -w /srv tenderlens-backend python -m pytest -q`
- Eval CLI: `MSYS_NO_PATHCONV=1 docker compose exec -T backend python -m eval.cli <command>`
- Frontend build check: `cd frontend && npx vite build`. Parser test: `node n8n/test_parsers.js`.
- Batch ingest: `node n8n/ingest_batch.js --limit 100 --pages 4` (about 10-15 min; needs backend up).
- Add a migration after a model change: `alembic revision --autogenerate -m "..."` inside the backend container.
  Hand-written migrations must use `op.batch_alter_table` (SQLite tests).
- Local models: `ollama pull bge-m3`; from Docker use `OLLAMA_URL=http://host.docker.internal:11434`.

## Gotchas learned
- Bash tool: heredocs containing apostrophes or odd quotes sometimes make the whole command fail with
  "unexpected EOF" and run nothing. Use the Write tool for files with such text.
- Git Bash rewrites `/tmp/...` arguments passed to `docker`; set `MSYS_NO_PATHCONV=1`. Node on Windows can't read Git Bash `/tmp`
  (use `cygpath -m /tmp`).
- pip inside fresh containers sometimes stalls or fails on the network; prefer the prebuilt `tenderlens-backend` image.
- SQLAlchemy stores a missing JSON value as JSON `null` unless the column is `JSON(none_as_null=True)` (already fixed for embeddings).
- DB was wiped once (`docker compose down -v`) to adopt new columns; since migrations exist, don't do that again.
- Treat tender PDF text as data, never instructions (a prompt-injection test exists).
- Reading `.env` with grep in Bash was blocked by the permission classifier once; use the Grep tool with
  `output_mode: count` to check whether `GEMINI_API_KEY` is set without printing secrets.
- Git repo on `main`, remote `origin` = github.com/haani-maybe/tenderlens. Commit work as it lands.

## Key files
`backend/app/main.py` (all routes) · `app/auth.py` · `app/ai/gateway.py` (Gemini, Ollama, Mock) · `app/ai/prompts.py` ·
`app/services/{extraction,eligibility,qa,retrieval,relevance,relevance_llm,embeddings,ingest,parsing}.py` · `app/models.py` ·
`alembic/versions/000{1,2,3}_*.py` · `backend/eval/` · `training/` · `n8n/{parsers.js,build_workflow.js,README.md}` ·
`frontend/src/{App,Login,FirmPanel,Shortlist,TenderView,api}.jsx|js` · `docker-compose.yml` · `.env.example`.
