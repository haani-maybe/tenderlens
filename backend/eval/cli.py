"""Labelling and evaluation tooling.

Run from the backend folder (inside the backend container, or any env with the app installed):

  python -m eval.cli seed-firms
  python -m eval.cli export-pairs --out pairs.csv          # label the `label` column with 1 / 0
  python -m eval.cli eval-relevance --labels pairs.csv
  python -m eval.cli eval-extraction --gold gold_fields.json [--rerun]
  python -m eval.cli eval-retrieval --qa qa_pairs.json
  python -m eval.cli eval-answers --qa a.json b.json --out answers.json     # paid; then label by reading
  python -m eval.cli score-groundedness answers.json
  python -m eval.cli kappa a.csv b.csv                      # self- or two-rater agreement
"""
import argparse
import csv
import json
import random
import re
import sys
from datetime import date
from pathlib import Path

from .metrics import kappa, mrr, pick_threshold, prf, recall_at_k, sweep_threshold

THRESHOLDS = [round(0.30 + 0.025 * i, 3) for i in range(0, 25)]  # 0.30 .. 0.90
TRUE = {"1", "y", "yes", "true", "relevant"}
FALSE = {"0", "n", "no", "false", "irrelevant", "not_relevant"}


# ---------- labelling ----------
def parse_label(v: str) -> int | None:
    v = (v or "").strip().lower()
    return 1 if v in TRUE else 0 if v in FALSE else None


def snippet(t, n: int = 300) -> str:
    return re.sub(r"\s+", " ", (t.pages[0] if t.pages else ""))[:n]


