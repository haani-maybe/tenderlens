# TenderLens metrics

Last updated 2026-12-21. All test sets are small and mostly written and labelled by Claude: treat results as smoke tests.

## Scoreboard

| Metric | Current | My number | Proposal target | Status |
|---|---|---|---|---|
| Field-level extraction accuracy | 99% (106 of 107 values, `gpt-6-luna`) | 90% | ≥ 85% | Meets; clearly stated values only |
| Field accuracy, harder values | 93% (100 of 107) | - | - | 51 of these are absent pre-bid dates |
| Retrieval Recall@5 | 0.87 with question rewording (100 questions; 0.63 without) | 0.86 | ≥ 0.85 | Meets, by about two questions |
| Groundedness (`gpt-6-luna`) | 100% (109 of 109 claims, 100 questions); 98% (57 of 58) on the earlier 64 | 94% | ≥ 90% | Meets; labels not blind |
| Hallucination rate (`gpt-6-luna`) | 2% (1 of 64, includes unanswerable questions); 0 of 100 answerable | - | ≤ 5% | Meets, small sample |
| Wrong "eligible" verdicts | 0 of 1,206 (`gpt-6-luna`, 76 tenders); 93% are ATL or EPADS | 3.67% | ≤ 3% confident-wrong "Met" | Missed; labels by Claude |
| QLoRA classifier macro-F1 | No model trained | 0.85 | Recall ≥ 0.90 | Not started |
| Relevance recall (keyword rules) | 0.90 "relevant" only; 1.00 with borderline | - | ≥ 0.90 | Meets; rules adjusted on the same pairs |
| Schema-valid extraction rate | 76 of 76 (`gpt-6-luna`) | - | ≥ 98% | Meets on count; lower bound ~96% |
| Time per tender analysis | Median 22 s (extraction, `gpt-6-luna`, 76 tenders) | - | p95 ≤ 8 s | Missed |

## Q&A answers on `gpt-6-luna` (2026-12-21)

Same 64 questions. Cost $0.013.

| Groundedness | Correct, of answerable | Answerable refused | Unanswerable refused | Hallucination |
|---|---|---|---|---|
| 98% (57 of 58 claims) | 94% (46 of 49) | 1 of 49 | 14 of 15 | 1 of 64 |

- Labelled by Claude knowing the model, unlike the earlier run, and not spot-checked.
- The one unsupported claim adds the tender notice's generic bid securing declaration to the data sheet's list.
- The answered unanswerable question (is ISO required?) is a borderline call, labelled correct.
- Answers and labels: `backend/eval/results/qa_answers_2026-12-21_gpt-6-luna.json`.

## Q&A on the 100 new questions, rewording on (2026-12-21)

| Groundedness | Correct, of all 100 | Correct, of answered | Refused | Hallucination |
|---|---|---|---|---|
| 100% (109 of 109 claims) | 96 | 96 of 96 | 4 | 0 |

- The 4 refusals: in 3 the search sent the wrong pages; in 1 the answer was in the passages and the model still refused.
- The first run refused 6. Two were on a one-page notice (tender 25) whose table was trimmed off the passage. Documents
  of 8,000 characters or less are now sent whole, and the 7 questions on such documents were answered again. That fix
  came from these questions, so those 2 are not a held-out gain. Answer in passages is now 92 of 100 (was 90).
- Claude wrote the questions and labelled the answers, not blind. Most ask for a single fact, and all are answerable,
  so this does not test refusing. No run without rewording to compare.
- Cost $0.029. Answers and labels: `backend/eval/results/qa_answers_2026-12-21_gpt-6-luna_100q_rewrite.json`.

## Q&A answers (2026-12-03, retired models)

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

### After the registration guard (same data and labels, 2026-12-21)

EPADS and ATL are now answered from the profile only when the quoted clause names them.

| | Experience fix only | With the guard |
|---|---|---|
| "Met" verdicts | 795 | 741 |
| Wrong | 128 (16%) | 74 (10%) |
| EPADS "Met" (wrong) | 459 (81) | 414 (36) |
| ATL "Met" (wrong) | 234 (9) | 225 (0) |

No justified verdict was lost. Left: marking lines 55, turnover of a particular kind 10, a clarification notice read as a
requirement 9. The guard was designed from these errors, so check it on tenders not used here.

## `gpt-6-luna` with `EXTRACT_V5` (2026-12-21)

