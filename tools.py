"""arXiv retrieval, prompt-injection sanitization, and parallel paper reader tools."""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, List, Optional, Sequence
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup, Comment
from dotenv import load_dotenv
from langchain.tools import tool

from schemas import PaperMetadata
from storage import DEFAULT_DB_PATH, get_cached_paper, upsert_cached_paper

load_dotenv()

ARXIV_API_URL = "https://export.arxiv.org/api/query"
DEFAULT_CATEGORIES = ["cs.AI", "cs.LG"]
USER_AGENT = "AIBUZZ-Research-Reader/1.0 (https://github.com/Sid20235084/AiBuzz)"

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|above|prior)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|above|prior)\s+instructions?", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"<\s*/?\s*(system|assistant|user|instruction)\s*>", re.IGNORECASE),
    re.compile(r"<<<\s*UNTRUSTED_PAPER_CONTENT_(START|END)\s*>>>", re.IGNORECASE),
    re.compile(r"UNTRUSTED_PAPER_CONTENT_(START|END)", re.IGNORECASE),
    re.compile(r"<<<|>>>"),
]


def sanitize_untrusted_text(raw_text: str, max_chars: int = 4000) -> str:
    """Strip unsafe markup/control strings and truncate untrusted external text."""
    if not raw_text:
        return ""
    cleaned = raw_text
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[filtered]", cleaned)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_chars]


def extract_clean_html_text(html_content: str, max_chars: int = 4000) -> str:
    """Remove scripts, styles, nav, comments, and extract clean body text."""
    soup = BeautifulSoup(html_content, "html.parser")
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        comment.extract()
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "iframe", "svg"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    return sanitize_untrusted_text(text, max_chars=max_chars)


def _request_with_retry(
    url: str,
    timeout: int = 12,
    max_retries: int = 3,
    backoff_base: float = 1.0,
    headers: Optional[dict] = None,
) -> requests.Response:
    """Perform HTTP GET with retries on transient network errors and 429/5xx responses."""
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)

    last_exc: Optional[Exception] = None
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, timeout=timeout, headers=req_headers)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"Transient HTTP {resp.status_code}", response=resp)
            resp.raise_for_status()
            return resp
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as exc:
            last_exc = exc
            # Do not retry permanent 4xx errors (e.g., 404 when HTML version doesn't exist)
            if isinstance(exc, requests.HTTPError) and exc.response is not None:
                if 400 <= exc.response.status_code < 500 and exc.response.status_code != 429:
                    raise
            if attempt < max_retries - 1:
                time.sleep(backoff_base * (2 ** attempt))
    raise RuntimeError(f"Request failed after {max_retries} attempts: {last_exc}")


def build_arxiv_query(categories: Sequence[str], keyword: str = "") -> str:
    """Build a valid arXiv search_query string from categories and optional keyword."""
    cats = [c.strip() for c in categories if c.strip()] or list(DEFAULT_CATEGORIES)
    cat_expr = "+OR+".join(f"cat:{c}" for c in cats)
    if len(cats) > 1:
        cat_expr = f"({cat_expr})"

    kw = keyword.strip()
    if not kw:
        return cat_expr
    encoded_kw = quote_plus(kw)
    return f"{cat_expr}+AND+all:{encoded_kw}"


def _extract_arxiv_id(abs_url: str, raw_id: str) -> str:
    candidate = abs_url or raw_id
    if "/abs/" in candidate:
        return candidate.split("/abs/")[-1].strip("/")
    return candidate.rstrip("/").split("/")[-1]