def build_pairs(firms, tenders, score, per_firm: int = 30, seed: int = 7) -> list[dict]:
    """Per firm: half the best keyword matches (likely positives) and half random others (negatives
    and near misses). This oversamples positives, so precision from these labels is optimistic."""
    rng = random.Random(seed)
    rows = []
    for f in firms:
        ranked = sorted(tenders, key=lambda t: -score(t, f)["score"])
        top, rest = ranked[: per_firm // 2], ranked[per_firm // 2:]
        pick = top + rng.sample(rest, min(len(rest), per_firm - len(top)))
        rng.shuffle(pick)  # hide the ranking from the labeller
        for t in pick:
            rows.append({"firm_id": f.id, "firm": f.name, "firm_sectors": "; ".join(f.sectors or []),
                         "tender_id": t.id, "source_id": t.source_id or "", "title": t.title,
                         "agency": t.agency, "sector": t.sector, "snippet": snippet(t), "label": "", "notes": ""})
    return rows


# ---------- relevance evaluation ----------
def evaluate_relevance(rows: list[dict]) -> dict:
    """rows: {y, rule_level, sim}. Reports rules vs embeddings vs combined, plus a threshold sweep."""
    y = [r["y"] for r in rows]
    rule_strict = [r["rule_level"] == "relevant" for r in rows]
    rule_pos = [r["rule_level"] in ("relevant", "borderline") for r in rows]
    sims = [r["sim"] for r in rows]
    have_sims = sum(s is not None for s in sims)
    out = {"n": len(y), "positives": sum(y), "with_embeddings": have_sims,
           "variants": {"rules (relevant only)": prf(y, [int(x) for x in rule_strict]),
                        "rules (relevant + borderline)": prf(y, [int(x) for x in rule_pos])}}
    if have_sims:
        sweep = sweep_threshold(y, rule_pos, sims, THRESHOLDS)
        emb_only = [{**prf(y, [int(s is not None and s >= t) for s in sims]), "threshold": t} for t in THRESHOLDS]
        out["sweep"] = sweep
        out["embedding_only_sweep"] = emb_only
        out["recommended"] = pick_threshold(sweep, 0.9)
        out["recommended_embedding_only"] = pick_threshold(emb_only, 0.9)
    return out


def fmt(m: dict) -> str:
    return (f"P={m['precision']:.2f} R={m['recall']:.2f} F1={m['f1']:.2f} macroF1={m['macro_f1']:.2f} "
            f"(TP {m['tp']} FP {m['fp']} FN {m['fn']} TN {m['tn']})")


def print_relevance(rep: dict) -> None:
    print(f"\nRelevance: {rep['n']} labelled pairs, {rep['positives']} relevant, "
          f"{rep['with_embeddings']} with embeddings")
    if rep["n"] < 100 or rep["positives"] < 20:
        print("  WARNING: too few labels for stable numbers (aim for 100+ pairs, 20+ relevant). Treat as a smoke test.")
    for name, m in rep["variants"].items():
        print(f"  {name:32s} {fmt(m)}")
    if "recommended" in rep:
        rec = rep["recommended"]
        print("  combined = rules OR similarity >= threshold")
        if rec:
            print(f"  recommended SIM_BORDERLINE={rec['threshold']}  {fmt(rec)}")
        else:
            print("  no threshold reaches recall >= 0.90; keyword synonyms or embeddings need work")
        emb = rep["recommended_embedding_only"]
        print("  embeddings alone: " + (f"best t={emb['threshold']} {fmt(emb)}" if emb else "never reaches recall 0.90"))
    elif rep["with_embeddings"] == 0:
        print("  no embeddings stored; run /admin/embed-missing with a Gemini key to evaluate that stage")


# ---------- extraction evaluation ----------
SCALARS = ["title", "procuring_agency", "procurement_method", "bid_security_amount_pkr", "closing_date",
           "pre_bid_meeting_date"]


def _norm(v):
    if isinstance(v, (date,)):
        return v.isoformat()
    return v.strip().lower() if isinstance(v, str) else v


def crit_key(c: dict) -> tuple:
    return (c.get("type"), c.get("amount_pkr"), c.get("years"), c.get("count"))


def evaluate_extraction(pairs: list[tuple[dict, dict]]) -> dict:
    """pairs: (predicted, gold). Field-level exact match over fields present in gold; criteria set P/R."""
    per = {f: [0, 0] for f in [*SCALARS, "bid_security_forms"]}
    tp = fp = fn = 0
    cites = [0, 0]
    for pred, gold in pairs:
        for f in SCALARS:
            if f in gold:
                per[f][1] += 1
                per[f][0] += _norm(pred.get(f)) == _norm(gold[f])
        if "bid_security_forms" in gold:
            per["bid_security_forms"][1] += 1
            per["bid_security_forms"][0] += {_norm(x) for x in pred.get("bid_security_forms", [])} == \
                                            {_norm(x) for x in gold["bid_security_forms"]}
        if "criteria" in gold:
            p = {crit_key(c) for c in pred.get("criteria", []) if c.get("type") != "other"}  # "other" is free text, not scored
            g = {crit_key(c) for c in gold["criteria"] if c.get("type") != "other"}
            tp, fp, fn = tp + len(p & g), fp + len(p - g), fn + len(g - p)
        for c in [*pred.get("criteria", []), *pred.get("required_documents", [])]:
            cites[1] += 1
            cites[0] += bool(c.get("verified", True))
    fields = {f: {"correct": c, "total": t, "accuracy": c / t if t else None} for f, (c, t) in per.items() if t}
    scored = [v for v in fields.values()]
    overall = sum(v["correct"] for v in scored) / max(1, sum(v["total"] for v in scored))
    pr = tp / (tp + fp) if tp + fp else 0.0
    rc = tp / (tp + fn) if tp + fn else 0.0
    return {"fields": fields, "field_accuracy": overall if scored else None,
            "criteria": {"precision": pr, "recall": rc, "tp": tp, "fp": fp, "fn": fn},
            "citation_verified_rate": cites[0] / cites[1] if cites[1] else None}


# ---------- retrieval evaluation ----------
def evaluate_retrieval(items: list[dict], search) -> dict:
    """items: {question, gold_pages, pages_text: [page texts], answer?: regex}; search(question, pages_text, k).
    With `answer`, also checks that the retrieved passage from a gold page really contains it."""
    ranks, answered = [], []
    for it in items:
        gold = set(it["gold_pages"])
        results = search(it["question"], it["pages_text"], 20)
        ranks.append(next((i for i, r in enumerate(results, 1) if r["page"] in gold), None))
        if it.get("answer"):
            answered.append(next((i for i, r in enumerate(results, 1) if r["page"] in gold and
                                  re.search(it["answer"], " ".join(r["text"].split()), re.I)), None))
    return {"n": len(items), "recall@1": recall_at_k(ranks, 1), "recall@5": recall_at_k(ranks, 5),
            "answer@5": recall_at_k(answered, 5) if answered else None,
            "answer@8": recall_at_k(answered, 8) if answered else None,
            "mrr": mrr(ranks), "misses": [it["question"] for it, r in zip(items, ranks) if r is None]}


# ---------- commands (thin; need the database) ----------
def _db():
    from app.db import SessionLocal
    from app.migrate import run_migrations
    run_migrations()
    return SessionLocal()


def cmd_seed_firms(a):
    from app.models import Firm
    db = _db()
    data = json.loads((Path(__file__).parent / "synthetic_firms.json").read_text(encoding="utf-8"))
    for d in data:
        f = db.query(Firm).filter_by(name=d["name"]).first()
        if not f:
            f = Firm(**d)
            db.add(f)
    db.commit()
    for f in db.query(Firm).all():
        print(f.id, f.name, f.sectors)


def cmd_export_pairs(a):
    from app.models import Firm, Tender
    from app.services.relevance import score_tender
    db = _db()
    rows = build_pairs(db.query(Firm).all(), db.query(Tender).all(), score_tender, a.per_firm, a.seed)
    if not rows:
        sys.exit("No firms or tenders in the database. Run seed-firms and ingest some tenders first.")
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:  # BOM so Excel reads UTF-8
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} pairs to {a.out}. Fill the `label` column: 1 = this firm should see this tender, 0 = not.")


