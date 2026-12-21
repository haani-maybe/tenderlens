# Labelling and evaluation

Run from `backend/`. With Docker: `docker compose run --rm backend python -m eval.cli <command>`
(mount a folder or use `docker compose cp` to move CSV/JSON files in and out).

## 1. Relevance (shortlist)

```
python -m eval.cli seed-firms                      # 10 synthetic firms from eval/synthetic_firms.json
python -m eval.cli export-pairs --out pairs.csv    # 30 firm-tender pairs per firm
# open pairs.csv in Excel/Sheets, fill `label`: 1 = this firm should see this tender, 0 = no
python -m eval.cli eval-relevance --labels pairs.csv
```

The shipped labels are in `labelling_pairs.csv` in this folder (100 firm-tender pairs for the 10 synthetic firms, 20 relevant).
Labelling rule (write yours down before starting and keep it fixed): label 1 if a reasonable supplier in this
firm's line of business would want to read the tender, even if they might not win it. Recall matters more than
precision, so when unsure label 1.

The report compares rules only, rules + borderline, and rules OR embedding similarity, sweeps the similarity
threshold, and recommends `SIM_BORDERLINE` (best macro-F1 among thresholds with recall >= 0.90). Set it in `.env`.

Caveats: the exported sample favours likely positives, so precision is optimistic; recall is the number to trust.
Aim for 100+ labelled pairs with 20+ relevant before believing any threshold.

Agreement: copy `pairs.csv`, relabel a random 20% a week later in a second file, then
`python -m eval.cli kappa pairs.csv pairs_second.csv` (only pairs labelled in both are compared).

## 2. Extraction

`gold_fields.json`, keyed by tender id or PPRA number; include only the fields you labelled:

```json
{
  "TS0000018503E": {
    "bid_security_amount_pkr": 500000,
    "bid_security_forms": ["pay order"],
    "closing_date": "2026-12-22",
    "procurement_method": "Single Stage-One Envelope",
    "criteria": [{"type": "min_turnover", "amount_pkr": 50000000, "years": 3},
                 {"type": "epads_registration"}]
  }
}
```

Labelling rule used by the shipped `gold_fields.json` (9 tenders): `criteria` lists only **mandatory pass/fail** requirements of the
five checkable types (min_turnover, min_experience_years, similar_contracts, epads_registration, atl_status). Evaluation or
scoring tables ("5 projects = 20 marks") only award points and are not criteria; `other` criteria are ignored by the scorer.
Closing dates were checked in the PDFs. Fields you leave out of an entry are simply not scored.

`python -m eval.cli eval-extraction --gold gold_fields.json` scores the stored extractions.
`python -m eval.cli reextract --gold gold_fields.json` (or `--ids 12 TS0000018503E`) re-runs extraction on stored tenders and
saves the result; it costs API calls, so use it after a prompt change and then re-score.
Add `--rerun` to call the model again (use it to compare prompts or models; it costs API calls) and count invalid outputs.
Criteria are matched on (type, amount_pkr, years, count). Also reports how many citations are found on their page.

## Q&A groundedness

`python -m eval.cli eval-answers --qa eval/qa_pairs.json eval/qa_pairs_heldout.json eval/qa_unanswerable.json --out answers.json`
runs the app's own Q&A on each question (paid; resumable; stops at `--max-usd`). `qa_unanswerable.json` holds questions the
document cannot answer. Read each answered item against its `cited_passages`, add the label described in
`groundedness.py`, then run `python -m eval.cli score-groundedness answers.json`. To compare models, set `OPENAI_QA_MODEL`
for the run. `qa_pairs_100.json` (100 questions on 22 other tenders, mostly worded unlike the documents) is also accepted
by `--qa`; do not tune anything on it. Tune on `qa_pairs_practice.json` (45 questions on 10 other tenders).

## 3. Q&A retrieval

`qa_pairs.json`: `[{"tender": 12, "question": "What form of bid security is accepted?", "page": 2}]`
(`page` may be a list when several pages answer it).

An optional `answer` (a regular expression) also checks that the retrieved passage contains the answer, not only that it
comes from the right page. `qa_pairs_heldout.json` holds 32 more questions on 7 other tenders: choose ranking settings on
`qa_pairs.json` and use the held-out file only to check them.

`python -m eval.cli eval-retrieval --qa qa_pairs.json` reports Recall@1, Recall@5, MRR and lists missed questions
for error analysis. `--mode bm25|dense|hybrid|all` compares retrieval methods (dense and hybrid need an embedding model and
cost a fraction of a cent for a handful of tenders). It searches with the question as written: the app's rewording
(`QA_REWRITE`) is not applied. The repo ships `qa_pairs.json` (18 questions, gold pages checked by hand
in the PDFs). On it BM25 beat dense and hybrid, so Q&A defaults to BM25 (`QA_RETRIEVAL`).

## 4. Relevance fine-tune (T3 options c, d, e)

All of these use one prompt (`RELEVANCE_V1`, built by `app/services/relevance_llm.py`), so models are comparable.

```
python -m eval.cli export-train-pairs --test-labels pairs.csv --out train_pairs.jsonl   # tenders in pairs.csv are excluded; split by tender
python -m eval.cli silver-label --in train_pairs.jsonl --out train_labeled.jsonl         # needs GEMINI_API_KEY; resumable; --limit N to try
python -m eval.cli silver-check --in train_labeled.jsonl --out silver_check.csv          # label 300 by hand in human_label
python -m eval.cli silver-accuracy --check silver_check.csv
python -m eval.cli build-sft --in train_labeled.jsonl --test-labels pairs.csv --out-dir sft   # train.jsonl / val.jsonl; refuses on test overlap
python -m eval.cli eval-classifier --labels pairs.csv --backend gemini                   # option c (flash-lite)
python -m eval.cli eval-classifier --labels pairs.csv --backend ollama --model qwen2.5:3b # option d; later the fine-tune's name for e
```

Ollama: set `OLLAMA_URL` (from Docker on Windows: `http://host.docker.internal:11434`). Unusable model answers count as
"not relevant" in `eval-classifier`, the worst case for recall. 100 tenders x 10 firms is far below the ~2,000 pairs
planned, and the test set uses 56 tenders, so ingest several hundred more tenders first.

## 5. Local embeddings (BGE-M3) instead of Gemini
`ollama pull bge-m3`, set `EMBED_BACKEND=ollama` (and `OLLAMA_URL`) in `.env`, restart the backend, then
`POST /admin/embed-missing` (with the ingest token). Every stored vector is tagged with its model; switching backend
and re-running `embed-missing` re-embeds everything, and vectors from different models are never compared.
Similarity thresholds are model-specific: re-run `eval-relevance` and re-pick `SIM_BORDERLINE` after any switch.