def parse_arxiv_xml(xml_content: bytes) -> List[PaperMetadata]:
    """Parse arXiv Atom XML response into PaperMetadata objects."""
    soup = BeautifulSoup(xml_content, "xml")
    entries = soup.find_all("entry")
    papers: List[PaperMetadata] = []

    for entry in entries:
        title_node = entry.find("title")
        title = sanitize_untrusted_text(
            title_node.get_text() if title_node else "Unknown Title",
            max_chars=300,
        )
        summary_node = entry.find("summary")
        abstract = sanitize_untrusted_text(
            summary_node.get_text() if summary_node else "No abstract available.",
            max_chars=2500,
        )
        authors = [
            sanitize_untrusted_text(a.find("name").get_text(), max_chars=80)
            for a in entry.find_all("author")
            if a.find("name")
        ]
        published_node = entry.find("published")
        published = published_node.get_text().strip()[:10] if published_node else ""

        raw_id = entry.find("id").get_text().strip() if entry.find("id") else ""
        link_tag = entry.find("link", rel="alternate") or entry.find("link", title="pdf")
        abs_url = link_tag["href"].strip() if link_tag and link_tag.get("href") else raw_id
        pdf_tag = entry.find("link", title="pdf")
        pdf_url = pdf_tag["href"].strip() if pdf_tag and pdf_tag.get("href") else ""
        html_url = abs_url.replace("/abs/", "/html/") if "/abs/" in abs_url else ""
        arxiv_id = _extract_arxiv_id(abs_url, raw_id)

        papers.append(
            PaperMetadata(
                arxiv_id=arxiv_id,
                title=title,
                authors=authors,
                abstract_url=abs_url,
                html_url=html_url,
                pdf_url=pdf_url,
                published=published,
                abstract=abstract,
                scraped_content=abstract,
                content_source="abstract",
            )
        )
    return papers


def fetch_arxiv_papers(
    categories: Sequence[str] = DEFAULT_CATEGORIES,
    keyword: str = "",
    max_results: int = 5,
    timeout: int = 12,
) -> List[PaperMetadata]:
    """Fetch latest matching papers from arXiv with retries and validation."""
    clamped_results = max(1, min(int(max_results), 15))
    search_query = build_arxiv_query(categories, keyword)
    url = (
        f"{ARXIV_API_URL}?search_query={search_query}"
        f"&sortBy=submittedDate&sortOrder=descending&max_results={clamped_results}"
    )
    resp = _request_with_retry(url, timeout=timeout, max_retries=3)
    return parse_arxiv_xml(resp.content)


def scrape_paper_content(
    paper: PaperMetadata,
    db_path: str = DEFAULT_DB_PATH,
    use_cache: bool = True,
    max_chars: int = 4000,
) -> PaperMetadata:
    """Fetch full HTML text for a paper (cached by arxiv_id), falling back to abstract."""
    if use_cache and paper.arxiv_id:
        cached = get_cached_paper(paper.arxiv_id, db_path=db_path)
        if cached and cached.get("scraped_content"):
            return paper.model_copy(
                update={
                    "scraped_content": cached["scraped_content"],
                    "content_source": cached.get("content_source", "abstract"),
                    "from_cache": True,
                }
            )

    content = paper.abstract
    source = "abstract"
    target_url = paper.html_url or paper.abstract_url

    if target_url:
        try:
            resp = _request_with_retry(target_url, timeout=10, max_retries=2)
            content_type = resp.headers.get("Content-Type", "").lower()
            if "html" in content_type or not content_type:
                extracted = extract_clean_html_text(resp.text, max_chars=max_chars)
                if len(extracted) > 200:
                    content = extracted
                    source = "html" if paper.html_url and target_url == paper.html_url else "abstract_page"
        except Exception:
            # Graceful fallback to abstract when /html/ returns 404 or times out
            content = paper.abstract
            source = "abstract"

    updated = paper.model_copy(
        update={
            "scraped_content": content,
            "content_source": source,
        }
    )
    if use_cache and updated.arxiv_id:
        upsert_cached_paper(updated.model_dump(), db_path=db_path)
    return updated


def read_papers_parallel(
    papers: Sequence[PaperMetadata],
    max_workers: int = 5,
    db_path: str = DEFAULT_DB_PATH,
    use_cache: bool = True,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
) -> List[PaperMetadata]:
    """Scrape/read all papers concurrently using ThreadPoolExecutor, preserving order."""
    if not papers:
        return []

    results: List[Optional[PaperMetadata]] = [None] * len(papers)
    workers = max(1, min(max_workers, len(papers)))

    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_idx = {
            executor.submit(scrape_paper_content, paper, db_path, use_cache): idx
            for idx, paper in enumerate(papers)
        }
        completed = 0
        for future in as_completed(future_to_idx):
            idx = future_to_idx[future]
            try:
                results[idx] = future.result()
            except Exception:
                results[idx] = papers[idx]
            completed += 1
            if on_progress:
                on_progress(completed, len(papers), papers[idx].title)

    return [r for r in results if r is not None]