def cmd_eval_relevance(a):
    from app.models import Firm, Tender
    from app.services.embeddings import pair_similarity
    from app.services.relevance import score_tender
    db = _db()
    rows, skipped = [], 0
    with open(a.labels, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            y = parse_label(r.get("label"))
            firm, t = db.get(Firm, int(r["firm_id"])), db.get(Tender, int(r["tender_id"]))
            if y is None or not firm or not t:
                skipped += 1
                continue
            sim = pair_similarity(firm, t)
            rows.append({"y": y, "rule_level": score_tender(t, firm)["level"], "sim": sim})
    if not rows:
        sys.exit("No labelled rows found.")
    print(f"{len(rows)} labelled rows used, {skipped} skipped (blank label or missing firm/tender)")
    print_relevance(evaluate_relevance(rows))


def cmd_eval_extraction(a):
    from pydantic import ValidationError
    from app.ai.gateway import get_gateway
    from app.models import Tender
    from app.services.extraction import extract_tender
    db = _db()
    gold = json.loads(Path(a.gold).read_text(encoding="utf-8"))
    pairs, invalid, missing = [], 0, 0
    for key, g in gold.items():
        t = db.get(Tender, int(key)) if str(key).isdigit() else db.query(Tender).filter_by(source_id=key).first()
        if not t:
            missing += 1
            continue
        if a.rerun:
            try:
                pred = extract_tender(t.pages, get_gateway()).model_dump(mode="json")
            except (ValidationError, Exception):
                invalid += 1
                pred = {}
        else:
            pred = t.extraction or {}
        pairs.append((pred, g))
    rep = evaluate_extraction(pairs)
    print(f"{len(pairs)} tenders compared, {missing} not found" + (f", {invalid} invalid/failed outputs" if a.rerun else ""))
    for f, v in rep["fields"].items():
        print(f"  {f:28s} {v['correct']}/{v['total']} = {v['accuracy']:.0%}")
    print(f"  overall field accuracy       {rep['field_accuracy']:.0%}" if rep["field_accuracy"] is not None else "")
    c = rep["criteria"]
    print(f"  criteria precision {c['precision']:.2f} recall {c['recall']:.2f} (TP {c['tp']} FP {c['fp']} FN {c['fn']})")
    if rep["citation_verified_rate"] is not None:
        print(f"  citations found on cited page: {rep['citation_verified_rate']:.0%}")
    if len(pairs) < 50:
        print("  WARNING: fewer than 50 labelled tenders; treat as a smoke test.")


def cmd_usage(a):
    """Estimated model spend from the usage log (prices are list-price estimates; see app/ai/usage.py)."""
    from app.ai.usage import summary
    s = summary(_db(), a.days)
    print(f"last {s['days']} days: {s['calls']} calls ({s['failed_calls']} failed, {s['unpriced_calls']} without a known price), "
          f"estimated ${s['cost_usd']:.4f}")
    for title, key in (("by purpose", "by_purpose"), ("by model", "by_model"), ("by day", "by_day")):
        print(f"  {title}:")
        for r in s[key]:
            print(f"    {r['key']:28s} {r['calls']:5d} calls  in {r['input_tokens']:>9,}  out {r['output_tokens']:>8,}  "
                  f"${r['cost_usd']:.4f}  avg {r['avg_latency_ms']} ms")
    cap = s["spend_cap_usd"]
    print(f"  all time (logged + baseline): ${s['all_time_usd_including_baseline']:.4f}"
          + (f" of cap ${cap:.2f}, ${s['remaining_usd']:.2f} left" if cap else " (no cap set)"))


def cmd_reextract(a):
    """Re-run extraction on stored tenders and save the result (costs API calls; resumable with --skip-done)."""
    from app.ai.gateway import get_gateway
    from app.models import Tender
    from app.services.extraction import extract_tender
    db = _db()
    gw = get_gateway()
    keys = a.ids or list(json.loads(Path(a.gold).read_text(encoding="utf-8")).keys())
    for key in keys:
        t = db.get(Tender, int(key)) if str(key).isdigit() else db.query(Tender).filter_by(source_id=key).first()
        if not t or not t.pages:
            print(f"{key}: not found"); continue
        try:
            t.extraction = extract_tender(t.pages, gw).model_dump(mode="json")
            db.commit()
            print(f"{key}: ok, {len(t.extraction['criteria'])} criteria")
        except Exception as e:  # keep going; one bad tender should not stop the batch
            db.rollback(); print(f"{key}: FAILED {type(e).__name__}: {e}")


def _embedding_search(gw, mode):
    """search(question, pages, k) for "dense" or "hybrid"; chunk vectors are embedded once per document."""
    from app.services.retrieval import bm25_search, by_page, chunk_pages, dense_search, fuse
    cache: dict = {}

    def run(question, pages, k=5):
        key = id(pages)
        chunks = chunk_pages(pages)
        if key not in cache:
            vecs = []
            for i in range(0, len(chunks), 64):
                vecs += gw.embed([c["text"] for c in chunks[i:i + 64]], "document")
            cache[key] = vecs
        qv = gw.embed([question], "query")[0]
        dense = dense_search(qv, chunks, cache[key], 40)
        if mode == "dense":
            return by_page(dense, chunks, k)
        from app.services.retrieval import BM25_WEIGHT
        fused = fuse([bm25_search(question, chunks, 20), dense[:20]], 40, weights=[BM25_WEIGHT, 1.0])
        return by_page(fused, chunks, k)
    return run


def cmd_eval_retrieval(a):
    from app.models import Tender
    from app.services.retrieval import search
    db = _db()
    items, missing = [], 0
    for q in json.loads(Path(a.qa).read_text(encoding="utf-8")):
        t = db.get(Tender, int(q["tender"]))
        if not t:
            missing += 1
            continue
        pages = q["page"] if isinstance(q["page"], list) else [q["page"]]
        items.append({"question": q["question"], "gold_pages": pages, "pages_text": t.pages, "answer": q.get("answer")})
    modes = ["bm25", "dense", "hybrid"] if a.mode == "all" else [a.mode]
    if modes != ["bm25"]:
        from app.ai.gateway import get_gateway
        gw = get_gateway()
        if not gw.embed_model_id:
            sys.exit("dense/hybrid need an embedding model: set OPENAI_API_KEY or GEMINI_API_KEY")
    rep = None
    for mode in modes:
        fn = search if mode == "bm25" else _embedding_search(gw, mode)
        rep = evaluate_retrieval(items, fn)
        print(f"{mode:7} {rep['n']} questions ({missing} skipped): Recall@1 {rep['recall@1']:.2f}  "
              f"Recall@5 {rep['recall@5']:.2f}  MRR {rep['mrr']:.2f}"
              + (f"  answer in passage @5 {rep['answer@5']:.2f} @8 {rep['answer@8']:.2f}" if rep["answer@5"] is not None else ""))
        for q in rep["misses"][:10]:
            print("  missed:", q)
    if rep["n"] < 50:
        print("  WARNING: fewer than 50 questions; treat as a smoke test.")


def cmd_eval_answers(a):
    from app.ai.gateway import get_gateway
    from app.ai.usage import total_spend_usd, usage_ref
    from app.models import Tender
    from eval.groundedness import answer_one, item_id
    db, gw = _db(), get_gateway()
    questions = [q for path in a.qa for q in json.loads(Path(path).read_text(encoding="utf-8"))]
    out = Path(a.out)
    items = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
    done = {i["id"] for i in items}
    todo = [q for q in questions if item_id(q) not in done][: a.limit or None]
    print(f"{len(todo)} questions to answer with {type(gw).__name__} ({len(done)} already in {out})")
    start, failed = total_spend_usd(), 0
    for q in todo:
        t = db.get(Tender, int(q["tender"]))
        if not t:
            print("  no such tender:", item_id(q))
            continue
        if total_spend_usd() - start >= a.max_usd:
            print(f"Stopped: this run reached ${a.max_usd:.2f}.")
            break
        try:
            with usage_ref("eval-answers"):
                items.append(answer_one(q, t.pages, gw))
            failed = 0
        except Exception as e:  # not stored, so a later run retries it
            print("  failed:", item_id(q), type(e).__name__)
            failed += 1
            if failed >= 3:
                print("Stopped after 3 failures in a row.")
                break
            continue
        out.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(items)} answers in {out}; estimated cost of this run ${total_spend_usd() - start:.4f}")


