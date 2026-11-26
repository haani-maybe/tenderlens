# TenderLens: polish backlog

Optional and engineering-upgrade work. The core product is finished (see `HANDOFF.md` for the full state and the working rules).
Rules that apply to everything here: keep OpenAI spend minimal (about $1.50 total; check `python -m eval.cli usage`), ask before
bulk paid calls, ask before pushing, and remember this is a learning project, so prefer items that teach something or fix a
measured weakness over "production" work.

Already done and **not** in this list: usage logging with a spend cap, Langfuse tracing, pgvector, deadline reminders, screen-first
extraction, CI on SQLite and PostgreSQL, the frontend review.

## Suggested order
1. **`reasoning_effort` test** (cheap, measurable, directly reduces cost): see "Cost and quality" below.
2. **Retrieval upgrades** (the weakest measured part of the product).
3. **Grow the evaluation sets** (everything above is judged on 9 and 18 items).
4. Anything else only if it interests you.

## First, before trusting the newest features
- Required documents vary widely between runs with V2 and V3 alike (see HANDOFF). Label them for a few tenders (no gold set
  scores them), then try extracting them in a separate call or from the data-sheet pages only. Costs model calls, ask first.
- Evaluation criteria are sometimes bare labels from score tables; ask for a complete statement with its number in the
  prompt, then re-check criteria quality.
- Figure reading and the similar-work suggestion have only seen made-up samples; try real documents. No eval exists.

## Cost and quality
- **`reasoning_effort`.** Tested for extraction: `low` halves criteria quality, so the default stays (see HANDOFF). Q&A
  effort cannot be judged yet: there is no answer-quality eval.
- **Extraction scoring.** The criteria score does not penalise some repeated or mislabelled entries; tighten it
  (`evaluate_extraction` in `backend/eval/cli.py`).
- **Spend cap.** Consider `SPEND_CAP_USD=1.5` and `SPEND_BASELINE_USD=0.5` in `.env` (off by default). Check `PRICES` in
  `backend/app/ai/usage.py` against OpenAI's pricing page; they are list-price estimates written from memory.
- **Option (c) relevance comparison:** `eval-classifier --backend openai` against the keyword rules (about 100 cheap calls, ask
  first). Only worth it if the 13 remaining false positives (precision 0.61 with borderline) matter.

## Retrieval and extraction quality
- **Q&A retrieval** (BM25 R@5 0.67; hybrid and dense were worse): ideas, in order of cost: query rewriting, a small reranker over
  the top 20 chunks, chunks that keep their section heading (the data-sheet line "Bid Validity period shall be: 120 Days" is
  buried among generic instruction pages), better handling of the EPADS data-sheet pages. Measure on `backend/eval/qa_pairs.json`.
- **Extraction misses:** turnover look-back years are sometimes null (the one remaining false negative in the gold set); 86% of
  citations are found on their page; some tenders still show 0 criteria. Iterate `EXTRACT_V2` in `backend/app/ai/prompts.py`.
- **Shortlist noise:** keyword rules still match "Modbus Boosters" to an IT firm via "software"; tighten the synonym lists using
  the labelled errors (`backend/eval/labelling_pairs.csv`).
- **Re-extract the stored tenders** with the current prompt (`python -m eval.cli reextract --ids ...`; ~91 old-prompt tenders;
  costs API calls, roughly 20-30 cents, ask first).

## Evaluation sets
- Grow `backend/eval/gold_fields.json` (9 tenders; criteria labelled for only 4) and `qa_pairs.json` (18 questions). Both were
  drafted by Claude from the PDFs: spot-check them. Aim for 30+ tenders and 50+ questions before trusting small differences.
- Label more relevance pairs (20 positives is thin) and re-check the rule weights.

## Engineering upgrades
- **Docling / OCR fallback (conditional).** Only if scanned or image-only PDFs show up as real extraction failures. PyMuPDF text
  extraction works on every PPRA tender seen so far.
- **Background workers (Celery + Redis).** Extraction currently runs inside the request (a lazily read tender makes the first open
  slow; a big PDF can take a minute). Redis is already in `docker-compose.yml`.
- **Object storage (MinIO).** PDFs sit in a Docker volume. MinIO is already in `docker-compose.yml`.
- **HNSW index** on `tender_chunks`/`tenders` embeddings, only if a top-k search over thousands of tenders is ever needed (see
  HANDOFF: not useful at 225 tenders).
- **Login hardening** (deliberately skipped): password reset, email verification, token out of localStorage (httpOnly cookie).
- **Frontend:** automated tests, a proper mobile pass, a spinner/progress for the 15-20 s first read of a PDF.
- **Langfuse:** it is optional and heavy (a few GB of RAM); stop it when not in use
  (`docker compose -f langfuse/docker-compose.yml down`; add `-v` only to delete traces).

## Product features not built
- Compliance drafting (draft the bid documents checklist and forms).
- Corrigendum tracking (detect amendments to a tender already followed). Changed closing dates on the fetched listing pages are
  picked up; changed documents and conditions, tenders further down the listing, and telling the user are not done.
- Document vault upgrades: detect type and expiry date from the file, read scans and images (OCR), remind before a document
  expires.
- Create calendar events through the Google Calendar API (links and .ics files exist).
- WhatsApp alerts; Google Calendar reminders (email reminders exist).
- Deployment (hosting, HTTPS, secrets handling): not needed for a learning project.

## Models
- Relevance fine-tune pipeline (`backend/eval/README.md` section 4, `training/`): needs hundreds more tenders and a GPU, and only
  matters if a small classifier beats the keyword rules on `labelling_pairs.csv`. The rules already reach macro-F1 0.92
  ("relevant" only) and recall 1.00 (relevant + borderline), so this is low priority.
- Gemini and Ollama gateways have never been called with a real key (they are instrumented for usage logging and tracing but
  untested against the real APIs).

## Verification debts
- Deadline-reminder emails have never been sent for real (see HANDOFF "Open items").
- A second full n8n ingestion run to confirm the 26 earlier failures are gone.
- Chunk vectors cached before the chunking change may be stale; they are only used with `QA_RETRIEVAL=hybrid` and are rebuilt
  when the chunk count differs.
