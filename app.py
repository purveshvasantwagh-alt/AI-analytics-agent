
import hashlib
import os
from pathlib import Path
 
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
 
from agent import run_agent, summarize
from llm_factory import create_llm
from sql_engine import DEFAULT_MAX_ATTEMPTS, create_connection, get_db_schema
 
load_dotenv(override=True)
 
# ---------------------------------------------------------------- page setup
st.set_page_config(page_title="Conversational AI Analytics Engine", layout="wide")
st.title("📊 Conversational AI Analytics Engine")
st.write("Ask questions about the sample telecom subscription data in plain English.")
 
# ------------------------------------------------------------------- API key
groq_api_key = os.getenv("GROQ_API_KEY")
if not groq_api_key and "GROQ_API_KEY" in st.secrets:
    groq_api_key = st.secrets["GROQ_API_KEY"]
 
if not groq_api_key:
    st.error("GROQ_API_KEY is missing. Please add it to your .env file or Streamlit secrets.")
    st.stop()
 
 
# Cached, so the model test call runs once per app start, not on every click.
@st.cache_resource(show_spinner="Connecting to the language model...")
def get_llm(api_key):
    return create_llm(api_key)
 
 
try:
    llm, active_model = get_llm(groq_api_key)
except Exception as exc:
    st.error(f"Could not initialize an active model from your Groq project limits. ({exc})")
    st.stop()
 
st.sidebar.success(f"Connected Model: {active_model}")
agent_mode = st.sidebar.checkbox(
    "Agent mode (plan before querying)", value=True,
    help="The model first decides whether to answer, ask for clarification, or refuse.",
)
max_attempts = st.sidebar.slider("Max SQL attempts", 1, DEFAULT_MAX_ATTEMPTS, DEFAULT_MAX_ATTEMPTS)
 
# ------------------------------------------------------------------ database
csv_path = Path(__file__).resolve().with_name("subscriptions.csv")
csv_fingerprint = hashlib.sha256(csv_path.read_bytes()).hexdigest()
 
 
@st.cache_resource
def init_db(csv_file: str, dataset_fingerprint: str):
    return create_connection(csv_file)  # also locks the database down
 
 
conn = init_db(str(csv_path), csv_fingerprint)
schema = get_db_schema(conn)
 
 
def run_sql(sql):
    """Dashboard helper: every query gets its own cursor (the connection is shared)."""
    return conn.cursor().execute(sql)
 
 
# ----------------------------------------------------------------- dashboard
st.divider()
st.header("Telecom Subscription Performance")
 
total, active, cancelled, active_monthly_charges, avg_price = run_sql("""
    SELECT
        COUNT(*),
        SUM(CASE WHEN lower(status) = 'active' THEN 1 ELSE 0 END),
        SUM(CASE WHEN lower(status) = 'cancelled' THEN 1 ELSE 0 END),
        COALESCE(SUM(CASE WHEN lower(status) = 'active'
                          THEN monthly_price ELSE 0 END), 0),
        COALESCE(AVG(monthly_price), 0)
    FROM subscriptions
""").fetchone()
 
churn_rate = (cancelled / total * 100) if total else 0
 
k1, k2, k3, k4 = st.columns(4)
k1.metric("Customers", f"{total:,}")
k2.metric("Active customers", f"{active:,}")
k3.metric("Churn rate", f"{churn_rate:.1f}%")
k4.metric("Active monthly charges", f"${active_monthly_charges:,.2f}")
 
st.caption(f"Average monthly charge per customer: ${avg_price:,.2f}")
 
plan_df = run_sql("""
    SELECT plan,
           ROUND(SUM(CASE WHEN lower(status) = 'active'
                          THEN monthly_price ELSE 0 END), 2)
               AS active_monthly_charges
    FROM subscriptions
    GROUP BY plan
    ORDER BY active_monthly_charges DESC
""").fetchdf()
 
churn_df = run_sql("""
    SELECT plan,
           COUNT(*) AS customers,
           SUM(CASE WHEN lower(status) = 'cancelled' THEN 1 ELSE 0 END)
               AS cancelled_customers,
           ROUND(
               100.0 * SUM(CASE WHEN lower(status) = 'cancelled' THEN 1 ELSE 0 END)
               / NULLIF(COUNT(*), 0),
               1
           ) AS churn_rate_pct
    FROM subscriptions
    GROUP BY plan
    ORDER BY churn_rate_pct DESC
""").fetchdf()
 
