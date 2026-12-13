"""Show one question's gold result next to the result of the SQL the system wrote.

Usage (from the project folder):
    python compare.py <question_id> <results_csv>
Example:
    python compare.py M05 eval_results\\dev1\\a3_run1.csv
"""
import sys

import pandas as pd

from sql_engine import create_connection, execute_query

if len(sys.argv) != 3:
    sys.exit("Usage: python compare.py <question_id> <results_csv>")

qid, results_path = sys.argv[1], sys.argv[2]
questions = pd.read_csv("eval_questions.csv", dtype=str).fillna("")
runs = pd.read_csv(results_path, dtype=str).fillna("")
if qid not in set(questions["id"]) or qid not in set(runs["id"]):
    sys.exit(f"Question id {qid} not found in eval_questions.csv or in {results_path}")
q = questions[questions["id"] == qid].iloc[0]
r = runs[runs["id"] == qid].iloc[0]

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 20)
conn = create_connection("subscriptions.csv")

print(f"{qid} [{q['category']}] {q['question']}")
print(f"expected: {q['expected']} | status: {r['status']} | attempts: {r['attempts']} | "
      f"answer_ok: {r.get('answer_ok', '')} | exec_ok: {r.get('exec_ok', '')}\n")

if q["gold_sql"]:
    print("GOLD SQL:\n" + q["gold_sql"] + "\n")
    print(execute_query(conn, q["gold_sql"]).head(15).to_string(index=False))
else:
    print("(no gold SQL: this question should be declined)")

print("\nSYSTEM SQL:\n" + (r["sql"] or "(none)") + "\n")
if r["sql"]:
    try:
        print(execute_query(conn, r["sql"]).head(15).to_string(index=False))
    except Exception as exc:
        print("ERROR when running the system SQL:", exc)
if r["message"]:
    print("\nmessage:", r["message"])
