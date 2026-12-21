# TenderLens metrics

Last updated 2026-12-21. All test sets are small and mostly written and labelled by Claude: treat results as smoke tests.

## Scoreboard

| Metric | Current | My number | Proposal target | Status |
|---|---|---|---|---|
| Field-level extraction accuracy | 100% (11 values) | 90% | ≥ 85% | Too few values to claim |
| Retrieval Recall@5 | 0.84 (32 held-out questions) | 0.86 | ≥ 0.85 | Just short |
| Groundedness (`gpt-5-nano`) | 96% (50 claims) | 94% | ≥ 90% | Meets proposal; too small to separate from 94% |
| Hallucination rate (`gpt-5-nano`) | 3% (2 of 64) | - | ≤ 5% | Meets, small sample |
| Wrong "eligible" verdicts | 16% of "Met" after a code fix (was 30%) | 3.67% | ≤ 3% confident-wrong "Met" | Missed; labels by Claude |
| QLoRA classifier macro-F1 | No model trained | 0.85 | Recall ≥ 0.90 | Not started |
| Relevance recall (keyword rules) | 0.90 "relevant" only; 1.00 with borderline | - | ≥ 0.90 | Meets; rules adjusted on the same pairs |
| Schema-valid extraction rate | Not measured | - | ≥ 98% | Not measured |
| Time per tender analysis | Median 44-52 s (extraction) | - | p95 ≤ 8 s | Missed |

## Q&A answers (2026-12-03)

64 questions: 49 answerable, 15 not. Labelled by Claude without seeing which model wrote each answer; not yet spot-checked.

| | `gpt-5-mini` | `gpt-5-nano` (now used) |
|---|---|---|
| Groundedness (claims supported by the cited page) | 91% of 56 | 96% of 50 |
| Correct, of answerable | 86% | 84% |
| Answerable questions refused | 5 of 49 | 5 of 49 |
| Unanswerable questions refused | 15 of 15 | 15 of 15 |
| Hallucination rate | 4 of 64 | 2 of 64 |
| Cost for 64 questions | $0.086 | $0.031 |
| Average time per answer | 8.3 s | 5.3 s |

The quality differences are a few questions, so the models are treated as equal and Q&A uses the cheaper one.

- 7 of the 10 refusals of answerable questions were answers rejected by the quote check.
- 2 of those (`mini`) were caused by a "..." mark between neighbouring passage pieces. Fixed after the run; not re-run.
- 3 (`nano`) had real quotes with the wrong page number. Fixed after the run (Q&A now corrects the page).
- Replaying the stored `nano` replies with that fix (no new model calls): 47 answered, 2 of 49 answerable refused,
  correct 90% (44 of 49), groundedness 96% (51 of 53 claims), hallucination unchanged. The table shows the original run.
- Answers and labels: `backend/eval/results/`.

## Wrong "Met" verdicts (2026-12-21)

Stored extractions run through the eligibility code for the 10 synthetic firms: 76 tenders with criteria, 971 "Met"
verdicts from 114 distinct requirements. Claude read the cited page text for each requirement and labelled it; not
spot-checked. No model calls.

| Requirement type | "Met" verdicts | Wrong | Requirements wrong |
|---|---|---|---|
| ATL status | 234 | 4% | 1 of 26 |
| EPADS registration | 459 | 18% | 9 of 51 |
| Minimum turnover | 102 | 37% | 10 of 18 |
| Years of experience | 176 | 94% | 18 of 19 |
| All | 971 | 30% (294) | 38 of 114 |

| Why wrong | Verdicts |
|---|---|
| A scoring line (marks), shown as a pass/fail requirement | 125 |
| Needs a particular kind of experience or turnover that the profile does not record | 90 |
| Clause misread as a different requirement (warranty as experience, GST or DGDP as EPADS) | 79 |

- "Wrong" means "Met" was not justified, not that the firm was proved ineligible.
- Without scoring lines: 169 of 971 (17%). As a share of all 3,300 verdicts: 9% (5% without scoring lines).
- 21 of the 65 tenders with a "Met" have at least one wrong one.
- Stored extractions come from older prompt versions; `EXTRACT_V4` is not measured.
- Only verdicts from the tender and firm profile; no firm documents exist in the database.
- Missed requirements and wrong "Not met" verdicts are not measured.
- Labels: `backend/eval/results/eligibility_met_labels_2026-12-21.json`.

### After the fix (same data and labels, 2026-12-21)

Experience is now "Met" only when extraction marks it as plain time in business, and marking lines are never judged.
The table above is the result before this change.

