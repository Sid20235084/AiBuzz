# AIBUZZ · Multi-Agent AI Research Newsletter

> **Live App:** [https://aibuzz.streamlit.app/](https://aibuzz.streamlit.app/)  
> **AI Build Sessions:** [`/ai-sessions`](./ai-sessions) (full redacted session history — [Session 02: Build & Hardening](./ai-sessions/02-antigravity-build-session.md), [Session 03: Consistency Audit & Roadmap](./ai-sessions/03-antigravity-consistency-audit-session.md))

A multi-agent system that discovers, reads in parallel, summarizes with structured Pydantic validation, critiques in an iterative self-correction loop, and evaluates the latest AI/ML research papers from arXiv—turning dense preprints into trustworthy, portable briefings you can read on the go.

---

## Why AIBUZZ? (Problem & Motivation)

The AI research landscape moves faster than any individual can keep up with manually. Hundreds of new preprints land on arXiv every week across `cs.AI`, `cs.LG`, `cs.CL`, `cs.CV`, `cs.RO`, and `cs.NE`. **The idea behind building AIBUZZ was to help engineers, researchers, and curious builders stay updated with the fast-moving AI field and new research on the go**—without spending hours opening tabs, skimming full HTML manuscripts, or piecing together what actually matters.

Simply pasting paper abstracts into a single LLM prompt does not solve this reliably:
- **Shallow coverage:** Abstract-only prompts miss concrete experimental details, caveats, and full-paper context.
- **Inconsistent output:** Free-form markdown drifts in structure and breaks downstream rendering or exports.
- **Unverified metrics:** Single-pass LLMs frequently hallucinate or extrapolate benchmark numbers with no verification.
- **No quality gate:** There is no feedback loop, scoring rubric, or audit trail proving the summary stayed faithful to the source papers.

---

## The Solution & How It Helps

**AIBUZZ** replaces brittle one-shot prompting with a bounded, verifiable multi-agent pipeline designed for fast, reliable reading anywhere:

- **Focused Discovery:** Pick your exact arXiv categories, optional keyword filter (e.g., `reasoning`, `agents`, `RAG`), and paper count (`1–8`) with automatic HTTP retries.
- **Concurrent Full-Paper Reading + Caching:** Uses `ThreadPoolExecutor` to fetch and sanitize full arXiv `/html/` papers in parallel (falling back to sanitized abstracts when `/html/` is unavailable) and caches results in SQLite (`24h` TTL) so repeat runs are fast.
- **Scannable, Structured Briefings:** Generates a Pydantic-validated `NewsletterReport` with consistent sections per paper (`TL;DR`, `Why It Matters`, `Key Innovation`, `Results`, `Practical Applications`, `Limitations`, `Verdict`) and programmatically preserved arXiv/PDF links.
- **Iterative Faithfulness + Critic Gate:** Checks numeric claims in `Results` deterministically against source text (`check_faithfulness()`) and scores drafts (`1–10`) via a Critic (`critique_newsletter()`), looping feedback back to the Writer until quality and grounding thresholds pass.
- **Built for Reading on the Go:** Exports every run to **Markdown (`.md`)**, **printable HTML (`.html` for quick PDF/mobile reading)**, and **JSON (`.json`)**, while archiving past newsletters and eval scores in SQLite for instant browsing later.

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
│  3. Writer ⇄ 4. Faithfulness + Critic Loop (Pydantic Structured Output) │
│     Writer generates NewsletterReport JSON                              │
│     check_faithfulness() verifies numbers; Critic scores (1–10)         │
│     If ungrounded numbers or score < threshold → rewrite (max 2–3)      │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  5. Final Judge Eval + SQLite Archive                                   │
│     • LLM-as-Judge Rubric (Clarity, Grounding, Depth, Actionability)    │
│     • Persists past newsletters, loop scores & evals in SQLite          │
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

## Security: Prompt Injection & UI Escaping

Scraping arbitrary HTML from arXiv `/html/` pages and feeding it to an LLM introduces indirect prompt-injection risk:
- **HTML & Script Stripping:** `tools.py` removes `<script>`, `<style>`, `<nav>`, `<footer>`, `<header>`, `<noscript>`, `<iframe>`, `<svg>`, and HTML comments before text extraction.
- **Control & Delimiter Filtering:** `sanitize_untrusted_text()` filters common injection phrases (`ignore previous instructions`, `<system>`), strips spoofable delimiter markers (`<<<...>>>`, `UNTRUSTED_PAPER_CONTENT_START/END`), and truncates per-paper text to 4,000 characters.
- **Data Delimiters & System Guardrail:** `tools.py` wraps all external paper metadata and scraped excerpts (`Title`, `Authors`, `Abstract`, `Full/Scraped Text`) inside `<<<UNTRUSTED_PAPER_CONTENT_START>>> ... <<<UNTRUSTED_PAPER_CONTENT_END>>>` across both the active pipeline formatters and legacy `@tool` wrappers, and Writer/Critic/Judge prompts instruct the model to treat that block strictly as untrusted data.
- **UI HTML Escaping:** `app.py` escapes dynamic text in custom `unsafe_allow_html=True` containers (`render_step_card`, provider badge) with `html.escape()`, while paper source headings and the generated newsletter body render via standard `st.markdown()`.

---

## Evals & Quality Verification

Every run executes two automated evaluations:
1. **Per-Iteration Deterministic Faithfulness (`evals.py`, `pipeline.py`):** Runs inside each Writer–Critic loop iteration, extracts numeric claims from each paper's `Results` field, and checks them against that paper's abstract and scraped HTML. Any `ungrounded_claims` trigger a rewrite pass alongside Critic feedback.
2. **Final LLM-as-Judge Rubric (`evals.py`):** Runs once on the final accepted draft, scoring `Clarity`, `Accuracy/Grounding`, `Technical Depth`, and `Actionability` (1–5 each) plus `Overall` (1–10).

### Measured Comparison (3 arXiv Papers: `2612.15491v1`, `2612.15488v1`, `2612.15487v1` via `gemini-3.5-flash-lite`)

| Pipeline Mode | Full HTML Scraped | Loop Passes | Faithfulness | LLM Judge Overall (Clarity / Grounding / Depth / Actionability) |
|---|---|---|---|---|
| **v1-style Reader** (1 paper scraped, 2 abstract-only, single-pass) | 1 / 3 | 1 (no Critic gate) | 1.00 (1/1 numbers) | 9.2 / 10 (5 / 5 / 5 / 4) |
| **v2 Pipeline** (parallel `ThreadPoolExecutor` + Critic & Faithfulness gate) | 3 / 3 | 1 (Critic 9/10 ≥ 9) | 1.00 (1/1 numbers) | 9.0 / 10 (5 / 5 / 4 / 4) |

*Scope note: Both runs used the v2 Pydantic Writer prompt and `gemini-3.5-flash-lite` on the same 3 papers (`cs.AI`/`cs.LG`), isolating the effect of parallel full-HTML reading + Critic/faithfulness gating. On papers with few numeric claims in abstracts, v2's primary measurable gain is 3× full-HTML source coverage (`3/3` vs `1/3`) and automated Critic/faithfulness gating inside the loop.*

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
├── tests/test_aibuzz.py       # 17 offline mocked unit tests (parsing, sanitization, loop, failover, evals)
├── ai-sessions/               # Redacted AI build & consistency-audit session transcripts
├── plan.md                    # Project plan, architecture trade-offs & Section 6 fixes/outcomes
├── agent.md                   # Single source of truth for coding agents & evaluators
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