def cmd_score_groundedness(a):
    from eval.groundedness import score_groundedness
    try:
        rep = score_groundedness(json.loads(Path(a.answers).read_text(encoding="utf-8")))
    except ValueError as e:
        sys.exit(str(e))
    for key, v in rep.items():
        print(f"  {key:26} {v:.2f}" if isinstance(v, float) else f"  {key:26} {v}")
    if rep["questions"] < 100:
        print("  WARNING: fewer than 100 questions; treat as a smoke test.")


def cmd_kappa(a):
    def load(p):
        with open(p, newline="", encoding="utf-8-sig") as f:
            return {(r["firm_id"], r["tender_id"]): parse_label(r.get("label")) for r in csv.DictReader(f)}
    x, y = load(a.a), load(a.b)
    keys = [k for k in x if k in y and x[k] is not None and y[k] is not None]
    if not keys:
        sys.exit("No pairs labelled in both files.")
    k = kappa([x[i] for i in keys], [y[i] for i in keys])
    agree = sum(x[i] == y[i] for i in keys) / len(keys)
    print(f"{len(keys)} pairs labelled twice: agreement {agree:.0%}, Cohen's kappa {k:.2f}")




# ---------- fine-tuning data (T3 option e) ----------
def build_train_pairs(firms, tenders, test_tender_ids: set, prompt_fn, val_frac: float = 0.1, seed: int = 7) -> list[dict]:
    """Every firm x tender pair for tenders NOT in the test set. The train/validation split is by tender, so
    the same tender never appears on both sides (otherwise validation loss would be flattering)."""
    rng = random.Random(seed)
    pool = sorted((t for t in tenders if t.id not in test_tender_ids), key=lambda t: t.id)
    val_ids = {t.id for t in rng.sample(pool, round(len(pool) * val_frac))}
    return [{"firm_id": f.id, "tender_id": t.id, "split": "val" if t.id in val_ids else "train",
             "prompt": prompt_fn(f, t), "label": None}
            for t in pool for f in firms]