| | Before | After |
|---|---|---|
| "Met" verdicts | 971 | 795 |
| Wrong | 294 (30%) | 128 (16%) |
| Experience "Met" (wrong) | 176 (166) | 0 (0) |

- The whole gain is the experience check: stored extractions have neither new flag, so 10 justified experience verdicts
  are now "Needs review" and 64 marking-line verdicts are still "Met".
- Measured on the data that prompted the fix.
- The prompt that sets the flags, `EXTRACT_V5`, has not been run against a real model.

## Retrieval (keyword search, 2026-12-03)

| | Original questions (used to choose settings) | Held-out questions (32) |
|---|---|---|
| Page Recall@5, before | 0.72 (18) | 0.56 |
| Page Recall@5, after | 1.00 (17) | 0.84 |
| Recall@1, after | 0.65 | 0.53 |
| MRR, after | 0.76 | 0.66 |
| Answer text in passages @5 | 1.00 | 0.78 |
| Answer text in passages @8 (what the app sends) | 1.00 | 0.91 |

- Change: data sheet pages ranked higher; one passage per page.
- One original question was faulty (blank date in the tender) and moved to the unanswerable set, so 18 became 17.
- Older embedding results, before this change (R@5): keyword 0.67, dense 0.50, hybrid 0.61.

### Keyword, vector and hybrid on the 32 held-out questions (2026-12-21, after the change)

| Method | Recall@1 | Recall@5 | MRR | Answer in passages @5 | @8 |
|---|---|---|---|---|---|
| Keyword (used by the app) | 0.53 | 0.84 | 0.66 | 0.78 | 0.91 |
| Vector only | 0.31 | 0.78 | 0.51 | 0.78 | 0.91 |
| Hybrid | 0.38 | 0.88 | 0.58 | 0.88 | 1.00 |

Hybrid finds more within 5 and 8 passages but ranks the right page first less often. The gains are 1 to 3 questions, so it
is not clearly better. Embeddings: `text-embedding-3-small`, about $0.008.

## Requirement extraction (9 gold tenders, `gpt-5-nano`)

Criteria are labelled for only 4 of the 9 tenders (10 criteria).

| Run | Criteria P / R | Closing date | Citations on page | Required docs | Cost | Median time |
|---|---|---|---|---|---|---|
| V2, stored (2026-11-25) | 0.82 / 0.90 | 9/9 | 86% | 73 | - | - |
| V2 (11-27) | 0.91 / 1.00 | 9/9 | 90% | 84 | $0.048 | 44 s |
| V3 first | 0.82 / 0.90 | 9/9 | 95% | 62 | $0.056 | 49 s |
| V3 repeat | 1.00 / 0.90 | 9/9 | 91% | 80 | $0.056 | 52 s |
| Low reasoning effort | 0.46 / 0.60 | - | - | - | $0.019 | 11.7 s |
| V4 | Not run | | | | | |
| V5 (current prompt) | Not run | | | | | |

- Field accuracy of 100% is on the stored V2 results: 9 closing dates, 1 bid security amount, 1 pre-bid date.
- Required-document lists vary between runs: one tender gave 9, 22, 7 and 14 over four runs.

## Relevance shortlist (100 labelled pairs, 20 relevant)

| Method | Precision | Recall | Macro-F1 |
|---|---|---|---|
| Keyword rules, first version | 0.71 | 1.00 | - |
| Keyword rules, "relevant" only | 0.86 | 0.90 | 0.92 |
| Keyword rules, relevant + borderline | 0.61 | 1.00 | - |
| Embedding similarity alone | - | - | 0.63 (best) |

## Spend

| | USD |
|---|---|
| Logged | 0.30 |
| Estimated, before logging | 0.50 |
| Total of the 1.50 budget | about 0.80 |

Costs use estimated model prices; check the OpenAI usage page.

## How to update

Run inside the backend container (`docker compose exec -T backend python -m eval.cli ...`). Commands marked paid call a model.

| Metric | Command |
|---|---|
| Retrieval | `eval-retrieval --qa eval/qa_pairs.json` and `eval/qa_pairs_heldout.json` |
| Q&A answers (paid) | `eval-answers --qa eval/qa_pairs.json eval/qa_pairs_heldout.json eval/qa_unanswerable.json --out answers.json`, label, then `score-groundedness answers.json` |
| Extraction | `eval-extraction --gold eval/gold_fields.json` (add `--rerun` for a paid fresh run) |
| Relevance | `eval-relevance --labels eval/labelling_pairs.csv` |
| Spend | `usage` |

When a number changes, update the scoreboard and the date at the top.
