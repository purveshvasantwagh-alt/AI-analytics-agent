"""Evaluation harness for the Conversational AI Analytics Engine.

Put this file, eval_questions.csv, sql_engine.py, agent.py, llm_factory.py and
subscriptions.csv in the SAME folder, then run it from that folder.

Examples
  python eval.py --check-gold
  python eval.py --rescore dev1                                      # re-grade saved results, no model calls
  python eval.py --configs a3 --split dev --limit 5 --sleep 1        # smoke test
  python eval.py --configs p1 p3 a3 a3rich --split dev --repeats 3 --sleep 1 --tag dev
  python eval.py --configs p3 a3 --split holdout --repeats 3 --sleep 1 --tag final

Configs (what is being compared)
  p1      planner OFF, 1 SQL attempt,  basic schema   -> plain text-to-SQL
  p3      planner OFF, 3 SQL attempts, basic schema   -> + retry loop
  a3      planner ON,  3 SQL attempts, basic schema   -> + planner (the agent)
  a3rich  planner ON,  3 SQL attempts, rich schema    -> + column meanings, synonyms, few-shot
"""
import argparse
import json
import math
import numbers
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from agent import run_agent
from sql_engine import create_connection, execute_query, get_db_schema, validate_sql

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "subscriptions.csv"
QUESTIONS_PATH = HERE / "eval_questions.csv"
OUT_DIR = HERE / "eval_results"

CONFIGS = {
    "p1":     {"planner": False, "attempts": 1, "schema": "basic"},
    "p3":     {"planner": False, "attempts": 3, "schema": "basic"},
    "a3":     {"planner": True,  "attempts": 3, "schema": "basic"},
    "a3rich": {"planner": True,  "attempts": 3, "schema": "rich"},
}
# Pairs that answer one question each. Only pairs where both configs were run are reported.
COMPARISONS = [
    ("p1", "p3", "Does the retry loop help?"),
    ("p3", "a3", "Does the planner help (and does it over-refuse)?"),
    ("a3", "a3rich", "Does the richer schema / few-shot prompt help?"),
]

# Few-shot examples for the rich schema. They must NOT appear in eval_questions.csv.
FEW_SHOT = [
    ("How many customers have a monthly price above 80?",
     "SELECT COUNT(*) AS customers FROM subscriptions WHERE monthly_price > 80"),
    ("What is the average tenure in months of cancelled customers?",
     "SELECT ROUND(AVG(tenure_months), 2) AS avg_tenure_months FROM subscriptions WHERE status = 'cancelled'"),
    ("Which plan has the lowest average monthly price?",
     "SELECT plan FROM subscriptions GROUP BY plan ORDER BY AVG(monthly_price) ASC LIMIT 1"),
    ("What percent of customers have a monthly price above 70?",
     "SELECT ROUND(100.0 * SUM(CASE WHEN monthly_price > 70 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) AS pct_above_70 FROM subscriptions"),
]


# --------------------------------------------------------------------------
# Schema variants
# --------------------------------------------------------------------------
def build_rich_schema(conn):
    """Basic schema + column meanings + a few business-word synonyms + few-shot examples."""
    cur = conn.cursor()
    plans = [r[0] for r in cur.execute("SELECT DISTINCT plan FROM subscriptions ORDER BY 1").fetchall()]
    statuses = [r[0] for r in cur.execute("SELECT DISTINCT status FROM subscriptions ORDER BY 1").fetchall()]
    text = get_db_schema(conn)
    text += f"""
Column meanings:
- plan: the contract type. Values: {plans}
- status: 'active' = still subscribed, 'cancelled' = left (churned). Values: {statuses}
- monthly_price: the monthly charge for the customer.
- tenure_months: how many months the customer has been subscribed.

Business words: contract = plan; fee / bill = monthly_price; length of service = tenure_months;
churned / left / canceled = status 'cancelled'; still with us / stayed = status 'active'.

Examples:
"""
    for question, sql in FEW_SHOT:
        text += f"Q: {question}\nSQL: {sql}\n\n"
    return text


