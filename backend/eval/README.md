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

`python -m eval.cli eval-extraction --gold gold_fields.json` scores the stored extractions.
Add `--rerun` to call the model again (use it to compare prompts or models; it costs API calls) and count invalid outputs.
Criteria are matched on (type, amount_pkr, years, count). Also reports how many citations are found on their page.

## 3. Q&A retrieval

`qa_pairs.json`: `[{"tender": 12, "question": "What form of bid security is accepted?", "page": 2}]`
(`page` may be a list when several pages answer it).

`python -m eval.cli eval-retrieval --qa qa_pairs.json` reports Recall@1, Recall@5, MRR and lists missed questions
for error analysis. It currently measures the keyword (BM25) retriever; rerun after adding embeddings to compare.