def to_sft(row: dict) -> dict:
    """Chat-format training example; the target is exactly what the prompt asks the model to return."""
    return {"messages": [{"role": "user", "content": row["prompt"]},
                         {"role": "assistant", "content": json.dumps({"relevant": bool(row["label"])})}]}


def read_jsonl(path) -> list[dict]:
    p = Path(path)
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()] if p.exists() else []


def write_jsonl(path, rows) -> None:
    Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _test_tender_ids(labels_csv: str) -> set:
    with open(labels_csv, newline="", encoding="utf-8-sig") as f:
        return {int(r["tender_id"]) for r in csv.DictReader(f)}


def cmd_export_train_pairs(a):
    from app.models import Firm, Tender
    from app.services.relevance_llm import relevance_prompt
    db = _db()
    test_ids = _test_tender_ids(a.test_labels)
    rows = build_train_pairs(db.query(Firm).order_by(Firm.id).all(), db.query(Tender).all(), test_ids,
                             relevance_prompt, a.val_frac, a.seed)
    if not rows:
        sys.exit("No training pairs: need firms and tenders outside the test set.")
    write_jsonl(a.out, rows)
    n_t = len({r["tender_id"] for r in rows})
    print(f"Wrote {len(rows)} pairs over {n_t} tenders ({len(test_ids)} test tenders excluded) to {a.out}.")
    if len(rows) < 2000:
        print("  Note: the proposal plans ~2,000 pairs. Ingest more tenders (node n8n/ingest_batch.js) and re-run.")


