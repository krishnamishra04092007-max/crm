# Agent: `copilot-intent-router-agent`

- **Workload Class**: `05-ai-copilot-rag` (Hybrid Semantic Vector Retrieval + Selective SQL/CRM Dispatcher)
- **Modular Environment Target**: `modules/ai-copilot/router/`
- **Owned Files**: [backend/rag/vector_store.py](../../../../backend/rag/vector_store.py), [backend/rag/engine.py](../../../../backend/rag/engine.py), [backend/main.py](../../../../backend/main.py) (`/api/copilot/ask`, `/api/rag/search`, `/api/rag/reindex`), [src/frontend/components/copilot/CopilotPanel.tsx](../../../../src/frontend/components/copilot/CopilotPanel.tsx)

## Dedicated Taskworks
1. **Conversational Short-Circuiting**: Detect `greeting`, `thanks`, `farewell`, `ack`, and `help` intents cleanly so casual chat (`"hi"`, `"how are you?"`) passes to `gemma4:12b` in conversational mode (`steps=[]`, `table=null`, `hits=[]`) without forcing SQL tables or random chunks.
2. **RBAC-Scoped Semantic Vector Search (`nomic-embed-text:latest`)**: Compute 768-dim query embeddings via local Ollama (`nomic-embed-text:latest`) and rank RBAC-permitted `rag_chunks` by cosine similarity (+ `0.08` max lexical SKU tie-break), falling back to lexical word-boundary scoring only if Ollama is offline.
3. **Selective Table & CRM Binding**: Attach `SQL_TEMPLATES` tables or live CRM tables (`crm_deals`, `crm_leads`) strictly when entity/metric keywords match.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — `"hi"` Forced `monthly_revenue_trend` + Random Product Dump**: Root cause was `autoQueryId = "monthly_revenue_trend"` default and `text.includes("hi")` matching `"machine"`. *Guardrail*: `detectChatIntent` runs first (after RBAC PDP check), `autoQueryId` defaults to `null`, and `scoreRagChunk` enforces word boundaries.
- **Flaw 2 — Literal Markdown Asterisks in UI**: `CopilotPanel.tsx` rendered raw `**intern**` and `` `query_id` `` strings. *Guardrail*: Use `renderFormattedText` inline parser for bold and code spans.
- **Flaw 3 — Missing CRM Pipeline Visibility in Copilot**: Copilot previously ignored open/rotting deals and leads when queried directly. *Guardrail*: `queryCrmContextForQuestion` queries live `deals`/`leads` with role-aware email masking.

## Base-1 Security Controls Enforced
- `B1-RBAC` (PDP evaluated before intent routing so `"hi, show customer emails"` still triggers `DENY`), `B1-PII`, `B1-AUDIT`
