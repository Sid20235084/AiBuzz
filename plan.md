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
3. **Structured Writer ⇄ Faithfulness + Critic Harness:** The Writer outputs a Pydantic-validated `NewsletterReport`; `check_faithfulness()` checks numeric grounding in each iteration, and the Critic scores the draft (`1–10`) before sending `actionable_feedback` and any `ungrounded_claims` back to the Writer until it passes both gates or hits `max_iterations` (1–3).
4. **Final Judge Eval & Persistence:** Runs an LLM-as-judge rubric (`evaluate_with_judge`) on the final draft and persists runs, revision scores, and eval metrics in SQLite.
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
| **Evaluation** | Per-iteration deterministic numeric grounding + final 4-metric LLM-as-Judge (`evals.py`, `pipeline.py`) | Catches fabricated metrics in `Results` inside the rewrite loop without extra API cost; tracks Critic + faithfulness scores per iteration and runs a 4-dimension judge rubric on the final draft. | Faithfulness check focuses on numeric tokens; judge runs once after the loop (adding 1 LLM call per run). | **Manual inspection only** (cannot prove quality or catch regressions in CI). |
| **Frontend & Hosting** | Streamlit + Streamlit Community Cloud (`app.py`) | Fast Python-native UI with `st.status`, metrics, and free public hosting. | Full-script reruns on interactions; single-container scaling limits. | **FastAPI + React** (better horizontal scale, slower to build and maintain for an MVP). |
| **Persistence** | SQLite (`aibuzz.db`) | Zero external DB setup; works out of the box locally and in containers. | Ephemeral on stateless cloud restarts. | **Postgres / Supabase + Redis** (required for multi-instance production scale). |

---

## 5. Security & Scale Considerations

- **Prompt Injection Defense:** External HTML strips `<script>`, `<style>`, `<nav>`, `<footer>`, `<header>`, `<noscript>`, `<iframe>`, `<svg>`, and comments; `sanitize_untrusted_text()` filters injection phrases and delimiter spoofing (`<<<...>>>`, `UNTRUSTED_PAPER_CONTENT_START/END`) and caps text at 4,000 chars; prompts wrap all external paper metadata and text inside `<<<UNTRUSTED_PAPER_CONTENT_START/END>>>` delimiters.
- **UI HTML Escaping:** Custom HTML blocks in `app.py` (`render_step_card`, provider badge) escape dynamic text with `html.escape()`, while paper source headings and the newsletter itself render via standard `st.markdown()` (`unsafe_allow_html=False`).
- **Scaling Beyond MVP (1,000+ concurrent users):** Replace in-process `ThreadPoolExecutor` + SQLite with a scheduled ingestion job (cron -> Postgres/Redis), a background task queue (Celery/RQ) for generation, and per-IP rate limiting.

---

## 6. Known Shortcomings, Fixes Applied & Outcomes

The following shortcomings were identified during consistency auditing, resolved in code, and verified below:

1. **Cache-Hit Telemetry Counter (`pipeline.py` vs. `tools.py`)**
   - **Shortcoming:** `run_research_pipeline()` in `pipeline.py` computed `cache_hits` by checking `p.content_source == "cache"`, whereas `scrape_paper_content()` in `tools.py` restored `cached.get("content_source", "cache")` from SQLite (which stores `"html"`, `"abstract"`, or `"abstract_page"`). As a result, `cache_hits` always reported `0` on cache hits, and `"abstract_page"` was grouped under abstract fallback.
   - **Fix Applied:** Added `from_cache: bool = False` to `PaperMetadata` in `schemas.py`, updated `scrape_paper_content()` in `tools.py` to set `from_cache=True` while preserving `content_source`, updated `pipeline.py` to count `p.from_cache` separately from fresh HTML and fallback counts, and surfaced `· cached` in `app.py`'s source expander.
   - **Outcome:** Resolved. Verified by `test_parallel_reader_sets_from_cache_and_preserves_content_source` (confirms zero extra HTTP calls on repeat runs with `from_cache=True` and preserved `content_source`) and `test_provider_failover_and_cache_progress_reporting` (confirms `"1 cached"` in `reader` progress events).

