"""
news_fetcher.py — RSS aggregation and article pool builder for 3AI Real.

Fetches AI news from multiple RSS sources, filters to the last 24 hours,
deduplicates, scores by relevance, and returns the top articles for Claude.
"""

import logging
import time
from datetime import datetime, timedelta, timezone

import feedparser
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

RSS_SOURCES = {
    "TechCrunch AI":       "https://techcrunch.com/category/artificial-intelligence/feed/",
    "TechCrunch M&A":      "https://techcrunch.com/category/mergers-acquisitions/feed/",
    "TechCrunch Startups": "https://techcrunch.com/category/startups/feed/",
    "The Verge AI":        "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "VentureBeat AI":      "https://venturebeat.com/category/ai/feed/",
    "MIT Tech Review":     "https://www.technologyreview.com/topic/artificial-intelligence/feed",
    "Hugging Face":        "https://huggingface.co/blog/feed.xml",
    "Ars Technica":        "https://feeds.arstechnica.com/arstechnica/index",
    "Hacker News Best":    "https://hnrss.org/best",
    "Indie Hackers":       "https://www.indiehackers.com/feed.rss",
    "WIRED AI":            "https://www.wired.com/feed/tag/ai/latest/rss",
    "Reuters Tech":        "https://feeds.reuters.com/reuters/technologyNews",
}

# Keywords that indicate AI relevance — scored by presence in title/summary
RELEVANCE_KEYWORDS = [
    "llm", "gpt", "claude", "gemini", "llama", "mistral", "model", "ai", "artificial intelligence",
    "machine learning", "neural", "agent", "autonomous", "openai", "anthropic", "google deepmind",
    "regulation", "policy", "billion", "funding", "acquisition", "open source", "benchmark",
    "inference", "training", "fine-tuning", "rag", "multimodal", "safety", "alignment",
    "deployment", "enterprise", "copilot", "automation", "robotics",
    # M&A / deals
    "merger", "deal", "buyout", "valuation", "ipo", "funding round", "series a", "series b",
    "acquires", "acquired", "acquisition",
    # Founder / startup
    "founder", "startup", "bootstrapped", "solo founder", "saas", "indie hacker",
    "product hunt", "side project", "mrr", "arr", "churn",
]

# Title keywords that boost score significantly (production deployments, real impact)
HIGH_VALUE_KEYWORDS = [
    "deployed", "launches", "ships", "raises", "acquires", "bans", "regulation",
    "billion", "million", "outperforms", "beats", "surpasses", "production",
    "acquisition", "merger", "funding round", "valuation", "ipo",
    "founder", "bootstrapped", "saas",
]

FETCH_TIMEOUT = 10  # seconds per feed/article


def _parse_entry_datetime(entry: dict) -> datetime | None:
    """
    Extract publish datetime from a feedparser entry as UTC-aware datetime.
    Falls back through published_parsed → updated_parsed → None.
    """
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        ts = entry.get(attr)
        if ts:
            try:
                # feedparser returns time.struct_time in UTC
                return datetime.fromtimestamp(time.mktime(ts), tz=timezone.utc)
            except (OSError, OverflowError, ValueError):
                continue
    return None


def fetch_all_feeds() -> list[dict]:
    """
    Fetch all RSS feeds. Returns a flat list of raw entry dicts.
    Failures on individual feeds are logged and skipped.
    """
    all_entries = []
    for source_name, url in RSS_SOURCES.items():
        try:
            feed = feedparser.parse(url, request_headers={"User-Agent": "3AIReal/1.0"})
            if feed.bozo and not feed.entries:
                logger.warning(f"Feed error for {source_name}: {feed.bozo_exception}")
                continue
            for entry in feed.entries:
                entry["_source"] = source_name
            all_entries.extend(feed.entries)
            logger.info(f"Fetched {len(feed.entries)} entries from {source_name}")
        except Exception as e:
            logger.error(f"Failed to fetch {source_name} ({url}): {e}")

    logger.info(f"Total raw entries fetched: {len(all_entries)}")
    return all_entries


