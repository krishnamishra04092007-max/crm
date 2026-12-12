# Agent: `copilot-intent-router-agent`

- **Workload Class**: `05-ai-copilot-rag` (Hybrid Semantic Vector Retrieval + Selective SQL/CRM Dispatcher)
- **Owned Files**: [backend/vectorstore/sqlite_store.py](../../../../backend/vectorstore/sqlite_store.py), [backend/query/pipeline.py](../../../../backend/query/pipeline.py), [backend/query/intent.py](../../../../backend/query/intent.py), [backend/query/context.py](../../../../backend/query/context.py), [backend/policy/pep/input.py](../../../../backend/policy/pep/input.py), [backend/policy/pep/output.py](../../../../backend/policy/pep/output.py), [backend/api/copilot.py](../../../../backend/api/copilot.py), [src/frontend/components/copilot/CopilotPanel.tsx](../../../../src/frontend/components/copilot/CopilotPanel.tsx)

## Dedicated Taskworks
1. **Conversational Short-Circuiting**: Detect `greeting`, `thanks`, `farewell`, `ack`, and `help` intents cleanly (`backend/query/intent.py`) so casual chat routes through conversational synthesis (`steps=[]`, `table=null`, `hits=[]`), still gated by Output PEP.
2. **RBAC-Scoped Semantic Vector Search (`nomic-embed-text:latest`)**: Compute 768-dim query embeddings (`backend/llm/embedder.py`) and rank role-pre-filtered `rag_chunks` by cosine similarity (+ `0.08` max lexical tie-break), falling back to lexical word-boundary scoring if Ollama is offline.
3. **Authorized & Masked SQL/CRM Context Binding**: Build `SQL_TEMPLATES` strictly from PDP `sql_rules.py` columns and authorize/mask live CRM `leads`/`deals` context (`backend/query/context.py`) via `mask_email` and `mask_text_pii` before passing context to the LLM.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — `"hi"` Forced `monthly_revenue_trend`**: `detect_chat_intent` runs after PDP topic check; `match_sql_template_for_question` defaults to `None`.
- **Flaw 2 — CRM Tables Not Ingested & Stale Chunks**: CRM tables are queried live (not ingested into `rag_chunks`), and ingestion preserves existing chunks rather than deleting removed records.
- **Flaw 3 — Pattern-Based Output PEP**: `enforce_output_policy` blocks responses violating PDP columns, hits, PII regexes, or `OUTPUT_RESTRICTED_PATTERNS` and fails closed on check exceptions, though prose paraphrasing outside patterns is not semantically classified.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-AUDIT`