OpenAI retired `gpt-5-nano` and `gpt-5-mini`, so **the extraction and Q&A figures measured on them describe models that
can no longer be run**. Q&A has not been measured on `gpt-6-luna`.

28 tenders (the 9 gold ones and all with a wrong "Met" before), first reply, no fallback needed. Cost $0.15, median 29 s.

| Same 28 tenders, current code | "Met" verdicts | Wrong |
|---|---|---|
| Stored extractions (old model) | 328 | 74 (23%) |
| `gpt-6-luna` | 412 | 0 |

- 42 of the 46 requirements behind a "Met" are ATL or EPADS registration. Experience is never "Met".
- The 28 were picked for their errors. This is not an overall rate. Labels by Claude, not spot-checked.
- `scoring` and `general_experience` were never set (0 of 220 criteria). Marking lines went away because the model did not
  list them, so the two flags are unproven.
- One tender lost an ATL requirement it had before. Other missed requirements are not measured.
- Some staff qualification rows are listed as firm experience (tender 94).
- Schema-valid: 28 of 28 on the first reply (nulls dropped). With none failing in 28, the true rate could still be ~89%.

### All 76 tenders with criteria

Cost $0.37 in total, median 22 s per tender, 76 of 76 schema-valid on the first reply.

| Same 76 tenders, current code | "Met" verdicts | Wrong |
|---|---|---|
| Stored extractions (old model) | 741 | 74 (10%) |
| `gpt-6-luna` | 1,206 | 0 |

| Requirement behind "Met" | Requirements | Verdicts |
|---|---|---|
| ATL status | 62 | 558 |
| EPADS registration | 62 | 558 |
| Minimum turnover | 8 | 70 |
| Years of experience | 2 | 20 |

- 0 wrong means every "Met" was supported by its quoted clause, mostly standard registration wording. It does not mean
  every requirement was found. Labels by Claude, not spot-checked.
- Compared with the old extractions, two tenders lost a registration requirement (tender 64 EPADS, 192 ATL).
- 3,390 of 4,870 verdicts (70%) are "Needs review".
- `scoring` was never set (0 of 487 criteria) and `general_experience` twice.

### Missed "Met" verdicts (2026-12-21)

Tender texts were searched for registration and turnover clauses that did not become a "Met"-capable requirement.

| | "Met" given, all supported | "Met" missed (found) |
|---|---|---|
| EPADS registration | 558 | 72 (8 tenders) |
| ATL status | 558 | 54 (6 tenders) |
| Turnover | 70 | 0 |
| Experience | 20 | 0 |
| All | 1,206 | 126 |

So about 91% of the findable "Met" verdicts were given before the fix below. This is an upper estimate: a keyword search cannot find every
requirement. 93% of the given ones are registration checks, mostly standard wording.

**Fix (same day):** an EPADS or ATL requirement that the text states and the model left out is now added in code. On the
saved extractions this adds 8 and 6 requirements, all genuine, giving 1,332 "Met" and recovering the 126. The same kind of
search found them, so this does not show that nothing else is missed. Stored extractions are not changed.

| Gold set (9 tenders) | Field accuracy | Criteria P / R | Citations on page | Required docs |
|---|---|---|---|---|
| `gpt-6-luna`, V5 | 10 of 11 (91%) | 0.75 / 0.90 | 99% | 103 |

The one field miss is a closing date where the document itself differs from PPRA's listing. The 3 extra criteria look
real or differ only in a `years` value; the gold labels were not changed.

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
| V5, `gpt-6-luna` | 0.75 / 0.90 | 8/9 | 99% | 103 | about $0.05 | 29 s |

- Field accuracy of 100% is on the stored V2 results: 9 closing dates, 1 bid security amount, 1 pre-bid date.
- Required-document lists vary between runs: one tender gave 9, 22, 7 and 14 over four runs.

### Field accuracy on 71 tenders (2026-12-21)

| Field | Correct |
|---|---|
| Closing date | 70 of 71 |
| Pre-bid meeting date | 25 of 25 |
| Bid security amount | 11 of 11 |

- Labels (`backend/eval/gold_fields_76.json`) were read by Claude from keyword-matched passages of the tender text. Claude
  had already seen some model output, so this is not fully blind.
- Only clearly stated values are labelled. Tenders with several lots or only a percentage have no bid security label, and
  absent values are not tested, so the figure leans easy.
