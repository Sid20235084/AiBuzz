from langchain.tools import tool
import requests
from bs4 import BeautifulSoup
import os
from dotenv import load_dotenv

load_dotenv()


@tool
def scrape_url(url: str) -> str:
    """Scrape and return clean text content from a given URL for deeper reading."""
    try:
        resp = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer"]):
            tag.decompose()
        return soup.get_text(separator=" ", strip=True)[:3000]
    except Exception as e:
        return f"Could not scrape URL: {str(e)}"


@tool
def fetch_latest_ai_papers(query: str = "cs.AI") -> str:
    """Fetch the 5 latest research papers from arXiv. Returns titles, authors, links, and abstracts."""
    url = "http://export.arxiv.org/api/query?search_query=cat:cs.AI+OR+cat:cs.LG&sortBy=submittedDate&sortOrder=descending&max_results=5"
    try:
        resp = requests.get(url, timeout=10)
        soup = BeautifulSoup(resp.content, "xml")
        entries = soup.find_all("entry")
        out = []
        for e in entries:
            title_node = e.find("title")
            title = title_node.get_text().replace("\n", " ").strip() if title_node else "Unknown Title"
            summary_node = e.find("summary")
            summary = summary_node.get_text().replace("\n", " ").strip() if summary_node else "No Abstract available."
            authors = [a.find("name").get_text().strip() for a in e.find_all("author") if a.find("name")]
            link_tag = e.find("link", rel="alternate")
            if not link_tag:
                link_tag = e.find("link", title="pdf")
            link = link_tag["href"] if link_tag else (e.find("id").get_text().strip() if e.find("id") else "")
            pdf_tag = e.find("link", title="pdf")
            pdf_link = pdf_tag["href"] if pdf_tag else ""
            # Derive full HTML version link from the abstract link (abs → html)
            html_link = link.replace("/abs/", "/html/") if "/abs/" in link else ""
            out.append(
                f"Title: {title}\n"
                f"Authors: {', '.join(authors)}\n"
                f"Link: {link}\n"
                f"HTML Link: {html_link}\n"
                f"PDF Link: {pdf_link}\n"
                f"Abstract: {summary}\n"
            )

        return "\n----\n".join(out)
    except Exception as e:
        return f"Error fetching papers: {str(e)}"
