"""Builds the Groq LLM. Shared by app.py and eval.py (no Streamlit code here)."""
import os

from dotenv import load_dotenv

# Same candidate list as your original app.py. Check each name exists in your Groq account.
CANDIDATE_MODELS = [
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
]


def create_llm(api_key=None, models=None):
    """Return (llm, model_name) for the first model that answers a test call."""
    from langchain_groq import ChatGroq  # imported here so tests don't need it

    load_dotenv(override=True)
    api_key = api_key or os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is missing. Add it to .env or Streamlit secrets.")

    last_error = None
    for name in (models or CANDIDATE_MODELS):
        try:
            llm = ChatGroq(model=name, temperature=0, groq_api_key=api_key)
            llm.invoke("test")
            return llm, name
        except Exception as exc:
            last_error = exc
            continue
    raise RuntimeError(f"Could not initialise any Groq model. Last error: {last_error}")