"""Labelling and evaluation tooling.

Run from the backend folder (inside the backend container, or any env with the app installed):

  python -m eval.cli seed-firms
  python -m eval.cli export-pairs --out pairs.csv          # label the `label` column with 1 / 0
  python -m eval.cli eval-relevance --labels pairs.csv
  python -m eval.cli eval-extraction --gold gold_fields.json [--rerun]
  python -m eval.cli eval-retrieval --qa qa_pairs.json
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
            p, g = {crit_key(c) for c in pred.get("criteria", [])}, {crit_key(c) for c in gold["criteria"]}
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
    """items: {question, pages: [gold pages], pages_text: [page texts]}; search(question, pages_text, k)."""
    ranks = []
    for it in items:
        gold = set(it["gold_pages"])
        results = search(it["question"], it["pages_text"], 20)
        ranks.append(next((i for i, r in enumerate(results, 1) if r["page"] in gold), None))
    return {"n": len(items), "recall@1": recall_at_k(ranks, 1), "recall@5": recall_at_k(ranks, 5),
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
    from app.services.embeddings import cosine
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
            sim = cosine(firm.embedding, t.embedding) if firm.embedding and t.embedding else None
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
        items.append({"question": q["question"], "gold_pages": pages, "pages_text": t.pages})
    rep = evaluate_retrieval(items, search)
    print(f"{rep['n']} questions ({missing} skipped): Recall@1 {rep['recall@1']:.2f}  "
          f"Recall@5 {rep['recall@5']:.2f}  MRR {rep['mrr']:.2f}   (keyword/BM25 retrieval)")
    for q in rep["misses"][:10]:
        print("  missed:", q)
    if rep["n"] < 50:
        print("  WARNING: fewer than 50 questions; treat as a smoke test.")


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
    s = sub.add_parser("eval-retrieval")
    s.add_argument("--qa", required=True)
    s.set_defaults(fn=cmd_eval_retrieval)
    s = sub.add_parser("kappa")
    s.add_argument("a")
    s.add_argument("b")
    s.set_defaults(fn=cmd_kappa)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
