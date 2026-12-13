
"""Agent layer on top of sql_engine.
 
Workflow (bounded, at most 1 planning call + max_attempts SQL attempts):
  plan  ->  answer / clarify / refuse
  query ->  generate SQL, validate, run, retry   (sql_engine.generate_sql_with_retry)
  chart ->  pick bar / line / table with plain rules (no LLM call)
  (the summary is a separate function so evaluation doesn't pay for it)
 
The model PROPOSES (plan, SQL). The code ENFORCES (validator, row cap, timeout,
attempt cap). Safety never depends on the model behaving.
"""
import json
import re
import time
 
import pandas as pd
 
from sql_engine import DEFAULT_MAX_ATTEMPTS, generate_sql_with_retry
 
VALID_ACTIONS = ("answer", "clarify", "refuse")
 
# NOTE: the "notes about the data" block is specific to the telecom sample data.
PLAN_PROMPT = """You are the planning step of a data analytics assistant.
The assistant can only answer a question by running ONE read-only SQL query on this table:
 
{schema}
 
Notes about the data: status is 'active' or 'cancelled'; plan is the contract type;
monthly_price is the monthly charge; tenure_months is how long the customer has been with the company.
The data has NO signup dates, NO reasons why customers left, NO regions, and NO future data.
 
Classify the user's question as exactly one of:
- "answer": it can be answered with a SQL query on the columns above.
- "clarify": it is too vague to turn into one query (for example "how are we doing?" or "show me the numbers").
- "refuse": it cannot be answered from this table. This includes questions that need data that is not
  there, ask WHY something happened, ask for predictions or forecasts, ask to change or delete data,
  or are unrelated to the data.
 
Respond with ONLY a JSON object and nothing else:
{{"action": "answer" or "clarify" or "refuse", "message": "<clarify: one short question to ask the user; refuse: one short sentence saying why; answer: empty string>"}}
 
User question: {question}
"""
 
 
# --------------------------------------------------------------------------
# Step 1: plan
# --------------------------------------------------------------------------
def parse_plan(raw_text):
    """Turn the model's reply into {"action", "message", "fallback"}.
 
    If the reply can't be parsed we fall back to "answer", so a flaky planner
    can never block the normal pipeline.
    """
    text = re.sub(r"<think>.*?</think>", "", raw_text or "", flags=re.DOTALL)
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(0))
            action = str(data.get("action", "")).strip().lower()
            if action in VALID_ACTIONS:
                return {"action": action, "message": str(data.get("message", "")).strip(),
                        "fallback": False}
        except (json.JSONDecodeError, AttributeError):
            pass
    return {"action": "answer", "message": "", "fallback": True}
 
 
def plan_question(question, schema_text, llm):
    started = time.perf_counter()
    try:
        raw = llm.invoke(PLAN_PROMPT.format(schema=schema_text, question=question)).content
        plan = parse_plan(raw)
    except Exception as exc:
        plan = {"action": "answer", "message": "", "fallback": True,
                "error": f"Planner call failed: {exc}"}
    plan["seconds"] = time.perf_counter() - started
    return plan
 
 
# --------------------------------------------------------------------------
# Step 3: choose a chart (plain rules, no LLM)
# --------------------------------------------------------------------------
ORDERED_HINTS = ("month", "year", "date", "week", "day", "tenure", "time")
RATE_HINTS = ("rate", "pct", "percent")
VALUE_HINTS = ("avg", "average", "total", "sum", "revenue", "charge", "price", "count", "customers")
MAX_BARS = 30
MAX_LINE_POINTS = 200
 
 
def _pick_y(columns):
    for hints in (RATE_HINTS, VALUE_HINTS):
        for col in columns:
            if any(h in col.lower() for h in hints):
                return col
    return columns[-1]
 
 
def choose_chart(df):
    """Return {"type": "bar"|"line"|"table", "x", "y", "title"}."""
    table = {"type": "table"}
    if df is None or len(df) < 2:
        return table
 
    numeric = [c for c in df.columns
               if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]
    other = [c for c in df.columns if c not in numeric]
    if not numeric:
        return table
 
    if other:
        x = other[0]
        y = _pick_y(numeric)
        ordered = (pd.api.types.is_datetime64_any_dtype(df[x])
                   or any(h in x.lower() for h in ORDERED_HINTS))
    elif len(numeric) >= 2:
        x = numeric[0]  # e.g. tenure_months on the x axis
        y = _pick_y(numeric[1:])
        ordered = any(h in x.lower() for h in ORDERED_HINTS)
        if not ordered:
            return table
    else:
        return table
 
    kind = "line" if ordered else "bar"
    limit = MAX_LINE_POINTS if kind == "line" else MAX_BARS
    if len(df) > limit:
        return table
    return {"type": kind, "x": x, "y": y, "title": f"{y} by {x}"}
 
 
# --------------------------------------------------------------------------
# Step 4: summarise (called by the app, not by run_agent)
# --------------------------------------------------------------------------
def summarize(df, question, llm, max_rows=50):
    shown = df.head(max_rows)
    note = "" if len(df) <= max_rows else f"\n(Only the first {max_rows} of {len(df)} rows are shown.)"
    prompt = (
        "Write exactly 3 short bullet points for executive leadership that interpret the data below.\n"
        "Use ONLY numbers that appear in the data. Do not guess causes or add outside facts. "
        "If the data cannot support a conclusion, say so.\n\n"
        f"Question: {question}\n\nData:\n{shown.to_string(index=False)}{note}"
    )
    return llm.invoke(prompt).content
 
 
# --------------------------------------------------------------------------
# The whole workflow
# --------------------------------------------------------------------------
def run_agent(question, schema_text, conn, llm, use_planner=True,
              max_attempts=DEFAULT_MAX_ATTEMPTS):
    """Run plan -> query/retry -> chart.
 
    status is one of: "ok", "clarify", "refuse", "failed".
    """
    started = time.perf_counter()
    plan = None
 
    if use_planner:
        plan = plan_question(question, schema_text, llm)
        if plan["action"] in ("clarify", "refuse"):
            return {"status": plan["action"], "message": plan["message"], "df": None,
                    "sql": None, "attempts": 0, "chart": None, "plan": plan,
                    "trace": [], "error": None, "seconds": time.perf_counter() - started}
 
    result = generate_sql_with_retry(question, schema_text, conn, llm, max_attempts=max_attempts)
 
    if not result["ok"]:
        return {"status": "failed", "message": result["error"], "df": None,
                "sql": result["sql"], "attempts": result["attempts"], "chart": None,
                "plan": plan, "trace": result["trace"], "error": result["error"],
                "raw": result["raw"], "seconds": time.perf_counter() - started}
 
    return {"status": "ok", "message": "", "df": result["df"], "sql": result["sql"],
            "attempts": result["attempts"], "chart": choose_chart(result["df"]),
            "plan": plan, "trace": result["trace"], "error": None,
            "seconds": time.perf_counter() - started}