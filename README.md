# AIBUZZ · AI Research Newsletter

A multi-agent system that fetches, reads, summarizes, and critiques the latest AI/ML research papers from arXiv — producing a professional newsletter in seconds, powered entirely by a local LLM.

---

## The Problem

Thousands of AI research papers are published every week on arXiv. Staying current means spending hours reading abstracts, filtering noise, and extracting key insights. AIBUZZ automates this entire workflow with a 4-agent pipeline that runs locally on your machine.

---

## How It Works

AIBUZZ orchestrates four specialized agents in sequence:

```
┌──────────────────────────────────────────────────────────┐
│                     Streamlit UI                         │
└──────────────────────┬───────────────────────────────────┘
                       │ triggers pipeline
┌──────────────────────▼───────────────────────────────────┐
│  Step 1 → Search Agent                                   │
│  Fetches the 5 latest papers from arXiv API (cs.AI/LG)   │
│  Returns titles, authors, abstract/HTML/PDF links         │
└──────────────────────┬───────────────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────────────┐
│  Step 2 → Reader Agent                                   │
│  Picks the most relevant URL and scrapes full HTML text   │
└──────────────────────┬───────────────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────────────┐
│  Step 3 → Writer Chain                                   │
│  Drafts a structured newsletter with per-paper breakdown  │
└──────────────────────┬───────────────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────────────┐
│  Step 4 → Critic Chain                                   │
│  Reviews the report, scores it, and provides feedback     │
└──────────────────────────────────────────────────────────┘
```

### Newsletter Output Format

For each paper, the Writer produces:
- **TL;DR** — 1-2 sentence summary
- **Why It Matters** — Broader significance
- **Key Innovation** — Core contribution
- **Results** — Quantitative or qualitative findings
- **Practical Applications** — Real-world use cases
- **Limitations** — Caveats and assumptions
- **Verdict** — One-sentence analytical take

---

## Tech Stack

| Component | Technology |
|---|---|
| LLM | Ollama (llama3.2, runs locally) |
| Agent Framework | LangChain (`create_agent`) |
| Data Source | arXiv public XML API |
| Web Scraping | BeautifulSoup + Requests |
| UI | Streamlit |

---

## Project Structure

```
├── app.py              # Streamlit web interface
├── pipeline.py         # CLI pipeline orchestrator
├── agents.py           # Agent and chain definitions
├── tools.py            # arXiv fetcher + URL scraper tools
├── requirements.txt    # Python dependencies
├── .env.example        # Environment variable template
└── README.md
```

---

## Getting Started

### Prerequisites

1. **Install Ollama** — Download from [ollama.com](https://ollama.com)
2. **Pull the model:**
   ```bash
   ollama pull llama3.2
   ```

### Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/Sid20235084/AiBuzz.git
   cd AiBuzz
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Set up environment variables:
   ```bash
   cp .env.example .env
   ```

### Running

**Web UI (Streamlit):**
```bash
streamlit run app.py
```
Open [http://localhost:8501](http://localhost:8501) and click **⚡ Know latest research in AI world**.

**CLI:**
```bash
python pipeline.py
```

---

## Author

**Siddharth Pandey**
