from agents import build_reader_agent, build_search_agent, writer_chain, critic_chain


def run_research_pipeline(topic: str) -> dict:

    state = {}

    # ── Step 1: Search Agent ─────────────────────────────────────────────────
    print("\n" + " =" * 50)
    print("Step 1 — Search Agent is working ...")
    print("=" * 50)

    search_agent = build_search_agent()
    search_result = search_agent.invoke({
        "messages": [("user", (
            f"Find the most recent research papers about: '{topic}'. "
            f"Use your tools to retrieve the papers, and output a clean list of retrieved papers. "
            f"For each paper, you MUST include ALL three links returned by the tool: Link, HTML Link, and PDF Link. "
            f"Do not omit any of these URLs or rewrite them. The HTML Link is critical for the next pipeline step."
        ))]
    })
    state["search_results"] = search_result['messages'][-1].content

    print("\n Search result:", state['search_results'])

    # ── Step 2: Reader Agent ─────────────────────────────────────────────────
    print("\n" + " =" * 50)
    print("Step 2 — Reader Agent is scraping top resources ...")
    print("=" * 50)

    reader_agent = build_reader_agent()
    reader_result = reader_agent.invoke({
        "messages": [("user",
            f"Based on the following search results about '{topic}', "
            f"pick the most relevant URL and scrape it for deeper content.\n\n"
            f"Search Results:\n{state['search_results'][:800]}"
        )]
    })

    state['scraped_content'] = reader_result['messages'][-1].content

    print("\nScraped content:\n", state['scraped_content'])

    # ── Step 3: Writer Chain ─────────────────────────────────────────────────
    print("\n" + " =" * 50)
    print("Step 3 — Writer is drafting the report ...")
    print("=" * 50)

    research_combined = (
        f"SEARCH RESULTS:\n{state['search_results']}\n\n"
        f"DETAILED SCRAPED CONTENT:\n{state['scraped_content']}"
    )

    state["report"] = writer_chain.invoke({
        "topic": topic,
        "research": research_combined
    })

    print("\n Final Report:\n", state['report'])

    # ── Step 4: Critic Chain ─────────────────────────────────────────────────
    print("\n" + " =" * 50)
    print("Step 4 — Critic is reviewing the report ...")
    print("=" * 50)

    state["feedback"] = critic_chain.invoke({
        "report": state['report']
    })

    print("\n Critic feedback:\n", state['feedback'])

    return state


if __name__ == "__main__":
    topic = input("\n Enter a research topic (default: Latest AI Research Papers): ").strip()
    if not topic:
        topic = "Latest AI Research Papers"
    run_research_pipeline(topic)