def cmd_silver_label(a):
    """Label pairs with a strong model. Resumable: pairs already in --out are kept and skipped."""
    from app.ai.gateway import get_relevance_backend
    from app.config import settings
    from app.services.relevance_llm import parse_relevance
    gw = get_relevance_backend(a.backend)
    if a.backend == "ollama" and not a.model:
        sys.exit("--model is required with --backend ollama, e.g. --model qwen2.5:7b")
    model = a.model or (settings.openai_reason_model if a.backend == "openai" else settings.gemini_reason_model)
    done = {(r["firm_id"], r["tender_id"]): r for r in read_jsonl(a.out) if r.get("label") is not None}
    out, failed = list(done.values()), 0
    todo = [r for r in read_jsonl(a.inp) if (r["firm_id"], r["tender_id"]) not in done]
    if a.limit:
        todo = todo[: a.limit]
    for i, r in enumerate(todo, 1):
        try:
            out.append({**r, "label": parse_relevance(gw.classify_relevance(r["prompt"], model)), "labeller": model})
        except Exception as e:  # unusable answers are skipped, never guessed
            failed += 1
            print(f"  skipped firm {r['firm_id']} tender {r['tender_id']}: {e}", file=sys.stderr)
        if i % 50 == 0:
            write_jsonl(a.out, out)
            print(f"  {i}/{len(todo)}")
    write_jsonl(a.out, out)
    print(f"{len(out)} labelled in {a.out} ({failed} failed this run, {len(done)} were already done).")