def filter_by_age(entries: list[dict], hours: int = 24) -> list[dict]:
    """Keep only entries published within the last `hours` hours."""
    cutoff = datetime.now(tz=timezone.utc) - timedelta(hours=hours)
    recent = []
    for entry in entries:
        pub_dt = _parse_entry_datetime(entry)
        if pub_dt and pub_dt >= cutoff:
            recent.append(entry)
        elif pub_dt is None:
            # No date available — include it but deprioritize via scoring
            entry["_no_date"] = True
            recent.append(entry)
    logger.info(f"Entries after {hours}h filter: {len(recent)}")
    return recent


def deduplicate(entries: list[dict]) -> list[dict]:
    """Remove duplicate entries by URL. Keeps first occurrence."""
    seen_urls = set()
    unique = []
    for entry in entries:
        url = entry.get("link", "").split("?")[0].rstrip("/")  # normalize
        if url and url not in seen_urls:
            seen_urls.add(url)
            unique.append(entry)
        elif not url:
            unique.append(entry)  # keep entries without URL
    logger.info(f"Entries after deduplication: {len(unique)}")
    return unique


def score_relevance(entry: dict) -> int:
    """
    Score an entry by AI keyword density. Higher = more relevant.
    Title keywords count double. High-value keywords get a 3x bonus.
    """
    title = (entry.get("title") or "").lower()
    summary = (entry.get("summary") or "").lower()
    combined = title + " " + summary

    score = 0
    for kw in RELEVANCE_KEYWORDS:
        if kw in title:
            score += 2
        elif kw in summary:
            score += 1

    for kw in HIGH_VALUE_KEYWORDS:
        if kw in title:
            score += 3
        elif kw in summary:
            score += 1

    # Penalize entries without a publish date
    if entry.get("_no_date"):
        score -= 5

    return score


def get_article_summary(url: str, fallback: str) -> str:
    """
    Try to fetch the full article text from URL.
    Returns first ~800 chars of body text on success, or `fallback` on failure.
    """
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; 3AIReal/1.0)"}
        resp = requests.get(url, timeout=FETCH_TIMEOUT, headers=headers)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        # Remove nav, headers, footers, scripts, ads
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "figure"]):
            tag.decompose()

        # Try article tag first, fallback to main, then body
        article = soup.find("article") or soup.find("main") or soup.find("body")
        if article:
            text = " ".join(article.get_text(separator=" ").split())
            return text[:800]
    except Exception:
        pass
    return fallback


def build_article_pool(hours: int = 24, max_articles: int = 30) -> list[dict]:
    """
    Main entry point. Returns up to `max_articles` scored and enriched articles.

    Strictly filters to the last 24 hours — no fallback expansion.
    Raises RuntimeError if fewer than 3 articles are found.
    """
    raw = fetch_all_feeds()
    filtered = filter_by_age(raw, hours=hours)
    unique = deduplicate(filtered)

    if len(unique) < 3:
        raise RuntimeError(
            f"Only {len(unique)} unique articles found after {hours}h — not enough to generate newsletter"
        )

    # Score and sort
    scored = sorted(unique, key=score_relevance, reverse=True)

    # Build structured article list
    articles = []
    for entry in scored[:max_articles]:
        url = entry.get("link", "")
        rss_summary = BeautifulSoup(entry.get("summary", ""), "lxml").get_text()
        rss_summary = " ".join(rss_summary.split())[:400]

        articles.append({
            "title": entry.get("title", "Untitled"),
            "source": entry.get("_source", "Unknown"),
            "url": url,
            "summary": get_article_summary(url, fallback=rss_summary),
            "score": score_relevance(entry),
        })

    logger.info(f"Article pool ready: {len(articles)} articles")
    return articles
