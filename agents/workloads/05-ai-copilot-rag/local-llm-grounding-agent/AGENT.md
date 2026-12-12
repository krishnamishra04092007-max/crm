# Agent: `local-llm-grounding-agent`

- **Workload Class**: `05-ai-copilot-rag` (Local Ollama `gemma4:12b` Synthesis + Deterministic NLG Fallback)
- **Modular Environment Target**: `modules/ai-copilot/grounding/`
- **Owned Files**: [backend/rag/engine.py](../../../../backend/rag/engine.py) (`ask_gemma_llm`, `synthesize_natural_answer`), [next.config.ts](../../../../next.config.ts) (`experimental.proxyTimeout: 120000`)

## Dedicated Taskworks
1. **Direct Local `gemma4:12b` Grounding**: Query local Ollama (`CHAT_MODEL = "gemma4:12b"`, `think: false`, `keep_alive: "15m"`, `timeout: 90s`) using `trust_env = False` for loopback hosts so system `HTTP_PROXY` variables never intercept local Ollama traffic.
2. **RBAC-Grounded Prompt Assembly**: Pass only PDP-approved `nomic-embed-text:latest` vector hits, projected SQL rows, and last 6 turns (`history`) in system/user messages.
3. **Deterministic Prose Fallback**: Synthesize readable, fact-checked natural summaries (`synthesize_natural_answer`) if Ollama is stopped or unreachable.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — `httpx` Proxy Interception on `127.0.0.1:11434`**: Default `httpx.AsyncClient(trust_env=True)` routed localhost Ollama calls through system proxy env vars and returned empty bodies. *Guardrail*: Enforce `trust_env=False` for `127.0.0.1`/`localhost`/`::1` matching `copilot-rag-`.
- **Flaw 2 — Next.js Rewrite Proxy 30s Socket Timeout on 8GB `gemma4:12b` Cold Load**: Next.js default `proxyTimeout` (~30s) could drop `/api/copilot/ask` during cold GGUF loads. *Guardrail*: Configure `experimental.proxyTimeout = 120000` in `next.config.ts` and `keep_alive: "15m"`.
- **Flaw 3 — Cross-Role Data Leakage via Prompt History**: Untrusted `history` turns could attempt to override role scope. *Guardrail*: Evaluate RBAC PDP strictly on every incoming `question` independently of `history`.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SUPPLY` (local loopback / explicit `OLLAMA_URL` only; no arbitrary external SSRF)
