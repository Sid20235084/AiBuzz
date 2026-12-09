# AIBUZZ · Multi-Agent AI Research Newsletter

> **Live App:** _Add your deployed Streamlit Cloud / Hugging Face Spaces URL here after pushing_  
> **AI Build Sessions:** Export your build chat logs into [`/ai-sessions`](./ai-sessions) before submission.

A multi-agent system that fetches, reads in parallel, summarizes with structured Pydantic validation, critiques in an iterative rewrite loop, and evaluates the latest AI/ML research papers from arXiv.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Streamlit UI (st.status) / CLI                       │
│   Controls: Categories (cs.AI/LG/CL/CV/RO/NE) · Keyword · Paper Count   │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  1. Search (arXiv API + exponential-backoff retries)                    │
│     Queries selected categories + keyword, parses Atom XML              │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  2. Parallel Reader (ThreadPoolExecutor + SQLite Cache by arXiv ID)     │
│     Scrapes full HTML for all N papers concurrently; falls back to      │
│     sanitized abstract if /html/ is unavailable                         │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  3. Writer ⇄ 4. Critic Iterative Loop (Pydantic Structured Output)      │
│     Writer generates NewsletterReport JSON                              │
│     Critic scores (1–10); if score < threshold, sends feedback back     │
│     to Writer (up to max_iterations = 2–3)                              │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  5. Automated Evals + SQLite Archive                                    │
│     • Deterministic Faithfulness Check (verifies numbers vs source)     │
│     • LLM-as-Judge Rubric (Clarity, Grounding, Depth, Actionability)    │
│     • Persists past newsletters & eval scores in SQLite                 │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Design Decisions & Trade-offs

1. **Configurable LLM Provider (`LLM_PROVIDER=ollama|groq|gemini|openrouter`)**  
   Local Ollama (`llama3.2`) keeps development free and private, while hosted free-tier APIs (Groq, Gemini, OpenRouter) enable public cloud deployment on Streamlit Community Cloud or Hugging Face Spaces without local GPU requirements.
2. **Tool-using Agents vs. Structured Chains (Honest Breakdown)**  
   - **Search & Reader** perform external I/O (arXiv API queries + concurrent HTML scraping via `ThreadPoolExecutor` with retries and SQLite caching), where deterministic orchestration avoids LLM URL-dropping bugs (`[:800]` truncation in v1). Tool wrappers are also exposed in `tools.py` for agent mode.
   - **Writer & Critic** are structured-output LCEL chains (`schemas.py`) connected in a **feedback loop** with a stopping condition (`score >= threshold` or `max_iterations`), turning a linear pipeline into an iterative self-correcting loop.
3. **Structured Output with JSON Fallback**  
   Uses `with_structured_output(Schema)` and falls back to fenced JSON extraction + Pydantic validation so smaller local models (e.g., `llama3.2`) work reliably alongside hosted models.
4. **SQLite Cache & Archive**  
   Papers are cached by `arxiv_id` (24h TTL) to reduce latency and arXiv/scraping load on repeat runs; completed newsletters and eval scores are archived locally in `aibuzz.db`.

---

## Security: Prompt Injection & XSS Defenses

Scraping arbitrary HTML from arXiv `/html/` pages and feeding it to an LLM introduces indirect prompt-injection risk:
- **HTML & Script Stripping:** `tools.py` removes `<script>`, `<style>`, `<nav>`, `<footer>`, `<noscript>`, `<iframe>`, `<svg>`, and HTML comments before text extraction.
- **Control & Instruction Filtering:** `sanitize_untrusted_text()` filters common injection markers (`ignore previous instructions`, `<system>`, control chars) and truncates per-paper text to 4,000 characters.
- **Data Delimiters & System Guardrail:** `agents.py` wraps paper text inside `<<<UNTRUSTED_PAPER_CONTENT_START>>> ... <<<UNTRUSTED_PAPER_CONTENT_END>>>` and instructs the Writer to treat it strictly as untrusted data.
- **UI Escaping:** `app.py` escapes dynamic text with `html.escape()` before rendering inside HTML containers.

---

## Evals & Quality Verification

Every run logs two automated evaluations:
1. **Deterministic Faithfulness (`evals.py`):** Extracts numeric claims (accuracies, speedups, counts) from each paper's `Results` field and verifies they appear in that paper's abstract or scraped HTML.
2. **LLM-as-Judge Rubric:** Scores `Clarity`, `Accuracy/Grounding`, `Technical Depth`, and `Actionability` (1–5 each) plus `Overall` (1–10).

| Version | Reader Coverage | Output Format | Quality Gate | Faithfulness Check |
|---|---|---|---|---|
| **v1 (Baseline)** | 1 URL scraped (truncated at 800 chars), 4 abstract-only | Unvalidated raw text | Single-pass Critic (no rewrite) | None |
| **v2 (Current)** | All N papers in parallel (`ThreadPoolExecutor`) + SQLite cache | Pydantic-validated JSON + MD/HTML export | Iterative Writer ⇄ Critic loop (max 2–3 passes) | Automated numeric grounding + LLM-as-Judge |

---

## Project Structure

```
├── app.py                     # Streamlit UI (controls, live st.status, archive, exports)
├── pipeline.py                # Unified CLI + UI pipeline orchestrator
├── agents.py                  # Multi-provider LLM factory + Writer/Critic chains
├── tools.py                   # arXiv API client, retries, sanitizer, parallel reader
├── schemas.py                 # Pydantic models + Markdown/HTML renderers
├── evals.py                   # Faithfulness checker + LLM-as-judge evaluator
├── storage.py                 # SQLite cache (arxiv_id) + newsletter/eval archive
├── tests/test_aibuzz.py       # Unit tests (arXiv parsing, sanitization, loop, evals)
├── Dockerfile                 # Containerized Streamlit app
├── .github/workflows/ci.yml   # GitHub Actions pytest workflow
├── .env.example               # Multi-provider environment template
└── requirements.txt
```

---

## Getting Started

### Local Setup (Ollama or Hosted API)

1. Clone and install dependencies:
   ```bash
   git clone https://github.com/Sid20235084/AiBuzz.git
   cd AiBuzz
   pip install -r requirements.txt
   ```
2. Configure environment:
   ```bash
   cp .env.example .env
   ```
   - **Local Ollama:** Set `LLM_PROVIDER=ollama`, run `ollama pull llama3.2`.
   - **Hosted API (Groq / Gemini / OpenRouter):** Set `LLM_PROVIDER=groq` (or `gemini` / `openrouter`) and add the matching API key (`GROQ_API_KEY`, `GOOGLE_API_KEY`, or `OPENROUTER_API_KEY`).
3. Run the web UI:
   ```bash
   streamlit run app.py
   ```
4. Or run via CLI:
   ```bash
   python pipeline.py
   ```
5. Run unit tests:
   ```bash
   python -m unittest discover -s tests -v
   ```

### Deploying to Streamlit Community Cloud / Hugging Face Spaces

1. Push this repo to GitHub.
2. In **Streamlit Community Cloud** (or **HF Spaces** Docker/Streamlit SDK), set `app.py` as the entrypoint.
3. Add Secrets / Environment Variables:
   ```toml
   LLM_PROVIDER = "groq" # or "gemini"
   GROQ_API_KEY = "gsk_..."
   ```
4. Copy your deployed public URL into the top of this `README.md`.
