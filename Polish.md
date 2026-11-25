# TenderLens: polish backlog

Optional and engineering-upgrade work, deferred until the core product and the frontend are done.
Keep OpenAI spend minimal (budget about $1.50 total); nothing here should run bulk paid calls without asking.

## Engineering upgrades
- **pgvector.** Move the `embedding` columns (firms, tenders, `tender_chunks`) from JSON to `vector(768)` with a new Alembic
  migration (SQLite tests need a fallback) and do similarity search in SQL. Keep the per-vector model tag.
- **LLM usage logging, then Langfuse.** Log model, tokens, latency and estimated cost for every gateway call to a table
  (this also tracks the spend cap); then add Langfuse tracing on the same hook.
- **Docling / OCR fallback (conditional).** Only if scanned or image-only PDFs show up as real extraction failures.
  PyMuPDF text extraction works on the PPRA tenders seen so far.
- **Background workers (Celery + Redis).** Extraction currently runs inside the request.
- **Object storage (MinIO).** PDFs currently sit in a Docker volume.
- **Retrieval upgrades.** A reranker or query rewriting for Q&A if BM25 (R@5 0.67 on the 18-question set) is not good enough;
  grow `backend/eval/qa_pairs.json` first so differences are measurable.

## Product features not built
- Compliance drafting (draft the bid documents checklist/forms).
- Corrigendum tracking (detect amendments to a tender already followed).
- WhatsApp alerts.

## Models
- Relevance fine-tune pipeline (`backend/eval/README.md` section 4, `training/`): needs hundreds more tenders and a GPU;
  only worth it if a small classifier beats the keyword rules on `labelling_pairs.csv`. The rules currently reach
  macro-F1 0.92 (relevant only) and recall 1.00 (relevant + borderline), so this is low priority.
- Option (c) comparison: `eval-classifier --backend openai` against the rules (about 100 cheap calls, ask first).
- Gemini and Ollama gateways have never been called with a real key.

## Data quality
- Re-extract the stored tenders with the current prompt (`python -m eval.cli reextract --ids ...`, costs API calls;
  only the 9 gold tenders have been re-extracted so far).
- Grow `gold_fields.json` beyond 9 tenders (criteria are labelled for only 4); Claude drafted it, so spot-check it.
- Chunk vectors cached before the chunking change (retrieval boilerplate stripping) may be stale; they are only used when
  `QA_RETRIEVAL=hybrid`, and are rebuilt when the chunk count differs.
