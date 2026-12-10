# AIBUZZ — Project Plan & Architecture Blueprint

**Live App:** [https://aibuzz.streamlit.app/](https://aibuzz.streamlit.app/)  
**Repository:** [https://github.com/Sid20235084/AiBuzz](https://github.com/Sid20235084/AiBuzz)

---

## 1. Problem Statement

AI researchers and engineers face hundreds of new arXiv preprints every week across `cs.AI`, `cs.LG`, `cs.CL`, and `cs.CV`. Manually filtering papers, skimming full HTML manuscripts, and extracting reproducible metrics takes hours. On the other hand, pasting abstracts into a single LLM prompt often produces:
- Shallow summaries based only on abstracts rather than full paper text,
- Inconsistent formatting that breaks downstream parsing,
- Hallucinated metrics or benchmark numbers with no verification,
- Zero quality feedback loop or auditability.

---

## 2. Solution

**AIBUZZ** is an end-to-end multi-agent research newsletter system that automates discovery, parallel deep reading, structured summarization, iterative self-critique, and automated evaluation:

1. **Configurable Search:** Queries arXiv's Atom XML API by user-selected categories, keyword filter, and paper count with exponential-backoff retries.
2. **Parallel Reader + Cache:** Uses `ThreadPoolExecutor` to scrape full arXiv `/html/` pages concurrently (falling back to sanitized abstracts when `/html/` is unavailable) and caches results in SQLite by `arxiv_id`.
3. **Structured Writer ⇄ Critic Harness:** The Writer outputs a Pydantic-validated `NewsletterReport`; the Critic scores it (`1–10`) against source abstracts and sends `actionable_feedback` back to the Writer until it passes the quality gate or hits `max_iterations` (1–3).
4. **Automated Evals:** Runs a deterministic numeric faithfulness check (`check_faithfulness`) plus an LLM-as-judge rubric (`evaluate_with_judge`), persisting runs and scores in SQLite.
5. **Web UI & Exports:** Deployed on Streamlit Community Cloud with live `st.status` progress, past newsletter archive, and `.md` / `.html` / `.json` exports.

---

## 3. Build-From-Scratch Plan

| Phase | Goal | Key Deliverables |
|---|---|---|
| **Phase 1: Data Contracts & Storage** | Define strict schemas and local persistence first. | `schemas.py` (Pydantic models + MD/HTML renderers), `storage.py` (SQLite `paper_cache` & `newsletter_runs`). |
| **Phase 2: Retrieval, Scraping & Security** | Fetch arXiv papers reliably and sanitize untrusted HTML. | `tools.py` (`fetch_arxiv_papers`, retry logic, `ThreadPoolExecutor` parallel reader, prompt-injection filtering). |
| **Phase 3: Multi-Provider LLM & Agent Loop** | Support local + cloud LLMs and build the Critic rewrite loop. | `agents.py` (`LLM_PROVIDER` factory for Ollama/Gemini/Groq/OpenRouter, structured Writer & Critic chains). |
| **Phase 4: Evals & Unified Pipeline** | Prove output quality and remove CLI/UI duplication. | `evals.py` (faithfulness + judge), `pipeline.py` (single orchestrator with `on_progress` callback). |
| **Phase 5: UI, Tests & Deployment** | Ship a live, tested public web app. | `app.py` (`st.status`, controls, archive), `tests/test_aibuzz.py`, `Dockerfile`, `.github/workflows/ci.yml`. |

---

## 4. Architectural Choices, Pros, Cons & Alternatives

| Decision | Choice Made | Pros | Cons | Alternatives Considered |
|---|---|---|---|---|
| **Orchestration** | Hybrid: deterministic parallel I/O + iterative Writer/Critic LLM loop (`pipeline.py`) | Reliable (never drops URLs or ignores `paper_count`), bounded cost/latency (`max_iterations <= 3`), easy to debug. | Less autonomous than an open-ended ReAct planner. | **Single giant prompt** (hallucinates, no critique loop); **Full autonomous ReAct swarm** (slow, unpredictable, higher token cost). |
| **LLM Provider** | Env-configurable factory: `ollama \| gemini \| groq \| openrouter` (`agents.py`) | Free local dev with Ollama; zero-setup public cloud demo with Gemini/Groq; easy provider switch on rate limits. | Minor output formatting differences across models (solved via JSON fallback). | **Ollama-only** (impossible to host publicly for free); **OpenAI-only** (paid API required). |
| **Parallel Reader** | `ThreadPoolExecutor` + SQLite `arxiv_id` cache (`tools.py`, `storage.py`) | Reads all N papers concurrently instead of 1; repeat runs skip re-scraping. | Thread pool shares one process; SQLite cache is local to the instance. | **Sequential agent tool calls** (slow, caused 800-char truncation bug in v1); **`asyncio` + `httpx`** (slightly more complex with Streamlit's sync loop). |
| **Structured Output** | Pydantic `with_structured_output` + fenced-JSON fallback (`agents.py`, `schemas.py`) | Predictable UI rendering, `.json`/`.html`/`.md` exports, and clean field-level faithfulness evals. | Slightly higher prompt overhead than plain text. | **Raw Markdown + regex parsing** (brittle when smaller models alter headings). |
| **Evaluation** | Deterministic numeric grounding + 4-metric LLM-as-Judge (`evals.py`) | Catches fabricated metrics in `Results` without extra API cost, plus tracks rubric scores over iterations. | Faithfulness check focuses on numeric tokens; judge adds 1 LLM call per run. | **Manual inspection only** (cannot prove quality or catch regressions in CI). |
| **Frontend & Hosting** | Streamlit + Streamlit Community Cloud (`app.py`) | Fast Python-native UI with `st.status`, metrics, and free public hosting. | Full-script reruns on interactions; single-container scaling limits. | **FastAPI + React** (better horizontal scale, slower to build and maintain for an MVP). |
| **Persistence** | SQLite (`aibuzz.db`) | Zero external DB setup; works out of the box locally and in containers. | Ephemeral on stateless cloud restarts. | **Postgres / Supabase + Redis** (required for multi-instance production scale). |

---

## 5. Security & Scale Considerations

- **Prompt Injection Defense:** External HTML strips `<script>`, `<style>`, `<nav>`, `<footer>`, `<iframe>`, `<svg>`, and comments; `sanitize_untrusted_text()` filters injection phrases and caps text at 4,000 chars; the Writer system prompt wraps paper text in `<<<UNTRUSTED_PAPER_CONTENT_START/END>>>` delimiters.
- **XSS Prevention:** Raw scraped snippets and dynamic UI badges are escaped with `html.escape()` in `app.py`.
- **Scaling Beyond MVP (1,000+ concurrent users):** Replace in-process `ThreadPoolExecutor` + SQLite with a scheduled ingestion job (cron -> Postgres/Redis), a background task queue (Celery/RQ) for generation, and per-IP rate limiting.