chart1, chart2 = st.columns(2)
 
with chart1:
    st.subheader("Active monthly charges by contract")
    st.bar_chart(plan_df.set_index("plan")[["active_monthly_charges"]])
 
with chart2:
    st.subheader("Churn rate by contract")
    st.bar_chart(churn_df.set_index("plan")[["churn_rate_pct"]])
 
with st.expander("View contract-level metrics"):
    st.dataframe(churn_df, use_container_width=True)
 
# ------------------------------------------------------------------ helpers
def render_chart(df, spec):
    if spec is None or spec["type"] == "table":
        st.info("This result is easiest to read as a table.")
        return
    if spec["type"] == "line":
        fig = px.line(df, x=spec["x"], y=spec["y"], markers=True, title=spec["title"])
    else:
        fig = px.bar(df, x=spec["x"], y=spec["y"], title=spec["title"])
    st.plotly_chart(fig, use_container_width=True)
 
 
def render_trace(result):
    """Show the plan and every SQL attempt, including the ones that failed."""
    plan = result.get("plan")
    with st.expander("How the answer was produced (agent trace)", expanded=False):
        if plan:
            st.markdown(f"**Plan:** `{plan['action']}` ({plan['seconds']:.1f}s)"
                        + (" — planner reply could not be read, so it defaulted to answering"
                           if plan.get("fallback") else ""))
        for step in result["trace"]:
            outcome = "✅ ran successfully" if step["error"] is None else f"❌ {step['error']}"
            st.markdown(f"**SQL attempt {step['attempt']}** — {outcome} "
                        f"(model {step['llm_s']:.1f}s, query {step['exec_s']:.2f}s)")
            if step["sql"]:
                st.code(step["sql"], language="sql")
        st.caption(f"Total time: {result['seconds']:.1f}s")
 
 
# ---------------------------------------------------------------- user input
if "user_query" not in st.session_state:
    st.session_state.user_query = ""
 
st.write("💡 **Sample Queries (click to select):**")
col1, col2, col3 = st.columns(3)
 
if col1.button("📉 Churn rate by contract"):
    st.session_state.user_query = "Show the cancellation rate by plan"
 
if col2.button("💰 Active monthly charges by contract"):
    st.session_state.user_query = "Show total active monthly charges by plan"
 
if col3.button("⏳ Churn by customer tenure"):
    st.session_state.user_query = (
        "Compare cancellation rates for customers with different tenure_months"
    )
 
user_query = st.text_input(
    "Ask a question about your data:",
    key="user_query",
    placeholder="e.g., Show total monthly price by plan",
)
 
# --------------------------------------------------------------- run + show
if st.button("Submit Query") and st.session_state.user_query:
    question = st.session_state.user_query
    with st.spinner("Planning, generating SQL and executing analytics..."):
        result = run_agent(question, schema, conn, llm,
                           use_planner=agent_mode, max_attempts=max_attempts)
 
    status = result["status"]
 
    if status == "clarify":
        st.info(f"I need a bit more detail before I can query the data: {result['message']}")
        render_trace(result)
 
    elif status == "refuse":
        st.warning(f"I can't answer that from this dataset: {result['message']}")
        render_trace(result)
 
    elif status == "failed":
        st.error("Failed to produce a working SQL query after the allowed attempts.")
        render_trace(result)
        with st.expander("Debug Details"):
            st.write("**Last error:**")
            st.code(result["error"])
            st.write("**Raw LLM output:**")
            st.code(result.get("raw", ""))
 
    else:  # ok
        df = result["df"]
        st.success(f"Query executed successfully in {result['attempts']} attempt(s)!")
        render_trace(result)
 
        with st.expander("View Generated SQL Query", expanded=False):
            st.code(result["sql"], language="sql")
 
        if df.empty:
            st.info("The query ran correctly but returned no rows.")
        else:
            res_col1, res_col2 = st.columns([1, 1])
            with res_col1:
                st.subheader("Data Table")
                st.dataframe(df, use_container_width=True)
            with res_col2:
                st.subheader("Automated Visualization")
                render_chart(df, result["chart"])
 
            st.divider()
            st.subheader("🤖 AI Executive Insights")
            with st.spinner("Generating executive insights..."):
                st.write(summarize(df, question, llm))