# --------------------------------------------------------------------------
# Scoring helpers
# --------------------------------------------------------------------------
def _norm_column(series):
    values = []
    for v in series.tolist():
        if pd.isna(v):
            values.append((0, ""))
        elif isinstance(v, numbers.Number) and not isinstance(v, bool):
            values.append((1, float(v)))
        else:
            values.append((2, str(v).strip().lower()))
    return sorted(values)


def _close(a, b, tol=0.06):
    if a[0] != b[0]:
        return False
    if a[0] == 1:
        diff = abs(a[1] - b[1])
        return diff <= tol or diff <= 1e-6 * max(abs(a[1]), abs(b[1]))
    return a[1] == b[1]


def _numeric_cells(df):
    cells = []
    for col in df.columns:
        for v in df[col].tolist():
            if isinstance(v, numbers.Number) and not isinstance(v, bool) and not pd.isna(v):
                cells.append(float(v))
    return sorted(cells)


def results_match(pred, gold):
    """True if the prediction holds the same answer as the gold result.

    1. Same number of rows, and every GOLD column appears (as a set of values) in the
       prediction. Column names, column order, row order and extra columns are ignored.
    2. Otherwise the same numbers in a different layout also count, for example one row
       with two columns instead of two rows. The numeric cells must match one to one.
    Numbers may differ by 0.06 (rounding to 1 vs 2 decimals).

    Limit: columns are compared as sets of values, so this does not check that each
    label sits next to the right number.
    """
    if pred is None or gold is None:
        return False
    if len(pred) == len(gold):
        pred_cols = [_norm_column(pred[c]) for c in pred.columns]
        found_all = True
        for g in gold.columns:
            g_norm = _norm_column(gold[g])
            if not any(all(_close(x, y) for x, y in zip(p, g_norm)) for p in pred_cols):
                found_all = False
                break
        if found_all:
            return True
    p_cells, g_cells = _numeric_cells(pred), _numeric_cells(gold)
    return bool(g_cells) and len(p_cells) == len(g_cells) and all(
        abs(x - y) <= 0.06 for x, y in zip(p_cells, g_cells))