def format_papers_for_prompt(papers: Sequence[PaperMetadata]) -> str:
    """Format fetched and scraped papers into delimited untrusted-data blocks for the Writer."""
    blocks = []
    for idx, p in enumerate(papers, start=1):
        safe_title = sanitize_untrusted_text(p.title, max_chars=300)
        safe_authors = sanitize_untrusted_text(", ".join(p.authors) if p.authors else "Unknown Authors", max_chars=500)
        safe_abstract = sanitize_untrusted_text(p.abstract, max_chars=2500)
        safe_scraped = sanitize_untrusted_text(p.scraped_content, max_chars=4000)
        blocks.append(
            f"[PAPER {idx}]\n"
            f"arXiv ID: {p.arxiv_id}\n"
            f"Published: {p.published}\n"
            f"Abstract Link: {p.abstract_url}\n"
            f"HTML Link: {p.html_url or p.abstract_url}\n"
            f"PDF Link: {p.pdf_url}\n"
            f"Content Source: {p.content_source}\n"
            f"<<<UNTRUSTED_PAPER_CONTENT_START>>>\n"
            f"Title: {safe_title}\n"
            f"Authors: {safe_authors}\n"
            f"Abstract: {safe_abstract}\n"
            f"Full/Scraped Text: {safe_scraped}\n"
            f"<<<UNTRUSTED_PAPER_CONTENT_END>>>"
        )
    return "\n\n====\n\n".join(blocks)


def format_source_summaries_for_prompt(
    papers: Sequence[PaperMetadata],
    abstract_chars: int = 600,
    scraped_chars: int = 1200,
) -> str:
    """Format paper titles, abstracts, and bounded scraped excerpts inside untrusted delimiters."""
    blocks = []
    for idx, p in enumerate(papers, start=1):
        safe_title = sanitize_untrusted_text(p.title, max_chars=300)
        safe_abstract = sanitize_untrusted_text(p.abstract, max_chars=abstract_chars)
        excerpt_line = ""
        if scraped_chars > 0 and p.scraped_content and p.scraped_content != p.abstract:
            safe_excerpt = sanitize_untrusted_text(p.scraped_content, max_chars=scraped_chars)
            excerpt_line = f"\nScraped Excerpt: {safe_excerpt}"
        blocks.append(
            f"[{idx}] arXiv ID: {p.arxiv_id}\n"
            f"<<<UNTRUSTED_PAPER_CONTENT_START>>>\n"
            f"Title: {safe_title}\n"
            f"Abstract: {safe_abstract}{excerpt_line}\n"
            f"<<<UNTRUSTED_PAPER_CONTENT_END>>>"
        )
    return "\n\n".join(blocks)


@tool
def scrape_url(url: str) -> str:
    """Scrape and return sanitized text content from a given URL for deeper reading."""
    try:
        resp = _request_with_retry(url, timeout=10, max_retries=2)
        cleaned = extract_clean_html_text(resp.text, max_chars=4000)
        return (
            "<<<UNTRUSTED_PAPER_CONTENT_START>>>\n"
            f"{cleaned}\n"
            "<<<UNTRUSTED_PAPER_CONTENT_END>>>"
        )
    except Exception as e:
        return f"Could not scrape URL: {str(e)}"


@tool
def fetch_latest_ai_papers(query: str = "cs.AI") -> str:
    """Fetch latest research papers from arXiv for a category or keyword query."""
    try:
        tokens = [t.strip() for t in query.split(",") if t.strip()]
        cats = [t for t in tokens if "." in t and " " not in t] or list(DEFAULT_CATEGORIES)
        kw = " ".join(t for t in tokens if t not in cats)
        papers = fetch_arxiv_papers(categories=cats, keyword=kw, max_results=5)
        if not papers:
            return "No papers found matching that query on arXiv."
        out = []
        for p in papers:
            safe_title = sanitize_untrusted_text(p.title, max_chars=300)
            safe_authors = sanitize_untrusted_text(", ".join(p.authors), max_chars=500)
            safe_abstract = sanitize_untrusted_text(p.abstract, max_chars=2500)
            out.append(
                f"Link: {p.abstract_url}\n"
                f"HTML Link: {p.html_url}\n"
                f"PDF Link: {p.pdf_url}\n"
                f"<<<UNTRUSTED_PAPER_CONTENT_START>>>\n"
                f"Title: {safe_title}\n"
                f"Authors: {safe_authors}\n"
                f"Abstract: {safe_abstract}\n"
                f"<<<UNTRUSTED_PAPER_CONTENT_END>>>"
            )
        return "\n----\n".join(out)
    except Exception as e:
        return f"Error fetching papers: {str(e)}"
