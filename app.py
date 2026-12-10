"""AIBUZZ Streamlit web interface."""

from __future__ import annotations

import html
import importlib
import inspect
import json
import os
import time

import streamlit as st

import pipeline as _pipeline_mod
from agents import SUPPORTED_PROVIDERS, get_llm_config
from pipeline import run_research_pipeline
from schemas import NewsletterReport, render_newsletter_html
from storage import list_newsletter_runs

if "api_key" not in inspect.signature(run_research_pipeline).parameters:
    # Refresh cached submodules if Streamlit hot-reloaded app.py in an older process
    for _mod_name in ("schemas", "storage", "tools", "agents", "evals", "pipeline"):
        _mod = importlib.import_module(_mod_name)
        importlib.reload(_mod)
    run_research_pipeline = _pipeline_mod.run_research_pipeline

ARXIV_CATEGORIES = {
    "cs.AI": "cs.AI — Artificial Intelligence",
    "cs.LG": "cs.LG — Machine Learning",
    "cs.CL": "cs.CL — Computation & Language (NLP)",
    "cs.CV": "cs.CV — Computer Vision",
    "cs.RO": "cs.RO — Robotics",
    "cs.NE": "cs.NE — Neural & Evolutionary",
}

st.set_page_config(
    page_title="AIBUZZ · AI Research Newsletter",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Mono:wght@300;400;500&family=DM+Sans:ital,wght@0,300;0,400;0,500;1,300&display=swap');

html, body, [class*="css"] {
    font-family: 'DM Sans', sans-serif;
    color: #e8e4dc;
}
.stApp {
    background: #0a0a0f;
    background-image:
        radial-gradient(ellipse 80% 50% at 20% -10%, rgba(0, 229, 255, 0.12) 0%, transparent 60%),
        radial-gradient(ellipse 60% 40% at 80% 110%, rgba(184, 0, 255, 0.08) 0%, transparent 55%);
}
#MainMenu, footer { visibility: hidden; }
.block-container { padding: 2rem 3rem 4rem; max-width: 1220px; }

.hero { text-align: center; padding: 2.5rem 0 1.8rem; }
.hero-eyebrow {
    font-family: 'DM Mono', monospace;
    font-size: 0.72rem;
    font-weight: 500;
    letter-spacing: 0.25em;
    text-transform: uppercase;
    color: #00e5ff;
    margin-bottom: 0.8rem;
}
.hero h1 {
    font-family: 'Syne', sans-serif;
    font-size: clamp(2.6rem, 5.5vw, 4.5rem);
    font-weight: 800;
    line-height: 1.0;
    letter-spacing: -0.03em;
    color: #f0ebe0;
    margin: 0 0 0.8rem;
}
.hero h1 span { color: #00e5ff; }
.hero-sub {
    font-size: 1rem;
    font-weight: 300;
    color: #a09890;
    max-width: 580px;
    margin: 0 auto;
    line-height: 1.6;
}
.provider-pill {
    display: inline-block;
    margin-top: 1rem;
    padding: 0.3rem 0.9rem;
    border-radius: 999px;
    font-family: 'DM Mono', monospace;
    font-size: 0.72rem;
    color: #00e5ff;
    background: rgba(0, 229, 255, 0.08);
    border: 1px solid rgba(0, 229, 255, 0.25);
}
.divider {
    height: 1px;
    background: linear-gradient(90deg, transparent, rgba(0, 229, 255, 0.3), transparent);
    margin: 1.6rem 0;
}
.step-card {
    background: rgba(255,255,255,0.03);
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 14px;
    padding: 1.1rem 1.4rem;
    margin-bottom: 0.9rem;
    position: relative;
}
.step-card.active {
    border-color: rgba(0, 229, 255, 0.45);
    background: rgba(0, 229, 255, 0.05);
}
.step-card.done {
    border-color: rgba(80,200,120,0.35);
    background: rgba(80,200,120,0.04);
}
.step-card.error {
    border-color: rgba(255,90,90,0.45);
    background: rgba(255,90,90,0.05);
}
.step-header { display: flex; align-items: center; gap: 0.8rem; }
.step-num { font-family: 'DM Mono', monospace; font-size: 0.68rem; color: #00e5ff; opacity: 0.8; }
.step-title { font-family: 'Syne', sans-serif; font-size: 0.95rem; font-weight: 700; color: #f0ebe0; }
.step-status { margin-left: auto; font-family: 'DM Mono', monospace; font-size: 0.68rem; }
.status-waiting { color: #666; }
.status-running { color: #00e5ff; }
.status-done { color: #50c878; }
.status-error { color: #ff6b6b; }
.step-desc { font-size: 0.82rem; color: #9a928a; margin-top: 0.35rem; }

.report-panel {
    background: rgba(255,255,255,0.025);
    border: 1px solid rgba(0, 229, 255, 0.2);
    border-radius: 16px;
    padding: 1.8rem 2.2rem;
    margin-top: 1rem;
}
.feedback-panel {
    background: rgba(255,255,255,0.025);
    border: 1px solid rgba(80,200,120,0.22);
    border-radius: 16px;
    padding: 1.6rem 2rem;
    margin-top: 1rem;
}
.panel-label {
    font-family: 'DM Mono', monospace;
    font-size: 0.7rem;
    letter-spacing: 0.2em;
    text-transform: uppercase;
    margin-bottom: 1rem;
    padding-bottom: 0.6rem;
}
.panel-label.cyan { color: #00e5ff; border-bottom: 1px solid rgba(0, 229, 255, 0.15); }
.panel-label.green { color: #50c878; border-bottom: 1px solid rgba(80,200,120,0.15); }
.section-heading {
    font-family: 'Syne', sans-serif;
    font-size: 1.25rem;
    font-weight: 700;
    color: #f0ebe0;
    margin: 0.5rem 0 1rem;
}
.notice {
    font-family: 'DM Mono', monospace;
    font-size: 0.72rem;
    color: #605850;
    text-align: center;
    margin-top: 3rem;
}
</style>
""", unsafe_allow_html=True)


def render_step_card(num: str, title: str, state: str, desc: str) -> str:
    status_map = {
        "waiting": ("WAITING", "status-waiting"),
        "running": ("● RUNNING", "status-running"),
        "done": ("✓ DONE", "status-done"),
        "error": ("✕ ERROR", "status-error"),
    }
    label, cls = status_map.get(state, ("", ""))
    card_cls = {"running": "active", "done": "done", "error": "error"}.get(state, "")
    return f"""
    <div class="step-card {card_cls}">
        <div class="step-header">
            <span class="step-num">{html.escape(num)}</span>
            <span class="step-title">{html.escape(title)}</span>
            <span class="step-status {cls}">{label}</span>
        </div>
        <div class="step-desc">{html.escape(desc)}</div>
    </div>
    """


def _default_step_states() -> dict[str, tuple[str, str]]:
    return {
        "search": ("waiting", "Fetches papers matching selected arXiv categories & keyword"),
        "reader": ("waiting", "Scrapes all papers in parallel (ThreadPoolExecutor + SQLite cache)"),
        "writer": ("waiting", "Produces Pydantic-validated structured summaries"),
        "critic": ("waiting", "Scores report & loops back to Writer if below threshold"),
        "evals": ("waiting", "Runs numerical faithfulness check + LLM-as-judge rubric"),
    }


if "step_states" not in st.session_state:
    st.session_state.step_states = _default_step_states()
if "last_output" not in st.session_state:
    st.session_state.last_output = None

# ── Sidebar: Provider & Archive ──────────────────────────────────────────────
with st.sidebar:
    st.header("Configuration")
    env_provider = os.getenv("LLM_PROVIDER", "ollama").lower()
    default_idx = SUPPORTED_PROVIDERS.index(env_provider) if env_provider in SUPPORTED_PROVIDERS else 0
    selected_provider = st.selectbox(
        "LLM Provider",
        options=list(SUPPORTED_PROVIDERS),
        index=default_idx,
        help="Configured via LLM_PROVIDER env var; switch here if API keys are set.",
    )
    custom_api_key = st.text_input(
        "API Key Override (optional)",
        type="password",
        help="Leave blank to use server/.env Secrets; only needed if overriding the selected cloud key.",
    )
    score_threshold = st.slider("Critic Quality Gate (1–10)", min_value=5, max_value=10, value=8)
    max_iterations = st.slider("Max Critic Rewrite Loops", min_value=1, max_value=3, value=2)
    use_cache = st.checkbox("Use SQLite paper cache (24h TTL)", value=True)

    st.divider()
    st.subheader("Past Newsletters")
    past_runs = list_newsletter_runs(limit=10)
    if past_runs:
        run_labels = {
            f"#{r['id']} · {r['topic'][:26]} ({r['critic_score']}/10)": r
            for r in past_runs
        }
        chosen_label = st.selectbox("Load archived run", ["— Current session —"] + list(run_labels.keys()))
        if chosen_label != "— Current session —":
            archived = run_labels[chosen_label]
            eval_json = json.loads(archived["eval_json"])
            report_json = json.loads(archived["report_json"])
            st.session_state.last_output = {
                "run_id": archived["id"],
                "topic": archived["topic"],
                "provider": archived["provider"],
                "model": archived["model"],
                "papers": [],
                "report": report_json,
                "report_markdown": archived["report_markdown"],
                "report_html": render_newsletter_html(NewsletterReport.model_validate(report_json)),
                "critic": {"score": archived["critic_score"]},
                "critic_markdown": f"**Archived Score:** {archived['critic_score']}/10 (Iterations: {archived['iterations']})",
                "revision_history": [],
                "faithfulness": eval_json.get("faithfulness", {}),
                "judge": eval_json.get("judge", {}),
            }
    else:
        st.caption("No archived runs yet.")

active_provider, active_model = get_llm_config(selected_provider)

# ── Hero ─────────────────────────────────────────────────────────────────────
st.markdown(
    f"""
    <div class="hero">
        <div class="hero-eyebrow">AIBUZZ · Multi-Agent Research System</div>
        <h1>AI<span>BUZZ</span></h1>
        <p class="hero-sub">
            Fetch, read in parallel, summarize with structured validation, critique in an iterative loop, and evaluate arXiv AI research papers.
        </p>
        <div class="provider-pill">Provider: {html.escape(active_provider)} · Model: {html.escape(active_model)}</div>
    </div>
    <div class="divider"></div>
    """,
    unsafe_allow_html=True,
)

# ── Main Layout: Controls Left, Pipeline Status Right ────────────────────────
col_input, col_spacer, col_pipeline = st.columns([5, 0.4, 4.2])

with col_input:
    st.markdown('<div class="section-heading">Research Controls</div>', unsafe_allow_html=True)
    selected_categories = st.multiselect(
        "arXiv Categories",
        options=list(ARXIV_CATEGORIES.keys()),
        default=["cs.AI", "cs.LG"],
        format_func=lambda c: ARXIV_CATEGORIES[c],
    )
    keyword = st.text_input(
        "Keyword / Topic Filter (optional)",
        placeholder="e.g., reasoning, agents, RAG, diffusion, quantization",
    )
    paper_count = st.slider("Number of Papers", min_value=1, max_value=8, value=5)
    run_btn = st.button("⚡ Generate Curated Newsletter", use_container_width=True, type="primary")

with col_pipeline:
    st.markdown('<div class="section-heading">Agent Pipeline</div>', unsafe_allow_html=True)
    pipeline_placeholder = st.empty()

    def draw_pipeline_cards(states: dict[str, tuple[str, str]]) -> None:
        cards_html = "".join([
            render_step_card("01", "Search Agent (arXiv API)", *states["search"]),
            render_step_card("02", "Parallel Reader (ThreadPool + Cache)", *states["reader"]),
            render_step_card("03", "Writer Chain (Pydantic JSON)", *states["writer"]),
            render_step_card("04", "Critic Loop (Quality Gate)", *states["critic"]),
            render_step_card("05", "Evals (Faithfulness + Judge)", *states["evals"]),
        ])
        pipeline_placeholder.markdown(cards_html, unsafe_allow_html=True)

    draw_pipeline_cards(st.session_state.step_states)

# ── Execute Pipeline ─────────────────────────────────────────────────────────
if run_btn:
    if not selected_categories:
        st.warning("Please select at least one arXiv category.")
    else:
        topic_label = keyword.strip() if keyword.strip() else f"Latest {', '.join(selected_categories)} Research"
        live_states = _default_step_states()
        draw_pipeline_cards(live_states)

        with st.status("Running AIBUZZ multi-agent pipeline…", expanded=True) as status_box:
            def on_progress(step: str, state: str, detail: str) -> None:
                live_states[step] = (state, detail)
                st.session_state.step_states = dict(live_states)
                draw_pipeline_cards(live_states)
                status_box.write(f"**[{step.upper()}]** {detail}")

            try:
                pipeline_kwargs = {
                    "topic": topic_label,
                    "categories": selected_categories,
                    "keyword": keyword,
                    "paper_count": paper_count,
                    "provider": selected_provider,
                    "score_threshold": score_threshold,
                    "max_iterations": max_iterations,
                    "use_cache": use_cache,
                    "on_progress": on_progress,
                }
                if custom_api_key.strip():
                    pipeline_kwargs["api_key"] = custom_api_key.strip()
                output = run_research_pipeline(**pipeline_kwargs)
                st.session_state.last_output = output
                status_box.update(label="Newsletter generated and evaluated!", state="complete", expanded=False)
            except Exception as exc:
                for k, (st_val, msg) in live_states.items():
                    if st_val == "running":
                        live_states[k] = ("error", str(exc))
                st.session_state.step_states = dict(live_states)
                draw_pipeline_cards(live_states)
                status_box.update(label="Pipeline failed", state="error", expanded=True)
                st.error(f"Pipeline error: {exc}")

# ── Results Display ──────────────────────────────────────────────────────────
out = st.session_state.last_output
if out:
    st.markdown('<div class="divider"></div>', unsafe_allow_html=True)

    # Top Eval Metrics Strip
    faith = out.get("faithfulness", {})
    judge = out.get("judge", {})
    rev_history = out.get("revision_history", [])
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Critic Score", f"{out.get('critic', {}).get('score', 0)}/10", delta=f"{len(rev_history) or 1} pass(es)")
    m2.metric(
        "Faithfulness",
        f"{faith.get('score', 1.0):.0%}",
        delta=f"{faith.get('grounded_numbers', 0)}/{faith.get('total_numbers_checked', 0)} numbers",
    )
    m3.metric("LLM Judge Overall", f"{judge.get('overall_score', 0.0):.1f}/10")
    m4.metric("Provider", out.get("provider", active_provider), delta=out.get("model", active_model))

    # Newsletter Output + Downloads
    st.markdown('<div class="report-panel"><div class="panel-label cyan">📝 AIBUZZ AI Newsletter</div>', unsafe_allow_html=True)
    st.markdown(out["report_markdown"])
    st.markdown("</div>", unsafe_allow_html=True)

    dl1, dl2, dl3 = st.columns(3)
    ts = int(time.time())
    dl1.download_button(
        "⬇ Download Markdown (.md)",
        data=out["report_markdown"],
        file_name=f"aibuzz_newsletter_{ts}.md",
        mime="text/markdown",
        use_container_width=True,
    )
    dl2.download_button(
        "⬇ Download Printable HTML (.html)",
        data=out["report_html"],
        file_name=f"aibuzz_newsletter_{ts}.html",
        mime="text/html",
        use_container_width=True,
    )
    dl3.download_button(
        "⬇ Download Structured JSON (.json)",
        data=json.dumps(out["report"], indent=2),
        file_name=f"aibuzz_newsletter_{ts}.json",
        mime="application/json",
        use_container_width=True,
    )

    # Critic & Eval Details
    c_col, e_col = st.columns(2)
    with c_col:
        st.markdown('<div class="feedback-panel"><div class="panel-label green">🧐 Critic Loop & Feedback</div>', unsafe_allow_html=True)
        st.markdown(out.get("critic_markdown", ""))
        if len(rev_history) > 1:
            scores_str = " → ".join(f"v{h['iteration']}: {h['score']}/10" for h in rev_history)
            st.caption(f"Score progression: {scores_str}")
        st.markdown("</div>", unsafe_allow_html=True)

    with e_col:
        st.markdown('<div class="feedback-panel"><div class="panel-label green">📊 Automated Evals</div>', unsafe_allow_html=True)
        if judge:
            st.markdown(
                f"- **Clarity:** {judge.get('clarity', '-')}/5\n"
                f"- **Accuracy / Grounding:** {judge.get('accuracy_grounding', '-')}/5\n"
                f"- **Technical Depth:** {judge.get('technical_depth', '-')}/5\n"
                f"- **Actionability:** {judge.get('actionability', '-')}/5\n\n"
                f"**Judge Rationale:** {judge.get('rationale', '')}"
            )
        ungrounded = faith.get("ungrounded_claims", [])
        if ungrounded:
            st.warning("Ungrounded numbers detected:\n- " + "\n- ".join(ungrounded))
        else:
            st.success("All quantitative claims in Results matched source text.")
        st.markdown("</div>", unsafe_allow_html=True)

    # Raw Paper Sources (standard st.markdown prevents raw HTML execution without double-escaping)
    if out.get("papers"):
        with st.expander("🔍 Source Papers & Scraping Mode", expanded=False):
            for idx, p in enumerate(out["papers"], start=1):
                cache_tag = " · cached" if p.get("from_cache") else ""
                st.markdown(
                    f"**{idx}. {p['title']}** (`{p['arxiv_id']}` · source: `{p['content_source']}`{cache_tag})"
                )
                st.text(p["scraped_content"][:800])

st.markdown(
    '<div class="notice">AIBUZZ · Multi-Agent Research Pipeline · Streamlit + LangChain + SQLite</div>',
    unsafe_allow_html=True,
)
