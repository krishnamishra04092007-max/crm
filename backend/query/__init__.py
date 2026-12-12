"""Query pipeline, intent detection, and SQL/CRM context loading."""
from .context import (
    SQL_TEMPLATES,
    build_projected_sql,
    match_sql_template_for_question,
    query_crm_context_for_question,
    synthesize_natural_answer,
)
from .intent import build_conversational_reply, detect_chat_intent
from .pipeline import enforce_rag_ask

__all__ = [
    "SQL_TEMPLATES",
    "build_conversational_reply",
    "build_projected_sql",
    "detect_chat_intent",
    "enforce_rag_ask",
    "match_sql_template_for_question",
    "query_crm_context_for_question",
    "synthesize_natural_answer",
]
