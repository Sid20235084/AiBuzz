"""Pydantic schemas and rendering helpers for AIBUZZ."""

from __future__ import annotations

import html
from typing import List, Optional
from pydantic import BaseModel, Field


class PaperMetadata(BaseModel):
    """Metadata and source text for a single arXiv paper."""

    arxiv_id: str
    title: str
    authors: List[str] = Field(default_factory=list)
    abstract_url: str
    html_url: str = ""
    pdf_url: str = ""
    published: str = ""
    abstract: str
    scraped_content: str = ""
    content_source: str = "abstract"  # "html", "abstract_page", or "abstract"
    from_cache: bool = False


class PaperSummary(BaseModel):
    """Structured newsletter breakdown for one research paper."""

    paper_number: int = Field(..., ge=1)
    arxiv_id: str = ""
    title: str
    authors: str
    html_link: str
    pdf_link: str
    tldr: str = Field(..., description="1-2 sentence summary of the paper")
    why_it_matters: str = Field(..., description="Why this research is significant")
    key_innovation: str = Field(..., description="Main contribution or methodology")
    results: str = Field(..., description="Key quantitative or qualitative results grounded in source text")
    practical_applications: str = Field(..., description="Real-world applications")
    limitations: str = Field(..., description="Limitations, caveats, or assumptions")
    verdict: str = Field(..., description="Brief 1-sentence analytical verdict")


class NewsletterReport(BaseModel):
    """Structured newsletter output containing all summarized papers."""

    topic: str
    papers: List[PaperSummary] = Field(..., min_length=1)


class CriticReview(BaseModel):
    """Structured evaluation from the Critic chain."""

    score: int = Field(..., ge=1, le=10)
    strengths: List[str] = Field(default_factory=list)
    areas_to_improve: List[str] = Field(default_factory=list)
    actionable_feedback: str = Field(
        default="",
        description="Specific instructions for the Writer if a rewrite is needed.",
    )
    verdict: str


class FaithfulnessReport(BaseModel):
    """Deterministic faithfulness check verifying numerical claims against source text."""

    score: float = Field(..., ge=0.0, le=1.0)
    total_numbers_checked: int = 0
    grounded_numbers: int = 0
    ungrounded_claims: List[str] = Field(default_factory=list)


class JudgeEvalResult(BaseModel):
    """LLM-as-judge evaluation using a fixed rubric."""

    clarity: int = Field(..., ge=1, le=5)
    accuracy_grounding: int = Field(..., ge=1, le=5)
    technical_depth: int = Field(..., ge=1, le=5)
    actionability: int = Field(..., ge=1, le=5)
    overall_score: float = Field(..., ge=1.0, le=10.0)
    rationale: str


def render_newsletter_markdown(report: NewsletterReport) -> str:
    """Render a validated NewsletterReport into clean Markdown."""
    sections = []
    for p in report.papers:
        html_link = p.html_link or "N/A"
        pdf_link = p.pdf_link or "N/A"
        block = (
            f"### {p.paper_number}. {p.title}\n"
            f"* **Authors:** {p.authors}\n"
            f"* **Links:** [HTML/Abstract]({html_link}) | [PDF]({pdf_link})\n\n"
            f"* **TL;DR:** {p.tldr}\n"
            f"* **Why It Matters:** {p.why_it_matters}\n"
            f"* **Key Innovation:** {p.key_innovation}\n"
            f"* **Results:** {p.results}\n"
            f"* **Practical Applications:** {p.practical_applications}\n"
            f"* **Limitations:** {p.limitations}\n"
            f"* **Verdict:** {p.verdict}"
        )
        sections.append(block)
    return "\n\n---\n\n".join(sections)


def render_newsletter_html(report: NewsletterReport) -> str:
    """Render a validated NewsletterReport into printable HTML (for PDF save/email)."""
    cards = []
    for p in report.papers:
        cards.append(
            f"""
            <article class="paper">
                <h2>{p.paper_number}. {html.escape(p.title)}</h2>
                <p class="meta"><strong>Authors:</strong> {html.escape(p.authors)}</p>
                <p class="meta">
                    <a href="{html.escape(p.html_link)}">HTML / Abstract</a> |
                    <a href="{html.escape(p.pdf_link)}">PDF</a>
                </p>
                <ul>
                    <li><strong>TL;DR:</strong> {html.escape(p.tldr)}</li>
                    <li><strong>Why It Matters:</strong> {html.escape(p.why_it_matters)}</li>
                    <li><strong>Key Innovation:</strong> {html.escape(p.key_innovation)}</li>
                    <li><strong>Results:</strong> {html.escape(p.results)}</li>
                    <li><strong>Practical Applications:</strong> {html.escape(p.practical_applications)}</li>
                    <li><strong>Limitations:</strong> {html.escape(p.limitations)}</li>
                    <li><strong>Verdict:</strong> {html.escape(p.verdict)}</li>
                </ul>
            </article>
            """
        )
    body = "\n".join(cards)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>AIBUZZ Newsletter — {html.escape(report.topic)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; max-width: 820px; margin: 40px auto; padding: 0 20px; color: #1a1a1a; line-height: 1.6; }}
  h1 {{ border-bottom: 2px solid #00a8c6; padding-bottom: 8px; }}
  .paper {{ margin: 28px 0; padding-bottom: 20px; border-bottom: 1px solid #e5e5e5; }}
  h2 {{ color: #0b3954; margin-bottom: 6px; }}
  .meta {{ color: #555; font-size: 0.92rem; margin: 4px 0; }}
  ul {{ padding-left: 20px; }}
  li {{ margin: 6px 0; }}
  @media print {{ body {{ margin: 16px; }} }}
</style>
</head>
<body>
<h1>AIBUZZ AI Research Newsletter</h1>
<p><strong>Topic:</strong> {html.escape(report.topic)}</p>
{body}
</body>
</html>"""


def render_critic_markdown(review: CriticReview, iteration: Optional[int] = None) -> str:
    """Render a CriticReview into readable Markdown."""
    header = f"**Score: {review.score}/10**"
    if iteration is not None:
        header = f"**Iteration {iteration} — Score: {review.score}/10**"
    strengths = "\n".join(f"- {s}" for s in review.strengths) or "- None listed"
    improvements = "\n".join(f"- {a}" for a in review.areas_to_improve) or "- None listed"
    parts = [
        header,
        f"\n**Strengths:**\n{strengths}",
        f"\n**Areas to Improve:**\n{improvements}",
    ]
    if review.actionable_feedback:
        parts.append(f"\n**Actionable Feedback:** {review.actionable_feedback}")
    parts.append(f"\n**Verdict:** {review.verdict}")
    return "\n".join(parts)