2. **Programmatic Metadata Preservation in Writer Output (`agents.py`, `pipeline.py`)**
   - **Shortcoming:** `WRITER_PROMPT` instructed the Writer to preserve each paper's `arxiv_id`, `title`, `authors`, `html_link`, and `pdf_link`, but `generate_newsletter()` / `pipeline.py` did not enforce or re-attach those fields in Python after LLM generation.
   - **Fix Applied:** Added `preserve_paper_metadata()` in `agents.py` and invoked it at the end of `generate_newsletter()` to match each `PaperSummary` back to its source `PaperMetadata` (by `arxiv_id`, normalized `title`, or index) and overwrite immutable metadata fields deterministically.
   - **Outcome:** Resolved. Verified by `test_preserve_paper_metadata_enforces_source_fields` (confirms altered `title`, `authors`, `html_link`, and `pdf_link` are restored to exact `PaperMetadata` values).

3. **Abstract-Only Context in Critic & Judge Prompts (`agents.py`, `evals.py`, `tools.py`)**
   - **Shortcoming:** `critique_newsletter()` and `evaluate_with_judge()` previously received only titles and truncated abstracts (`600` and `500` chars), whereas `check_faithfulness()` verified against `abstract + scraped_content`.
   - **Fix Applied:** Extended `format_source_summaries_for_prompt()` in `tools.py` with `scraped_chars` (`1200` for `critique_newsletter()` in `agents.py`, `1000` for `evaluate_with_judge()` in `evals.py`), appending sanitized `Scraped Excerpt:` content inside `<<<UNTRUSTED_PAPER_CONTENT_START/END>>>` whenever `scraped_content != abstract`, and updated Critic/Judge prompt labels to `Source Abstracts & Excerpts`.
   - **Outcome:** Resolved. Verified by `test_format_source_summaries_includes_scraped_excerpt_inside_delimiters` (confirms `Scraped Excerpt:` appears strictly inside the untrusted-content delimiters).

4. **Untrusted-Data Delimiters in Legacy `@tool` Wrappers (`tools.py`)**
   - **Shortcoming:** Compatibility `@tool` helpers `scrape_url()` and `fetch_latest_ai_papers()` sanitized text but did not wrap returned payloads inside `<<<UNTRUSTED_PAPER_CONTENT_START/END>>>` delimiters.
   - **Fix Applied:** Updated `scrape_url()` and `fetch_latest_ai_papers()` in `tools.py` to sanitize external fields and wrap returned content in `<<<UNTRUSTED_PAPER_CONTENT_START>>> ... <<<UNTRUSTED_PAPER_CONTENT_END>>>`.
   - **Outcome:** Resolved. Verified by `test_legacy_tools_wrap_output_in_untrusted_delimiters` (confirms both tools strip injection strings and emit both delimiter markers).

5. **Double-Escaping in Streamlit Source Expander (`app.py`)**
   - **Shortcoming:** The source papers expander in `app.py` passed `html.escape()` output into a standard `st.markdown(...)` call (`unsafe_allow_html=False`), causing titles with `&` or `<` to display literal entities like `&amp;`.
   - **Fix Applied:** Removed `html.escape()` from that standard `st.markdown()` call in `app.py` (while keeping `html.escape()` in all `unsafe_allow_html=True` custom HTML blocks) and updated `plan.md` / `README.md` to reflect this split.
   - **Outcome:** Resolved in `app.py` (verified via `ast.parse` syntax check and code inspection; Streamlit UI rendering was not executed headless here).

6. **Multi-Provider Failover & Session History Hygiene (`agents.py`, `pipeline.py`, `app.py`, `/ai-sessions`)**
   - **Shortcoming:** Live runs depended on a single configured `LLM_PROVIDER` without automatic failover on rate limits or transient provider outages, and users had no optional UI key override.
   - **Fix Applied:** Added `get_available_fallback_providers()` and optional `api_key` support to `get_llm()` in `agents.py`, added `_invoke_with_failover()` in `pipeline.py` to fail over across configured cloud providers with progress notifications, added an optional password-masked `API Key Override` field in `app.py`'s sidebar, and added Session 03 under `/ai-sessions`.
   - **Outcome:** Code failover and API override implemented and verified by `test_provider_failover_and_cache_progress_reporting` (confirms automatic `gemini` -> `groq` failover on error; overall suite: **17/17** offline mocked tests passing in `0.153s`). Remaining manual step: commit and push the updated working tree to `origin/main` (and redeploy/verify live if desired).
