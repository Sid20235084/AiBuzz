import os
from langchain.agents import create_agent
from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from tools import scrape_url, fetch_latest_ai_papers
from dotenv import load_dotenv

load_dotenv()

# ── Model setup ──────────────────────────────────────────────────────────────
ollama_model = os.getenv("OLLAMA_MODEL", "llama3.2")
ollama_base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

llm = ChatOllama(
    model=ollama_model,
    base_url=ollama_base_url,
    temperature=0
)


# ── Search Agent ─────────────────────────────────────────────────────────────
def build_search_agent():
    return create_agent(
        model=llm,
        tools=[fetch_latest_ai_papers]
    )


# ── Reader Agent ─────────────────────────────────────────────────────────────
def build_reader_agent():
    return create_agent(
        model=llm,
        tools=[scrape_url]
    )


# ── Writer Chain ─────────────────────────────────────────────────────────────
writer_prompt = ChatPromptTemplate.from_messages([
    ("system", "You are an expert research writer. You write high-quality AI research newsletters."),
    ("human", """Write a professional AI research newsletter summarizing the 5 papers below.

Topic: {topic}

Papers Data:
{research}

For EACH paper, format the output EXACTLY as follows:

### [Paper Number]. [Paper Title]
* **Authors:** [List of authors]
* **Links:** [HTML Abstract Link] | [PDF Link]

* **TL;DR:** [1-2 sentence summary of the paper]
* **Why It Matters:** [Why this research is significant or interesting]
* **Key Innovation:** [The main contribution or methodology introduced]
* **Results:** [Key quantitative or qualitative results from the paper]
* **Practical Applications:** [Where and how this can be applied in the real world]
* **Limitations:** [Any limitations, drawbacks, or assumptions mentioned]
* **Verdict:** [A brief 1-sentence analytical verdict of the paper]

Ensure the formatting is clean, readable, and consistent. Do not add extra introductory or concluding text outside of the summaries."""),
])

writer_chain = writer_prompt | llm | StrOutputParser()


# ── Critic Chain ─────────────────────────────────────────────────────────────
critic_prompt = ChatPromptTemplate.from_messages([
    ("system", "You are a sharp and constructive research critic. Be honest and specific."),
    ("human", """Review the research report below and evaluate it strictly.

Report:
{report}

Respond in this exact format:

Score: X/10

Strengths:
- ...
- ...

Areas to Improve:
- ...
- ...

One line verdict:
..."""),
])

critic_chain = critic_prompt | llm | StrOutputParser()