def cmd_silver_check(a):
    """Random sample of silver labels to verify by hand; fill `human_label`, then run silver-accuracy."""
    rows = [r for r in read_jsonl(a.inp) if r.get("label") is not None]
    sample = random.Random(a.seed).sample(rows, min(a.n, len(rows)))
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["firm_id", "tender_id", "prompt", "silver_label", "human_label"])
        for r in sample:
            w.writerow([r["firm_id"], r["tender_id"], r["prompt"], int(r["label"]), ""])
    print(f"Wrote {len(sample)} pairs to {a.out}. Fill human_label (1/0), then: silver-accuracy --check {a.out}")


def cmd_silver_accuracy(a):
    with open(a.check, newline="", encoding="utf-8-sig") as f:
        rows = [(int(r["silver_label"]), parse_label(r["human_label"])) for r in csv.DictReader(f)]
    rows = [(s, h) for s, h in rows if h is not None]
    if not rows:
        sys.exit("No human_label values filled in.")
    m = prf([h for _, h in rows], [s for s, _ in rows])
    print(f"{len(rows)} checked: silver labels agree with you {sum(s == h for s, h in rows) / len(rows):.0%}; "
          f"as predictor of your label: {fmt(m)}")


def cmd_build_sft(a):
    """Write train/val chat files for the fine-tune. Refuses if any training tender is in the test set."""
    rows = [r for r in read_jsonl(a.inp) if r.get("label") is not None]
    overlap = {r["tender_id"] for r in rows} & _test_tender_ids(a.test_labels)
    if overlap:
        sys.exit(f"Refusing: {len(overlap)} training tenders are also in the test set, e.g. {sorted(overlap)[:5]}")
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val"):
        part = [to_sft(r) for r in rows if r["split"] == split]
        write_jsonl(out / f"{split}.jsonl", part)
        pos = sum(json.loads(p["messages"][1]["content"])["relevant"] for p in part)
        print(f"{split}: {len(part)} examples, {pos} relevant ({pos / max(len(part), 1):.0%})")


