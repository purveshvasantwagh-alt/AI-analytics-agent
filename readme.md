# Conversational AI Analytics Engine

**Live app:** [Open the Streamlit app](https://ai-analytics-agent-ecdgbeymdrmqyxszp4lulf.streamlit.app)

A text-to-SQL analytics assistant for a fictional telecom subscription dataset. It plans whether a question is answerable, generates and validates read-only SQL, retries bounded failures, chooses a chart from the result types, and summarizes only the returned data.

## Workflow

```text
Question
   ↓
Planner ── clarify / refuse → explain and stop
   ↓ answer
Generate SQL → parse and validate → execute with row cap
                     ↑                  │
                     └── retry with prior SQL and error
                                        ↓
                              choose chart by result types
                                        ↓
                           summarize from at most 50 rows
```

The planner and retry count are bounded. The model proposes a route and SQL; Python code validates each query and decides whether it can execute. Chart selection uses rules, so it does not add another model call.

## Features

- Telecom sample dashboard with customer counts, churn, and monthly charge metrics.
- Natural language questions over the `subscriptions` table.
- Planner outcomes: answer, ask for clarification, or refuse unsupported questions.
- Generic whole-dataset counts use the documented one-row-per-record definition; grouped or filtered counts still go through the planner.
- Single statement, read-only SQL validation and a maximum of three generation attempts.
- Error feedback includes the previous SQL; empty result sets are retried with a filter hint.
- Result table, type-based chart, grounded summary, attempt trace, and stage timings.
- Failed interactions are written to a local SQLite log for debugging.
- A 40-question gold SQL evaluation suite and comparison modes for one retry, three retries, and the agent.

## Safety and privacy

- DuckDB parses generated SQL and allows exactly one `SELECT` statement. The source allowlist is the `subscriptions` table plus query-local CTEs; selected file access and dynamic SQL functions are rejected.
- DuckDB external access is disabled after the bundled CSV is loaded, and its configuration is locked before model queries run.
- Queries execute on a per-query cursor, and returned results are capped at 500 rows.
- The app sends the question, schema, generated SQL, and at most 50 result rows to the configured Groq model for its response and summary. The current demo data is fictional; do not use private datasets or enter sensitive details.
- Failed interactions store the question, status, SQL, error, latency, and model in `failed_questions.sqlite` beside the app. This local log is ignored by Git. Delete it manually when no longer needed.
- The app does not accept CSV uploads.

These controls reduce risk for this portfolio demo; they are not a guarantee for running arbitrary hostile SQL on a multi-tenant service.

## Dataset and metric definitions

The project uses IBM's [Telco Customer Churn sample dataset](https://github.com/IBM/telco-customer-churn-on-icp4d/blob/master/data/Telco-Customer-Churn.csv). Its `subscriptions.csv` has 7,043 fictional customer records and maps the original contract, monthly charge, tenure, and churn fields into `plan`, `monthly_price`, `tenure_months`, and `status`. Identifier fields are excluded from the planner's category examples.

- **Customers:** number of records.
- **Active customers:** records with `status = active`.
- **Churn rate:** cancelled records divided by all records in the requested group.
- **Active monthly charges:** sum of `monthly_price` for active records. This is a sample-based estimate, not audited revenue.
- **Average monthly price:** average `monthly_price` across the requested records.

This dataset has no signup dates or churn reasons. It cannot answer monthly signup trends, explain why a customer left, or predict future churn.

## Local setup

1. Clone or open this repository in VS Code.
2. Open the integrated terminal with **Terminal → New Terminal**.
3. Create and activate a virtual environment, then install dependencies:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env`. Set `GROQ_API_KEY` and, if needed, choose one of the model IDs listed in `llm_factory.py` as `GROQ_MODEL`. The app does not make a test request on every rerun; access is confirmed when you submit the first question.
5. Start the app:

   ```powershell
   streamlit run app.py
   ```

Keep `.env` private. Never commit a real API key.

## Evaluation

`eval_questions.json` contains 30 answerable questions with gold SQL, 5 ambiguous questions, and 5 questions the data cannot answer. Answer accuracy compares result cells with the gold SQL output, ignoring row order and column aliases. The planner's route accuracy is measured on the ambiguous and unanswerable cases.

Start with a small run to check your local configuration:

```powershell
python eval.py --mode agent --limit 5
```

Run individual comparisons, then the complete benchmark:

```powershell
python eval.py --mode pipeline-1
python eval.py --mode pipeline-3
python eval.py --mode agent
python eval.py --mode prompt
python eval.py --mode compare
```

The full compare mode makes repeated Groq requests for all 40 questions. Results are written to timestamped CSV and JSON files under `evaluation/`. Review the CSV failures and latency before updating the README results below. Evaluation values have intentionally not been filled with estimates.

The `prompt` mode compares the basic table-and-column schema against the enriched schema with column descriptions and low-cardinality category examples. Few-shot examples are not part of this scope.

| Mode | Answer accuracy | Correct clarify/refuse | Avg. SQL attempts (when run) | Median latency | p95 latency |
|---|---:|---:|---:|---:|---:|
| Pipeline, one attempt | Not measured | n/a | Not measured | Not measured | Not measured |
| Pipeline, three attempts | Not measured | n/a | Not measured | Not measured | Not measured |
| Planner agent, three attempts | Not measured | Not measured | Not measured | Not measured | Not measured |

| Prompt version (three attempts) | Answer accuracy | Avg. SQL attempts (when run) | Median latency | p95 latency |
|---|---:|---:|---:|---:|
| Basic schema | Not measured | Not measured | Not measured | Not measured |
| Descriptions and category examples | Not measured | Not measured | Not measured | Not measured |

## Failure analysis to complete after evaluation

Use the generated result CSV to group errors into planner route errors, invalid SQL, wrong filters or aggregation, empty results, and execution failures. Record a concrete prompt or policy change and compare the benchmark again before claiming an improvement.

## Engineering layout

- `app.py`: Streamlit UI, dashboard, cached model and database setup.
- `agent.py`: planner, chart selection, grounded summary, and failure logging.
- `sql_engine.py`: SQL cleanup, validation, row cap, retry trace, and timing.
- `data_store.py`: CSV loading, DuckDB restrictions, and schema context.
- `llm_factory.py`: allowed Groq model IDs and client creation.
- `eval_questions.json`, `eval.py`: gold cases and benchmark runner.

## Resume wording

After running the benchmark, replace the placeholders with measured values. A defensible starting point is: “Built a text-to-SQL analytics assistant with a bounded answer/clarify/refuse planner, read-only DuckDB validation, error-feedback retries, and a 40-question gold SQL benchmark.” Add an accuracy or latency number only after measuring it.
