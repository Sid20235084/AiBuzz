"""Unified research pipeline orchestrator for CLI and Streamlit UI."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence

from agents import (
    critique_newsletter,
    generate_newsletter,
    get_llm,
    get_llm_config,
)
from evals import run_evals
from schemas import (
    CriticReview,
    NewsletterReport,
    PaperMetadata,
    render_critic_markdown,
    render_newsletter_html,
    render_newsletter_markdown,
)
from storage import DEFAULT_DB_PATH, save_newsletter_run
from tools import DEFAULT_CATEGORIES, fetch_arxiv_papers, read_papers_parallel

ProgressCallback = Callable[[str, str, str], None]


def _notify(cb: Optional[ProgressCallback], step: str, status: str, detail: str = "") -> None:
    if cb:
        cb(step, status, detail)


def run_research_pipeline(
    topic: str = "Latest AI Research Papers",
    categories: Sequence[str] = DEFAULT_CATEGORIES,
    keyword: str = "",
    paper_count: int = 5,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    score_threshold: int = 8,
    max_iterations: int = 2,
    use_cache: bool = True,
    db_path: str = DEFAULT_DB_PATH,
    on_progress: Optional[ProgressCallback] = None,
) -> Dict[str, Any]:
    """Run Search -> Parallel Reader -> Writer/Critic Loop -> Evals -> SQLite Archive."""
    resolved_provider, resolved_model = get_llm_config(provider, model)
    llm = get_llm(provider=resolved_provider, model=resolved_model, temperature=0.0)

    # ── Step 1: Search ───────────────────────────────────────────────────────
    _notify(
        on_progress,
        "search",
        "running",
        f"Querying arXiv ({', '.join(categories)})"
        + (f" for '{keyword}'" if keyword.strip() else "")
        + f", max {paper_count} papers…",
    )
    papers: List[PaperMetadata] = fetch_arxiv_papers(
        categories=categories,
        keyword=keyword,
        max_results=paper_count,
    )
    if not papers:
        raise ValueError(
            "No arXiv papers matched your category/keyword filter. "
            "Try broadening your categories or clearing the keyword."
        )
    _notify(on_progress, "search", "done", f"Retrieved {len(papers)} papers from arXiv.")

    # ── Step 2: Parallel Reader ──────────────────────────────────────────────
    _notify(
        on_progress,
        "reader",
        "running",
        f"Reading {len(papers)} papers in parallel (HTML scrape + SQLite cache)…",
    )
    enriched_papers = read_papers_parallel(
        papers=papers,
        max_workers=min(5, len(papers)),
        db_path=db_path,
        use_cache=use_cache,
    )
    html_hits = sum(1 for p in enriched_papers if p.content_source == "html")
    cache_hits = sum(1 for p in enriched_papers if p.content_source == "cache")
    _notify(
        on_progress,
        "reader",
        "done",
        f"Processed {len(enriched_papers)} papers "
        f"({html_hits} full HTML, {cache_hits} cached, "
        f"{len(enriched_papers) - html_hits - cache_hits} abstract fallback).",
    )

    # ── Step 3 & 4: Writer + Critic Iterative Loop ───────────────────────────
    clamped_iters = max(1, min(int(max_iterations), 3))
    draft: Optional[NewsletterReport] = None
    review: Optional[CriticReview] = None
    revision_history: List[Dict[str, Any]] = []

    for iteration in range(1, clamped_iters + 1):
        action_label = "Drafting" if iteration == 1 else f"Revising (pass {iteration}/{clamped_iters})"
        _notify(on_progress, "writer", "running", f"{action_label} structured newsletter…")
        draft = generate_newsletter(
            llm=llm,
            topic=topic,
            papers=enriched_papers,
            critic_feedback=review,
            previous_draft=draft,
        )
        _notify(on_progress, "writer", "done", f"Draft v{iteration} ready ({len(draft.papers)} papers).")

        _notify(on_progress, "critic", "running", f"Critic reviewing draft v{iteration}…")
        review = critique_newsletter(llm=llm, report=draft, papers=enriched_papers)
        revision_history.append({
            "iteration": iteration,
            "score": review.score,
            "review": review.model_dump(),
            "review_markdown": render_critic_markdown(review, iteration=iteration),
            "report_markdown": render_newsletter_markdown(draft),
        })

        if review.score >= score_threshold:
            _notify(
                on_progress,
                "critic",
                "done",
                f"Passed quality gate: {review.score}/10 (threshold {score_threshold}/10).",
            )
            break
        if iteration < clamped_iters:
            _notify(
                on_progress,
                "critic",
                "running",
                f"Score {review.score}/10 < {score_threshold}/10 — sending feedback back to Writer…",
            )
        else:
            _notify(
                on_progress,
                "critic",
                "done",
                f"Stopped at max iterations ({clamped_iters}); final score {review.score}/10.",
            )

    assert draft is not None and review is not None

    # ── Step 5: Evals ────────────────────────────────────────────────────────
    _notify(on_progress, "evals", "running", "Running faithfulness check and LLM-as-judge rubric…")
    faithfulness, judge = run_evals(llm=llm, report=draft, papers=enriched_papers)
    _notify(
        on_progress,
        "evals",
        "done",
        f"Faithfulness: {faithfulness.score:.0%} | Judge: {judge.overall_score:.1f}/10",
    )

    report_md = render_newsletter_markdown(draft)
    report_html = render_newsletter_html(draft)
    critic_md = render_critic_markdown(review, iteration=len(revision_history))

    eval_payload = {
        "faithfulness": faithfulness.model_dump(),
        "judge": judge.model_dump(),
        "revision_scores": [h["score"] for h in revision_history],
    }

    # ── Step 6: Persist Run ──────────────────────────────────────────────────
    run_id = save_newsletter_run(
        {
            "topic": topic,
            "categories": list(categories),
            "keyword": keyword,
            "paper_count": len(enriched_papers),
            "provider": resolved_provider,
            "model": resolved_model,
            "iterations": len(revision_history),
            "critic_score": review.score,
            "faithfulness_score": faithfulness.score,
            "judge_score": judge.overall_score,
            "report_json": draft.model_dump(),
            "report_markdown": report_md,
            "eval_json": eval_payload,
        },
        db_path=db_path,
    )

    return {
        "run_id": run_id,
        "topic": topic,
        "provider": resolved_provider,
        "model": resolved_model,
        "papers": [p.model_dump() for p in enriched_papers],
        "report": draft.model_dump(),
        "report_markdown": report_md,
        "report_html": report_html,
        "critic": review.model_dump(),
        "critic_markdown": critic_md,
        "revision_history": revision_history,
        "faithfulness": faithfulness.model_dump(),
        "judge": judge.model_dump(),
    }


if __name__ == "__main__":
    def _cli_progress(step: str, status: str, detail: str) -> None:
        print(f"[{step.upper()} · {status}] {detail}")

    topic_in = input("\nEnter a research topic (default: Latest AI Research Papers): ").strip()
    if not topic_in:
        topic_in = "Latest AI Research Papers"
    kw_in = input("Optional keyword filter (e.g. reasoning, agent, diffusion): ").strip()

    output = run_research_pipeline(
        topic=topic_in,
        keyword=kw_in,
        on_progress=_cli_progress,
    )
    print("\n" + "=" * 60)
    print(output["report_markdown"])
    print("\n" + "=" * 60)
    print(output["critic_markdown"])
    print("\nFaithfulness:", output["faithfulness"])
    print("Judge Eval:", output["judge"])
