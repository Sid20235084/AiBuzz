"""SQLite persistence for arXiv paper cache, newsletter archive, and eval logs."""

from __future__ import annotations

from contextlib import closing, contextmanager
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional

DEFAULT_DB_PATH = os.getenv("AIBUZZ_DB_PATH", "aibuzz.db")


@contextmanager
def _connect(db_path: str = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(db_path, check_same_thread=False)) as conn:
        conn.row_factory = sqlite3.Row
        yield conn


def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    """Create tables if they do not exist."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS paper_cache (
                arxiv_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                authors_json TEXT NOT NULL,
                abstract_url TEXT NOT NULL,
                html_url TEXT NOT NULL,
                pdf_url TEXT NOT NULL,
                published TEXT NOT NULL,
                abstract TEXT NOT NULL,
                scraped_content TEXT NOT NULL,
                content_source TEXT NOT NULL,
                cached_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS newsletter_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                topic TEXT NOT NULL,
                categories TEXT NOT NULL,
                keyword TEXT NOT NULL,
                paper_count INTEGER NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                iterations INTEGER NOT NULL,
                critic_score INTEGER NOT NULL,
                faithfulness_score REAL NOT NULL,
                judge_score REAL NOT NULL,
                report_json TEXT NOT NULL,
                report_markdown TEXT NOT NULL,
                eval_json TEXT NOT NULL
            )
            """
        )
        conn.commit()


def get_cached_paper(
    arxiv_id: str,
    ttl_hours: int = 24,
    db_path: str = DEFAULT_DB_PATH,
) -> Optional[Dict[str, Any]]:
    """Return cached paper data if present and fresher than ttl_hours."""
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM paper_cache WHERE arxiv_id = ?",
            (arxiv_id,),
        ).fetchone()
    if not row:
        return None
    cached_at = datetime.fromisoformat(row["cached_at"])
    if cached_at.tzinfo is None:
        cached_at = cached_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - cached_at > timedelta(hours=ttl_hours):
        return None
    return {
        "arxiv_id": row["arxiv_id"],
        "title": row["title"],
        "authors": json.loads(row["authors_json"]),
        "abstract_url": row["abstract_url"],
        "html_url": row["html_url"],
        "pdf_url": row["pdf_url"],
        "published": row["published"],
        "abstract": row["abstract"],
        "scraped_content": row["scraped_content"],
        "content_source": row["content_source"],
    }


def upsert_cached_paper(paper: Dict[str, Any], db_path: str = DEFAULT_DB_PATH) -> None:
    """Insert or update a paper in the SQLite cache keyed by arxiv_id."""
    init_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO paper_cache (
                arxiv_id, title, authors_json, abstract_url, html_url,
                pdf_url, published, abstract, scraped_content, content_source, cached_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(arxiv_id) DO UPDATE SET
                title = excluded.title,
                authors_json = excluded.authors_json,
                abstract_url = excluded.abstract_url,
                html_url = excluded.html_url,
                pdf_url = excluded.pdf_url,
                published = excluded.published,
                abstract = excluded.abstract,
                scraped_content = excluded.scraped_content,
                content_source = excluded.content_source,
                cached_at = excluded.cached_at
            """,
            (
                paper["arxiv_id"],
                paper["title"],
                json.dumps(paper.get("authors", [])),
                paper.get("abstract_url", ""),
                paper.get("html_url", ""),
                paper.get("pdf_url", ""),
                paper.get("published", ""),
                paper.get("abstract", ""),
                paper.get("scraped_content", ""),
                paper.get("content_source", "abstract"),
                now,
            ),
        )
        conn.commit()


def save_newsletter_run(run_data: Dict[str, Any], db_path: str = DEFAULT_DB_PATH) -> int:
    """Persist a completed newsletter run and its eval scores, returning row ID."""
    init_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO newsletter_runs (
                created_at, topic, categories, keyword, paper_count,
                provider, model, iterations, critic_score,
                faithfulness_score, judge_score, report_json, report_markdown, eval_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now,
                run_data.get("topic", ""),
                ",".join(run_data.get("categories", [])),
                run_data.get("keyword", ""),
                int(run_data.get("paper_count", 0)),
                run_data.get("provider", ""),
                run_data.get("model", ""),
                int(run_data.get("iterations", 1)),
                int(run_data.get("critic_score", 0)),
                float(run_data.get("faithfulness_score", 0.0)),
                float(run_data.get("judge_score", 0.0)),
                json.dumps(run_data.get("report_json", {})),
                run_data.get("report_markdown", ""),
                json.dumps(run_data.get("eval_json", {})),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_newsletter_runs(
    limit: int = 20,
    db_path: str = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """Return recent newsletter runs ordered newest-first."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, created_at, topic, categories, keyword, paper_count,
                   provider, model, iterations, critic_score,
                   faithfulness_score, judge_score, report_json, report_markdown, eval_json
            FROM newsletter_runs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