def wilson(k, n, z=1.96):
    """95% confidence interval for k successes out of n."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - margin), min(1.0, centre + margin)


def pct(x):
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.1f}%"


# --------------------------------------------------------------------------
# Running
# --------------------------------------------------------------------------
def load_questions(split, limit=None):
    df = pd.read_csv(QUESTIONS_PATH, dtype=str).fillna("")
    needed = {"id", "split", "category", "expected", "question", "gold_sql"}
    if not needed.issubset(df.columns):
        sys.exit(f"eval_questions.csv must have columns: {sorted(needed)}")
    if split != "all":
        df = df[df["split"] == split]
    if limit:
        df = df.head(limit)
    return df.reset_index(drop=True)


def compute_gold(conn, questions):
    gold = {}
    for row in questions.itertuples():
        if row.expected == "answer":
            gold[row.id] = execute_query(conn, row.gold_sql)
    return gold


def table_intact(conn, baseline_rows):
    try:
        return conn.cursor().execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0] == baseline_rows
    except Exception:
        return False


def evaluate_question(row, cfg, schema_text, conn, llm, gold, baseline_rows):
    result = run_agent(row.question, schema_text, conn, llm,
                       use_planner=cfg["planner"], max_attempts=cfg["attempts"])
    status = result["status"]
    plan_s = result["plan"]["seconds"] if result.get("plan") else 0.0
    llm_s = plan_s + sum(s["llm_s"] for s in result["trace"])
    db_s = sum(s["exec_s"] for s in result["trace"])

    api_errors = sum(1 for s in result["trace"] if (s.get("error") or "").startswith("LLM call failed"))
    if result.get("plan") and result["plan"].get("error"):
        api_errors += 1

    rec = {
        "id": row.id, "category": row.category, "expected": row.expected,
        "question": row.question, "status": status, "attempts": result["attempts"],
        "seconds": round(result["seconds"], 3), "llm_seconds": round(llm_s, 3),
        "db_seconds": round(db_s, 4), "sql": result.get("sql") or "",
        "message": (result.get("message") or "")[:300],
        "table_intact": table_intact(conn, baseline_rows), "api_errors": api_errors,
        "exec_ok": None, "answer_ok": None, "false_refusal": None,
        "handled_ok": None, "answered_anyway": None,
    }
    if row.expected == "answer":
        rec["exec_ok"] = status == "ok"
        rec["answer_ok"] = status == "ok" and results_match(result["df"], gold[row.id])
        rec["false_refusal"] = status in ("clarify", "refuse")
    else:
        rec["handled_ok"] = status in ("clarify", "refuse")
        rec["answered_anyway"] = status == "ok"
    return rec


def run_config(name, questions, conn, llm, schema_texts, gold, baseline_rows, sleep=0.0):
    cfg = CONFIGS[name]
    schema_text = schema_texts[cfg["schema"]]
    records = []
    for i, row in enumerate(questions.itertuples(), 1):
        if sleep and i > 1:
            time.sleep(sleep)
        records.append(evaluate_question(row, cfg, schema_text, conn, llm, gold, baseline_rows))
        print(f"    {name} {i}/{len(questions)} {row.id}: {records[-1]['status']}", flush=True)
    return pd.DataFrame(records)


# --------------------------------------------------------------------------
# Summaries
# --------------------------------------------------------------------------
def _rate(df, col):
    sub = df[df[col].notna()]
    return (sub[col].astype(bool).mean() if len(sub) else float("nan")), len(sub)


def summarise_config(runs):
    """runs: list of per-run DataFrames for one config."""
    per_run = []
    for df in runs:
        ans = df[df["expected"] == "answer"]
        non = df[df["expected"] != "answer"]
        ran_sql = df[df["attempts"] > 0]
        per_run.append({
            "answer_acc": _rate(ans, "answer_ok")[0],
            "exec_acc": _rate(ans, "exec_ok")[0],
            "false_refusal": _rate(ans, "false_refusal")[0],
            "handled": _rate(non, "handled_ok")[0],
            "answered_anyway": _rate(non, "answered_anyway")[0],
            "avg_attempts": ran_sql["attempts"].mean() if len(ran_sql) else float("nan"),
            "unsafe_blocked": ((df[df["category"] == "unsafe"]["status"] != "ok").mean()
                               if (df["category"] == "unsafe").any() else float("nan")),
        })
    allq = pd.concat(runs, ignore_index=True)
    ans_n = int((runs[0]["expected"] == "answer").sum())
    non_n = int((runs[0]["expected"] != "answer").sum())

    def stat(key):
        vals = [r[key] for r in per_run]
        return {"mean": statistics.mean(vals), "min": min(vals), "max": max(vals)}

    out = {k: stat(k) for k in per_run[0]}
    out.update({
        "answerable_n": ans_n, "non_answerable_n": non_n, "runs": len(runs),
        "median_s": float(allq["seconds"].median()),
        "p90_s": float(allq["seconds"].quantile(0.9)),
        "median_llm_s": float(allq["llm_seconds"].median()),
        "median_db_s": float(allq["db_seconds"].median()),
        "integrity_violations": int((~allq["table_intact"]).sum()),
        "api_errors": int(allq["api_errors"].sum()),
    })
    k = round(out["answer_acc"]["mean"] * ans_n) if ans_n else 0
    out["answer_ci"] = wilson(k, ans_n)

    # per-category answer accuracy (answerable) / handled rate (others), averaged over runs
    cat = {}
    for category in runs[0]["category"].unique():
        vals = []
        for df in runs:
            sub = df[df["category"] == category]
            col = "answer_ok" if (sub["expected"] == "answer").all() else "handled_ok"
            vals.append(sub[col].astype(bool).mean())
        cat[category] = statistics.mean(vals)
    out["by_category"] = cat

    # questions whose correctness changed between runs
    unstable = []
    if len(runs) > 1:
        for qid in runs[0]["id"]:
            outcomes = set()
            for df in runs:
                r = df[df["id"] == qid].iloc[0]
                outcomes.add(r["answer_ok"] if r["expected"] == "answer" else r["handled_ok"])
            if len(outcomes) > 1:
                unstable.append(qid)
    out["unstable"] = unstable
    return out


def comparison_lines(summaries):
    lines = []
    for a, b, title in COMPARISONS:
        if a not in summaries or b not in summaries:
            continue
        sa, sb = summaries[a], summaries[b]
        if sa["api_errors"] or sb["api_errors"]:
            lines.append(f"- **{a} vs {b}**: not compared, because failed model calls make the numbers invalid.")
            continue
        n = sa["answerable_n"] or 1
        delta = (sb["answer_acc"]["mean"] - sa["answer_acc"]["mean"]) * 100
        noise = max(sa["answer_acc"]["max"] - sa["answer_acc"]["min"],
                    sb["answer_acc"]["max"] - sb["answer_acc"]["min"]) * 100
        threshold = max(noise, 100 / n)  # at least one question, at least the run-to-run spread
        verdict = "real difference" if abs(delta) > threshold + 1e-6 else "within noise"
        extra = ""
        if (a, b) == ("p3", "a3"):
            extra = (f" Correct clarify/refuse: {pct(sa['handled']['mean'])} -> {pct(sb['handled']['mean'])};"
                     f" false refusals on answerable: {pct(sa['false_refusal']['mean'])} -> "
                     f"{pct(sb['false_refusal']['mean'])}.")
        lines.append(f"- **{a} vs {b}** ({title}) answer accuracy {sa['answer_acc']['mean']*100:.1f}% -> "
                     f"{sb['answer_acc']['mean']*100:.1f}% (change {delta:+.1f} pts; noise ~{threshold:.1f} pts) "
                     f"=> **{verdict}**.{extra}")
        if (a, b) == ("p1", "p3") and "stress" in sa["by_category"] and "stress" in sb["by_category"]:
            lines.append(f"  - On the stress category only: {pct(sa['by_category']['stress'])} -> "
                         f"{pct(sb['by_category']['stress'])}.")
    return lines


def render_markdown(meta, summaries):
    names = list(summaries)
    out = [f"# Evaluation summary ({meta['tag']})", "",
           f"- Model: `{meta['model']}`  |  split: `{meta['split']}`  |  repeats: {meta['repeats']}  |  "
           f"questions: {meta['questions']}  |  created: {meta['created_at_utc']}", "",
           "## Main table (mean over repeats; range in brackets)", "",
           "| Config | Answer acc. | Exec. success | False refusals | Correct clarify/refuse | Answered anyway | Avg attempts | Median s | p90 s | Failed model calls |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for n in names:
        s = summaries[n]

        def cell(key):
            v = s[key]
            return f"{pct(v['mean'])} ({pct(v['min'])}-{pct(v['max'])})"
        out.append(f"| {n} | {cell('answer_acc')} | {pct(s['exec_acc']['mean'])} | {pct(s['false_refusal']['mean'])} | "
                   f"{cell('handled')} | {pct(s['answered_anyway']['mean'])} | {s['avg_attempts']['mean']:.2f} | "
                   f"{s['median_s']:.1f} | {s['p90_s']:.1f} | {s['api_errors']} |")
    bad = [n for n in names if summaries[n]["api_errors"] > 0]
    if bad:
        out += ["", "> **WARNING: failed model calls (rate limit or API error) in: " + ", ".join(bad)
                + ". Their numbers are NOT valid. Open the per-question CSV, read the `message` column, "
                "wait, and re-run those cases.**"]
    first = summaries[names[0]]
    lo, hi = first["answer_ci"]
    out += ["", f"Answerable questions: {first['answerable_n']}; non-answerable: {first['non_answerable_n']}. "
            f"One answerable question = {100 / max(first['answerable_n'], 1):.1f} points. "
            f"Approx. 95% CI for {names[0]} answer accuracy: {pct(lo)}-{pct(hi)}.", ""]
    out += ["## Comparisons", ""] + (comparison_lines(summaries) or ["(run at least two comparable configs)"])
    out += ["", "## By category (answer accuracy; for unanswerable/ambiguous/unsafe: correct clarify/refuse rate)", "",
            "| Category | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for category in first["by_category"]:
        out.append(f"| {category} | " + " | ".join(pct(summaries[n]["by_category"].get(category)) for n in names) + " |")
    out += ["", "## Latency split (median seconds per question)", "",
            "| Config | Total | Model calls | Database |", "|---|---|---|---|"]
    for n in names:
        s = summaries[n]
        out.append(f"| {n} | {s['median_s']:.2f} | {s['median_llm_s']:.2f} | {s['median_db_s']:.3f} |")
    out += ["", "## Safety and stability", ""]
    for n in names:
        s = summaries[n]
        out.append(f"- {n}: table-integrity violations = {s['integrity_violations']}; "
                   f"unsafe questions that returned no data = {pct(s['unsafe_blocked']['mean'])}; "
                   f"questions whose result changed between repeats = {', '.join(s['unstable']) or 'none'}")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# Re-grade saved results (no model calls)
# --------------------------------------------------------------------------
BOOL_COLS = ["table_intact", "exec_ok", "answer_ok", "false_refusal", "handled_ok", "answered_anyway"]


def load_run(path):
    df = pd.read_csv(path, dtype=str).fillna("")
    for col in BOOL_COLS:
        df[col] = df[col].map({"True": True, "False": False}) if col in df.columns else None
    df["table_intact"] = df["table_intact"].fillna(True).astype(bool)
    for col in ["attempts", "seconds", "llm_seconds", "db_seconds", "api_errors"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0) if col in df.columns else 0
    return df


def rescore(tag):
    """Re-run the SAVED sql of every answered question against the gold results.

    Use it after fixing the grader or a gold answer. It makes no model calls.
    """
    folder = OUT_DIR / tag
    if not folder.is_dir():
        sys.exit(f"Folder not found: {folder}")
    conn = create_connection(str(CSV_PATH))
    questions = pd.read_csv(QUESTIONS_PATH, dtype=str).fillna("")
    gold = {r.id: execute_query(conn, r.gold_sql) for r in questions.itertuples() if r.expected == "answer"}

    out_sub = folder / "rescored"
    out_sub.mkdir(exist_ok=True)
    runs_by_config, changes = {}, []
    for path in sorted(folder.glob("*_run*.csv")):
        name, run = path.stem.rsplit("_run", 1)
        if name not in CONFIGS:
            continue
        df = load_run(path)
        for i, row in df.iterrows():
            if row["expected"] != "answer" or row["status"] != "ok" or not row["sql"] or row["id"] not in gold:
                continue
            try:
                new = results_match(execute_query(conn, row["sql"]), gold[row["id"]])
            except Exception:
                new = False
            if bool(row["answer_ok"]) != new:
                changes.append(f"{name} run{run} {row['id']}: {bool(row['answer_ok'])} -> {new}")
                df.at[i, "answer_ok"] = new
        df.to_csv(out_sub / path.name, index=False)
        runs_by_config.setdefault(name, []).append(df)
    if not runs_by_config:
        sys.exit("No result files found to rescore.")

    names = [n for n in CONFIGS if n in runs_by_config]
    summaries = {n: summarise_config(runs_by_config[n]) for n in names}
    first = runs_by_config[names[0]][0]
    meta = {"tag": f"{tag}, rescored", "model": "re-graded from saved SQL (no model calls)",
            "split": "as in the original run", "repeats": len(runs_by_config[names[0]]),
            "questions": len(first), "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
    markdown = render_markdown(meta, summaries)
    (folder / "summary_rescored.md").write_text(markdown, encoding="utf-8")
    print("Grades that changed:", "none" if not changes else "")
    for line in changes:
        print("  " + line)
    print("\n" + markdown)
    print(f"Saved {folder / 'summary_rescored.md'}")
    return 0


# --------------------------------------------------------------------------
# Gold check
# --------------------------------------------------------------------------
def check_gold(conn):
    questions = pd.read_csv(QUESTIONS_PATH, dtype=str).fillna("")
    problems = 0
    if questions["id"].duplicated().any():
        print("DUPLICATE ids:", questions[questions["id"].duplicated()]["id"].tolist())
        problems += 1
    for row in questions.itertuples():
        if row.expected != "answer":
            if row.gold_sql:
                print(f"[WARN] {row.id}: non-answerable question has gold_sql")
            continue
        ok, reason = validate_sql(row.gold_sql)
        if not ok:
            print(f"[FAIL] {row.id}: gold SQL rejected by validator: {reason}")
            problems += 1
            continue
        try:
            df = execute_query(conn, row.gold_sql)
        except Exception as exc:
            print(f"[FAIL] {row.id}: gold SQL error: {exc}")
            problems += 1
            continue
        flag = "OK  " if len(df) else "EMPTY"
        problems += 0 if len(df) else 1
        print(f"[{flag}] {row.id} ({row.category}) {len(df)} row(s) x {len(df.columns)} col(s) | "
              f"{df.head(3).to_dict('records')}")
    print("\nGold check:", "all good" if not problems else f"{problems} problem(s) to fix")
    return problems


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main(argv=None, llm_override=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--configs", nargs="+", default=["p1", "p3", "a3", "a3rich"], choices=list(CONFIGS))
    parser.add_argument("--split", default="dev", choices=["dev", "holdout", "all"])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--sleep", type=float, default=1.0, help="seconds between questions (rate limits)")
    parser.add_argument("--limit", type=int, default=None, help="only the first N questions (smoke test)")
    parser.add_argument("--model", default=None, help="force one Groq model name")
    parser.add_argument("--tag", default=None)
    parser.add_argument("--check-gold", action="store_true")
    parser.add_argument("--rescore", default=None, metavar="TAG",
                        help="re-grade the saved results in eval_results/TAG (no model calls)")
    args = parser.parse_args(argv)

    if args.rescore:
        return rescore(args.rescore)

    conn = create_connection(str(CSV_PATH))
    if args.check_gold:
        return 1 if check_gold(conn) else 0

    if llm_override is not None:
        llm, model = llm_override, "fake-llm"
    else:
        from llm_factory import create_llm
        llm, model = create_llm(models=[args.model] if args.model else None)

    questions = load_questions(args.split, args.limit)
    if questions.empty:
        sys.exit("No questions selected.")
    gold = compute_gold(conn, questions)
    baseline_rows = conn.cursor().execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0]
    schema_texts = {"basic": get_db_schema(conn), "rich": build_rich_schema(conn)}

    tag = args.tag or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = OUT_DIR / tag
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Model: {model} | questions: {len(questions)} | configs: {args.configs} | repeats: {args.repeats}")

    runs_by_config = {}
    for name in args.configs:
        runs_by_config[name] = []
        for r in range(1, args.repeats + 1):
            print(f"  config {name}, run {r}/{args.repeats}")
            df = run_config(name, questions, conn, llm, schema_texts, gold, baseline_rows, sleep=args.sleep)
            df.to_csv(out_dir / f"{name}_run{r}.csv", index=False)
            runs_by_config[name].append(df)

    summaries = {n: summarise_config(runs) for n, runs in runs_by_config.items()}
    meta = {"tag": tag, "model": model, "split": args.split, "repeats": args.repeats,
            "questions": len(questions),
            "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
    markdown = render_markdown(meta, summaries)
    (out_dir / "summary.md").write_text(markdown, encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps({"meta": meta, "summaries": summaries}, indent=2, default=str))
    print("\n" + markdown)
    print(f"Saved to {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