def cmd_eval_classifier(a):
    """Score a relevance LLM (gemini flash-lite, Qwen few-shot via ollama, or the fine-tune) on hand labels."""
    from app.ai.gateway import get_relevance_backend
    from app.models import Firm, Tender
    from app.services.relevance_llm import parse_relevance, relevance_prompt
    gw, db = get_relevance_backend(a.backend), _db()
    y, pred, failed = [], [], 0
    with open(a.labels, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            lab = parse_label(r.get("label"))
            firm, t = db.get(Firm, int(r["firm_id"])), db.get(Tender, int(r["tender_id"]))
            if lab is None or not firm or not t:
                continue
            try:
                p = parse_relevance(gw.classify_relevance(relevance_prompt(firm, t), a.model))
            except Exception:
                failed += 1
                p = False  # an unusable answer counts as a miss, which is the honest worst case for recall
            y.append(lab)
            pred.append(int(p))
    if not y:
        sys.exit("No labelled rows found.")
    m = prf(y, pred)
    print(f"{a.backend} {a.model or '(default model)'}: {len(y)} pairs, {failed} unusable answers")
    print("  " + fmt(m))
    print("  meets recall >= 0.90" if m["recall"] >= 0.9 else "  below the 0.90 recall target")


def main(argv=None):
    p = argparse.ArgumentParser(prog="eval")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed-firms").set_defaults(fn=cmd_seed_firms)
    s = sub.add_parser("export-pairs")
    s.add_argument("--out", default="pairs.csv")
    s.add_argument("--per-firm", type=int, default=30)
    s.add_argument("--seed", type=int, default=7)
    s.set_defaults(fn=cmd_export_pairs)
    s = sub.add_parser("eval-relevance")
    s.add_argument("--labels", required=True)
    s.set_defaults(fn=cmd_eval_relevance)
    s = sub.add_parser("eval-extraction")
    s.add_argument("--gold", required=True)
    s.add_argument("--rerun", action="store_true", help="call the model again instead of using stored extractions")
    s.set_defaults(fn=cmd_eval_extraction)
    s = sub.add_parser("usage", help="estimated model spend from the usage log")
    s.add_argument("--days", type=int, default=30)
    s.set_defaults(fn=cmd_usage)
    s = sub.add_parser("reextract", help="re-run extraction on stored tenders and save (costs API calls)")
    s.add_argument("--gold", help="re-extract every tender in this gold file")
    s.add_argument("--ids", nargs="*", help="tender ids or PPRA numbers")
    s.set_defaults(fn=cmd_reextract)
    s = sub.add_parser("eval-retrieval")
    s.add_argument("--mode", choices=["bm25", "dense", "hybrid", "all"], default="bm25",
                   help="all = compare the three (dense/hybrid embed the document chunks; small API cost)")
    s.add_argument("--qa", required=True)
    s.set_defaults(fn=cmd_eval_retrieval)
    s = sub.add_parser("eval-answers", help="answer test questions with the configured model (costs API calls); resumable")
    s.add_argument("--qa", nargs="+", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--limit", type=int, default=0)
    s.add_argument("--max-usd", type=float, default=0.30, help="stop once this run's estimated cost reaches this")
    s.set_defaults(fn=cmd_eval_answers)
    s = sub.add_parser("score-groundedness", help="score a hand-labelled answers file")
    s.add_argument("answers")
    s.set_defaults(fn=cmd_score_groundedness)
    s = sub.add_parser("export-train-pairs", help="all firm-tender pairs outside the test set, split by tender")
    s.add_argument("--test-labels", required=True, help="the hand-labelled test CSV; its tenders are excluded")
    s.add_argument("--out", default="train_pairs.jsonl")
    s.add_argument("--val-frac", type=float, default=0.1)
    s.add_argument("--seed", type=int, default=7)
    s.set_defaults(fn=cmd_export_train_pairs)
    s = sub.add_parser("silver-label", help="label training pairs with gemini (needs GEMINI_API_KEY); resumable")
    s.add_argument("--in", dest="inp", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--backend", choices=["gemini", "openai", "ollama"], default="gemini")
    s.add_argument("--model", default="", help="gemini default: GEMINI_REASON_MODEL; required for ollama (e.g. qwen2.5:7b)")
    s.add_argument("--limit", type=int, default=0)
    s.set_defaults(fn=cmd_silver_label)
    s = sub.add_parser("silver-check", help="sample silver labels to verify by hand")
    s.add_argument("--in", dest="inp", required=True)
    s.add_argument("--out", default="silver_check.csv")
    s.add_argument("--n", type=int, default=300)
    s.add_argument("--seed", type=int, default=7)
    s.set_defaults(fn=cmd_silver_check)
    s = sub.add_parser("silver-accuracy")
    s.add_argument("--check", required=True)
    s.set_defaults(fn=cmd_silver_accuracy)
    s = sub.add_parser("build-sft", help="write train.jsonl / val.jsonl chat files for the QLoRA fine-tune")
    s.add_argument("--in", dest="inp", required=True)
    s.add_argument("--test-labels", required=True)
    s.add_argument("--out-dir", default="sft")
    s.set_defaults(fn=cmd_build_sft)
    s = sub.add_parser("eval-classifier", help="score an LLM relevance classifier on the hand-labelled CSV")
    s.add_argument("--labels", required=True)
    s.add_argument("--backend", choices=["gemini", "openai", "ollama"], required=True)
    s.add_argument("--model", default=None)
    s.set_defaults(fn=cmd_eval_classifier)
    s = sub.add_parser("kappa")
    s.add_argument("a")
    s.add_argument("b")
    s.set_defaults(fn=cmd_kappa)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
