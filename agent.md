# AGENTS.md / agent.md — Single Source of Truth

**Project:** AIBUZZ (Multi-Agent AI Research Newsletter)  
**Live App:** [https://aibuzz.streamlit.app/](https://aibuzz.streamlit.app/)  
**Repo:** `Sid20235084/AiBuzz` (`main`)

Use this file as the canonical reference for coding agents, contributors, and evaluators.

---

## 1. Repository Map

| File | Responsibility |
|---|---|
| `app.py` | Streamlit UI: category/keyword/count controls, live `st.status`, eval metrics, SQLite archive viewer, `.md`/`.html`/`.json` downloads. |
| `pipeline.py` | Shared orchestrator (`run_research_pipeline`) used by both CLI and `app.py`. Emits `(step, status, detail)` progress events. |
| `agents.py` | LLM factory (`get_llm`, `get_llm_config`), retry wrapper (`invoke_with_retry`), structured Writer & Critic chains (`generate_newsletter`, `critique_newsletter`), and tool-agent builders. |
| `tools.py` | arXiv query builder (`build_arxiv_query`), Atom XML parser (`parse_arxiv_xml`), HTTP retries (`_request_with_retry`), HTML sanitizer (`extract_clean_html_text`, `sanitize_untrusted_text`), and `ThreadPoolExecutor` reader (`read_papers_parallel`). |
| `schemas.py` | Pydantic models (`PaperMetadata`, `PaperSummary`, `NewsletterReport`, `CriticReview`, `FaithfulnessReport`, `JudgeEvalResult`) + Markdown/HTML renderers. |
| `evals.py` | `check_faithfulness()` (regex number grounding vs source text) and `evaluate_with_judge()` (4-dimension rubric). |
| `storage.py` | SQLite persistence (`paper_cache` keyed by `arxiv_id`, 24h TTL; `newsletter_runs` archive). |
| `tests/test_aibuzz.py` | 17 offline mocked unit tests covering parsing, prompt/tool delimiting, sanitization, fallback, SQLite caching, Pydantic validation, metadata enforcement, faithfulness, provider config/failover, and Critic/faithfulness rewrite loops. |
| `Dockerfile`, `.github/workflows/ci.yml` | Container image (port `8501`) and GitHub Actions `pytest` workflow. |

---

## 2. Pipeline Contract & Invariants

`run_research_pipeline()` executes 5 sequential stages (with parallel scraping inside Stage 2):

1. **Search (`search`):** Calls `fetch_arxiv_papers(categories, keyword, max_results)`. Raises `ValueError` if empty so the UI shows an actionable message.
2. **Parallel Reader (`reader`):** Calls `read_papers_parallel()` (`max_workers <= 5`). Checks `paper_cache` first; scrapes `html_url` with fallback to `abstract` on 404/timeout.
3. **Writer (`writer`):** Calls `generate_newsletter()` -> returns validated `NewsletterReport`. `preserve_paper_metadata()` deterministically enforces each paper's `arxiv_id`, `title`, `authors`, `html_link`, and `pdf_link`.
4. **Faithfulness + Critic Loop (`critic`):** Inside each iteration, `check_faithfulness()` verifies numeric claims in `Results` against full `abstract + scraped_content` and `critique_newsletter()` scores the draft (`1..10`) against titles, truncated abstracts (`600` chars), and scraped excerpts (`1200` chars).
   - **Stopping Condition:** Stops only if `review.score >= score_threshold` AND `not faithfulness.ungrounded_claims`, OR when `iteration == max_iterations` (clamped `1..3`). Otherwise passes `CriticReview` + `ungrounded_claims` + `previous_draft` back to `generate_newsletter()`.
5. **Final Judge Eval & Archive (`evals`):** Runs `evaluate_with_judge()` once on the final draft (against titles, truncated abstracts `500` chars, scraped excerpts `1000` chars, and the faithfulness summary), then persists the run via `save_newsletter_run()`. (LLM calls automatically fail over via `_invoke_with_failover()` if another configured provider has credentials.)

---

## 3. Configuration & Environment Rules

- `LLM_PROVIDER`: `ollama` (default) | `groq` | `gemini` | `openrouter`
- Required key per provider:
  - `ollama` -> `OLLAMA_BASE_URL` (default `http://localhost:11434`), `OLLAMA_MODEL` (default `llama3.2`)
  - `gemini` -> `GOOGLE_API_KEY` (or `GEMINI_API_KEY`), `GEMINI_MODEL` (default `gemini-3.5-flash-lite`)
  - `groq` -> `GROQ_API_KEY`, `GROQ_MODEL` (default `llama-3.3-70b-versatile`)
  - `openrouter` -> `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` (default `meta-llama/llama-3.3-70b-instruct:free`)
- **Never commit** `.env`, API keys, or `*.db` files (all listed in `.gitignore`).

---

## 4. Security & Grounding Rules

1. **Untrusted Data:** In both the active pipeline (`format_papers_for_prompt()`, `format_source_summaries_for_prompt()`) and legacy `@tool` wrappers (`scrape_url()`, `fetch_latest_ai_papers()`) in `tools.py`, all external text from arXiv or scraped HTML (titles, authors, abstracts, and scraped body text) MUST pass through `sanitize_untrusted_text()` (which strips injection markers and spoofed `<<<...>>>` delimiters) and be wrapped in `<<<UNTRUSTED_PAPER_CONTENT_START>>> ... <<<UNTRUSTED_PAPER_CONTENT_END>>>`.
2. **UI Safety:** Escape dynamic strings with `html.escape()` in custom HTML blocks in `app.py`.
3. **Numerical Grounding:** Do not invent numbers in `PaperSummary.results`; `check_faithfulness()` flags any numeric token absent from the paper's `abstract + scraped_content`.
4. **SQLite Connections:** Always open SQLite connections via `_connect()` in `storage.py` (`contextlib.closing`) and explicitly call `conn.commit()` on writes.

---

## 5. Run, Test & Common Edits

- **Run unit tests (offline):**
  ```bash
  python -B -m unittest discover -s tests -v
  ```
- **Run Streamlit UI:**
  ```bash
  streamlit run app.py
  ```
- **Run CLI pipeline:**
  ```bash
  python pipeline.py
  ```
- **Quick live changes (for evaluation/demo):**
  - *Add an arXiv category:* Update `ARXIV_CATEGORIES` in `app.py`.
  - *Tune Critic strictness:* Edit `CRITIC_PROMPT` in `agents.py` or default `score_threshold` / `max_iterations` in `pipeline.py` & `app.py`.
  - *Add an LLM provider:* Extend `SUPPORTED_PROVIDERS`, `get_llm_config()`, and `get_llm()` in `agents.py`.
