# LangSmith tracing and real LLM calls

Tracing is wired into every graph run through LangGraph/LangChain run configs. The LLM path uses a LangChain chat model with `with_structured_output`. Both paths are **off by default when no key is present**; the simulation still runs fully offline.

## API keys to put in `.env`

Copy the template and edit `.env` in the project root:

```bash
cp .env.example .env
```

Add **one** LLM provider key (pick one) and the LangSmith key:

**Option A — Google Gemini (free tier)**

```bash
GOOGLE_API_KEY=your_google_ai_studio_key
LLM_PROVIDER=google_genai
LLM_MODEL=gemini-2.5-flash
```

Get a key at https://aistudio.google.com/apikey. `GEMINI_API_KEY` is also accepted as a name.

**Option B — Groq (free tier)**

```bash
GROQ_API_KEY=your_groq_key
LLM_PROVIDER=groq
LLM_MODEL=llama-3.3-70b-versatile
```

Get a key at https://console.groq.com/keys.

**Option C — OpenAI**

```bash
OPENAI_API_KEY=your_openai_key
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
```

**LangSmith tracing (required for both providers)**

```bash
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_TRACING=true
LANGSMITH_PROJECT=voice-agent
```

Create a LangSmith key at https://smith.langchain.com → Settings → API Keys.

Notes:
- If `LLM_PROVIDER` is not set, the code picks the provider whose key is present: OpenAI first, then Gemini, then Groq. Set `LLM_PROVIDER` if more than one key is in `.env`.
- `LLM_MODEL` is optional. The defaults are `gpt-4o-mini` (OpenAI), `gemini-2.5-flash` (Gemini) and `llama-3.3-70b-versatile` (Groq).
- The older names `LANGCHAIN_API_KEY`, `LANGCHAIN_TRACING_V2` and `LANGCHAIN_PROJECT` still work. `src/run_day.py` sets both the current `LANGSMITH_*` names and the legacy `LANGCHAIN_*` aliases.
- Any LLM error is printed as `[warn] ...` and falls back to the offline rules, so the run still finishes.

## Run and check

```bash
python -m src.run_day
```

Check these outputs:

1. The last terminal line shows `llm=<provider>/<model>` and `langsmith=on` (for example `llm=google_genai/gemini-2.5-flash langsmith=on`).
2. `results/traces_status.json` shows `"langsmith_enabled": true`, `"langsmith_project": "voice-agent"` and one entry per call with `run_name`, `thread_id`, `test_case` and `tags`.
3. `results/run_summary.json` shows `"extraction_engine": "langchain_google_genai"` (or `langchain_groq` / `langchain_openai`) and the matching `llm_provider` / `llm_model`.

## The two traces to check in LangSmith

Open the LangSmith project `voice-agent` (https://smith.langchain.com). Use the **Runs** search and filter by tag or run name.

| Share | Trace to open | What to verify |
|---|---|---|
| **Successful trace** | `call-V009-case-normal-hi` (tag `trace:success`) | Nodes `calling_agent` → `detail_agent` → `decision_agent`; child LLM call `extract_details` under `detail_agent`; visit confirmed and scheduled without handoff. |
| **Failed / guardrail trace** | `call-V001-case-1` (tag `trace:failure`) or `call-V004-case-4` (tag `trace:failure`) | `calling_agent` → `decision_agent` → `human_handoff`; case 1 shows wrong keys 7 and 9 saved, case 4 shows one clarification question, two `extract_details` calls and then handoff. |

Optional extra check: `call-V007-case-7` (tag `trace:failure`) shows the RAG `rag_answer` child LLM call for the exact-cost question. The FAQ answer is grounded and the case is handed to a human.

To share a trace, open it and click **Share** → create a public link. If no runs appear, check that `LANGSMITH_API_KEY` is a valid `lsv2_...` key, `LANGSMITH_TRACING=true`, and the project name matches `LANGSMITH_PROJECT`.

## What gets traced

- LangGraph node transitions (`calling_agent`, `detail_agent`, `faq_agent`, `decision_agent`, `human_handoff`)
- LangChain prompt → structured-output call in `src/llm.py` (run name `extract_details`)
- LangChain RAG answer chain in `src/knowledge_base.py` (run name `rag_answer`)