- My closing dates agree with PPRA's listing for 66 of 71; the other 5 are documents that differ from the listing.
- The one miss took a second, earlier date from a later page of the same document (tender 26).
- Spot-check sheet for a person: `backend/eval/results/field_spotcheck_2026-12-21.csv` (20 values).
- Scored from the saved extractions, so no model calls.

### Harder field values (2026-12-21)

Kept separate from the clear-value figure above. Rules fixed before reading the model's answers: not stated means empty;
percentage or declaration only means no amount; several lots with different amounts means no amount.

| Group | Correct |
|---|---|
| Single amount stated only in the item table | 23 of 24 |
| Several lots with different amounts, left empty | 18 of 18 |
| No single amount (percentage, zero in the table, prequalification) | 7 of 13 |
| Percentage | 1 of 1 |
| No pre-bid meeting, left empty | 51 of 51 |
| All | 100 of 107 (93%) |

- 6 of the 7 misses report `0` where the table says "0 PKR". The app hides a zero amount, so a user sees no difference.
  Counting 0 as empty would give 106 of 107; the stricter figure is the one reported.
- Empty-value cases are easy to pass. Without them the harder set has few values: 24 table amounts and 1 percentage.
- Unsettled cases are left out: amounts identical across lots, unreadable scans, documents where absence could not be
  confirmed, and missing closing dates.
- Labels (`backend/eval/gold_fields_hard.json`) by Claude from keyword-matched passages, not spot-checked.

## Question rewording (2026-12-21)

`gpt-6-luna` rewords each question in tender terms; keyword search uses the question and the rewording together
(`QA_REWRITE`, on by default). One small extra call per question, about $0.0001 and 2.5 s on average.

| Set | Page Recall@5 | Answer in passages @5 | @8 (what the app sends) |
|---|---|---|---|
| 100 questions, as asked | 0.63 | 0.57 | 0.65 |
| 100 questions, reworded | 0.87 | 0.84 | 0.90 |
| Earlier 32, as asked | 0.84 | 0.78 | 0.91 |
| Earlier 32, reworded | 0.88 | 0.88 | 0.97 |

- The method was chosen on 45 other questions (`eval/qa_pairs_practice.json`: 0.42 -> 0.84), then run once on the 100.
- Claude wrote the practice set and the prompt after seeing which of the 100 had failed. The prompt has no examples
  taken from them, but this is not a perfectly blind test.
- The rewording can differ between runs. `eval-retrieval` does not apply it.
- Answers with rewording on: see "Q&A on the 100 new questions" above.

## All three methods with rewording (2026-12-22)

Page Recall@5, same saved rewordings for every method. Hybrid gives the rewording to its keyword half only, as the app
does; "vector, reworded" embeds the question and rewording together.

| Method | 100 questions, as asked | 100, reworded | Earlier 32, as asked | 32, reworded |
|---|---|---|---|---|
| Keyword (app default) | 0.63 | 0.87 | 0.84 | 0.88 |
| Vector only | 0.66 | 0.86 | 0.78 | 0.78 |
| Hybrid | 0.62 | 0.85 | 0.88 | 0.91 |

- With rewording the three are within 2 questions of each other on the 100, so **hybrid does not beat the baselines**.
  Keyword stays the default: it needs no embeddings.

## Retrieval on 100 new questions (2026-12-21, before rewording)

`backend/eval/qa_pairs_100.json`: 22 tenders not used in earlier sets, questions mostly worded unlike the document,
written before any search was run. Gold pages are every page matching the answer pattern.

| Method | Recall@1 | Recall@5 | MRR | Answer in passages @5 | @8 |
|---|---|---|---|---|---|
| Keyword (used by the app) | 0.42 | 0.63 | 0.52 | 0.57 | 0.65 |
| Vector only | 0.39 | 0.67 | 0.51 | 0.61 | 0.70 |
| Hybrid | 0.38 | 0.62 | 0.50 | 0.55 | 0.65 |

- This replaces 0.84 as the honest retrieval figure. The earlier held-out set was smaller, on 7 tenders, and written
  after seeing the data sheet pattern the ranking change exploits.
- The three methods are within a few questions of each other: hybrid is not better than either baseline.
- If retrieval is tuned using these questions, they stop being held out.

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
| Logged | 0.79 |
| Estimated, before logging | 0.50 |
| Total of the 1.50 budget | about 1.29 |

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
