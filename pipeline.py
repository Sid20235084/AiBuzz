"""Unified research pipeline orchestrator for CLI and Streamlit UI."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence

from agents import (
    critique_newsletter,
    generate_newsletter,
    get_available_fallback_providers,
    get_llm,
    get_llm_config,
)
from evals import check_faithfulness, run_evals
from schemas import (
    CriticReview,
    FaithfulnessReport,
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
    api_key: Optional[str] = None,
    on_progress: Optional[ProgressCallback] = None,
) -> Dict[str, Any]:
    """Run Search -> Parallel Reader -> Writer/Critic Loop -> Evals -> SQLite Archive."""
    resolved_provider, resolved_model = get_llm_config(provider, model)
    llm_kwargs: Dict[str, Any] = {
        "provider": resolved_provider,
        "model": resolved_model,
        "temperature": 0.0,
    }
    if api_key:
        llm_kwargs["api_key"] = api_key
    llm = get_llm(**llm_kwargs)
    tried_providers = {resolved_provider}

    def _invoke_with_failover(step_name: str, fn: Callable[[Any], Any]) -> Any:
        nonlocal llm, resolved_provider, resolved_model
        try:
            return fn(llm)
        except Exception as primary_exc:
            last_exc: Exception = primary_exc
            for fb_provider, fb_model in get_available_fallback_providers(resolved_provider):
                if fb_provider in tried_providers:
                    continue
                tried_providers.add(fb_provider)
                _notify(
                    on_progress,
                    step_name,
                    "running",
                    f"{resolved_provider} failed ({primary_exc}); failing over to {fb_provider} ({fb_model})…",
                )
                try:
                    llm = get_llm(provider=fb_provider, model=fb_model, temperature=0.0)
                    resolved_provider, resolved_model = fb_provider, fb_model
                    return fn(llm)
                except Exception as fb_exc:
                    last_exc = fb_exc
            raise last_exc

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
    cache_hits = sum(1 for p in enriched_papers if p.from_cache)
    html_hits = sum(1 for p in enriched_papers if not p.from_cache and p.content_source == "html")
    abstract_hits = len(enriched_papers) - html_hits - cache_hits
    _notify(
        on_progress,
        "reader",
        "done",
        f"Processed {len(enriched_papers)} papers "
        f"({html_hits} full HTML, {cache_hits} cached, "
        f"{abstract_hits} abstract fallback).",
    )

    # ── Step 3 & 4: Writer + Faithfulness + Critic Iterative Loop ────────────
    clamped_iters = max(1, min(int(max_iterations), 3))
    draft: Optional[NewsletterReport] = None
    review: Optional[CriticReview] = None
    faithfulness: Optional[FaithfulnessReport] = None
    revision_history: List[Dict[str, Any]] = []

    for iteration in range(1, clamped_iters + 1):
        action_label = "Drafting" if iteration == 1 else f"Revising (pass {iteration}/{clamped_iters})"
        _notify(on_progress, "writer", "running", f"{action_label} structured newsletter…")
        draft = _invoke_with_failover(
            "writer",
            lambda active_llm: generate_newsletter(
                llm=active_llm,
                topic=topic,
                papers=enriched_papers,
                critic_feedback=review,
                previous_draft=draft,
                faithfulness=faithfulness,
            ),
        )
        _notify(on_progress, "writer", "done", f"Draft v{iteration} ready ({len(draft.papers)} papers).")

        _notify(on_progress, "critic", "running", f"Checking faithfulness & Critic reviewing draft v{iteration}…")
        faithfulness = check_faithfulness(draft, enriched_papers)
        review = _invoke_with_failover(
            "critic",
            lambda active_llm: critique_newsletter(
                llm=active_llm,
                report=draft,
                papers=enriched_papers,
                faithfulness=faithfulness,
            ),
        )
        revision_history.append({
            "iteration": iteration,
            "score": review.score,
            "faithfulness_score": faithfulness.score,
            "ungrounded_claims": faithfulness.ungrounded_claims,
            "review": review.model_dump(),
            "review_markdown": render_critic_markdown(review, iteration=iteration),
            "report_markdown": render_newsletter_markdown(draft),
        })

        passed_gate = review.score >= score_threshold and not faithfulness.ungrounded_claims
        if passed_gate:
            _notify(
                on_progress,
                "critic",
                "done",
                f"Passed quality gate: Critic {review.score}/10 (>= {score_threshold}/10), "
                f"Faithfulness {faithfulness.score:.0%}.",
            )
            break
        if iteration < clamped_iters:
            reason = (
                f"Score {review.score}/10 < {score_threshold}/10"
                if review.score < score_threshold
                else f"{len(faithfulness.ungrounded_claims)} ungrounded number(s) found"
            )
            _notify(
                on_progress,
                "critic",
                "running",
                f"{reason} — sending feedback back to Writer…",
            )
        else:
            _notify(
                on_progress,
                "critic",
                "done",
                f"Stopped at max iterations ({clamped_iters}); final Critic {review.score}/10, "
                f"Faithfulness {faithfulness.score:.0%}.",
            )

    assert draft is not None and review is not None and faithfulness is not None

    # ── Step 5: Final Judge Eval ─────────────────────────────────────────────
    _notify(on_progress, "evals", "running", "Running LLM-as-judge rubric on final draft…")
    faithfulness, judge = _invoke_with_failover(
        "evals",
        lambda active_llm: run_evals(
            llm=active_llm,
            report=draft,
            papers=enriched_papers,
            faithfulness=faithfulness,
        ),
    )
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
