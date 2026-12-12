# Agent: `local-llm-grounding-agent`

- **Workload Class**: `05-ai-copilot-rag` (Local Ollama `gemma4:12b` Synthesis + Fallback + Output PEP)
- **Owned Files**: [backend/llm/chat_client.py](../../../../backend/llm/chat_client.py), [backend/llm/embedder.py](../../../../backend/llm/embedder.py), [backend/query/context.py](../../../../backend/query/context.py) (`synthesize_natural_answer`), [backend/policy/pep/output.py](../../../../backend/policy/pep/output.py), [next.config.ts](../../../../next.config.ts) (`experimental.proxyTimeout: 120000`)

## Dedicated Taskworks
1. **Direct Local `gemma4:12b` Grounding**: Query local Ollama (`CHAT_MODEL = "gemma4:12b"`, `think: false`, `keep_alive: "15m"`, `timeout: 90s`) using `trust_env = False` for loopback hosts so system `HTTP_PROXY` variables never intercept local Ollama traffic.
2. **RBAC-Grounded Prompt Assembly**: Pass only PDP-approved `nomic-embed-text:latest` vector hits, PDP-projected SQL rows, role-masked CRM context, and last 6 history turns into `ask_gemma_llm`.
3. **Fail-Closed Output PEP Across All Paths**: Every response from `/api/copilot/ask`, `/api/copilot/sql`, and `/api/rag/search` (including conversational replies, `synthesize_natural_answer` fallbacks, and offline answers) passes through `enforce_output_policy` before returning to callers.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — `httpx` Proxy Interception on `127.0.0.1:11434`**: Enforce `trust_env=False` for `127.0.0.1`/`localhost`/`::1` in `backend/llm/embedder.py` and `backend/llm/chat_client.py`.
- **Flaw 2 — Next.js Rewrite Proxy 30s Socket Timeout on Cold Load**: Keep `experimental.proxyTimeout = 120000` in `next.config.ts`.
- **Flaw 3 — Pattern-Based Output PEP Limit**: `evaluate_rag_output` prevents schema/column/hit leaks, email/phone PII leaks, and restricted keyword leaks, and fails closed if the check itself raises, but is regex/pattern-based rather than semantic.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SUPPLY`
