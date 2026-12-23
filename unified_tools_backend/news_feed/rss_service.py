"""Samachar native RSS news feed service with SQLite/MongoDB persistence."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
import os
import re
from threading import Lock
import time
from typing import Any, Dict, List, Optional
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
import httpx

from analysis.classification_engine import ClassificationEngine


DEFAULT_RSS_FEEDS: List[Dict[str, str]] = [
    {
        "source": "Google News India",
        "category": "general",
        "url": "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
    },
    {
        "source": "Economic Times Markets",
        "category": "markets",
        "url": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    },
    {
        "source": "LiveMint Markets",
        "category": "markets",
        "url": "https://www.livemint.com/rss/markets",
    },
    {
        "source": "BBC World",
        "category": "politics",
        "url": "https://feeds.bbci.co.uk/news/world/rss.xml",
    },
    {
        "source": "The Hindu",
        "category": "politics",
        "url": "https://www.thehindu.com/news/national/feeder/default.rss",
    },
    {
        "source": "BBC Technology",
        "category": "technology",
        "url": "https://feeds.bbci.co.uk/news/technology/rss.xml",
    },
    {
        "source": "TechCrunch",
        "category": "technology",
        "url": "https://techcrunch.com/feed/",
    },
    {
        "source": "BBC Business",
        "category": "business",
        "url": "https://feeds.bbci.co.uk/news/business/rss.xml",
    },
    {
        "source": "BBC Science",
        "category": "science",
        "url": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    },
    {
        "source": "BBC Health",
        "category": "health",
        "url": "https://feeds.bbci.co.uk/news/health/rss.xml",
    },
    {
        "source": "BBC Sport",
        "category": "sports",
        "url": "https://feeds.bbci.co.uk/sport/rss.xml",
    },
    {
        "source": "BBC Entertainment",
        "category": "entertainment",
        "url": "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
    },
]

_ATOM_NS = "{http://www.w3.org/2005/Atom}"
_MEDIA_NS = "{http://search.yahoo.com/mrss/}"
_CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
_CLASSIFIER = ClassificationEngine()


def get_configured_feeds() -> List[Dict[str, str]]:
    """Return RSS feeds configured via SAMACHAR_RSS_FEEDS or the built-in defaults."""
    raw = (os.getenv("SAMACHAR_RSS_FEEDS") or "").strip()
    if not raw:
        return [dict(feed) for feed in DEFAULT_RSS_FEEDS]

    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
            feeds: List[Dict[str, str]] = []
            for entry in parsed:
                if isinstance(entry, dict) and str(entry.get("url") or "").strip():
                    feeds.append(
                        {
                            "url": str(entry["url"]).strip(),
                            "source": str(entry.get("source") or "RSS Feed").strip(),
                            "category": str(entry.get("category") or "general").strip().lower(),
                        }
                    )
            if feeds:
                return feeds
        except json.JSONDecodeError:
            pass

    urls = [part.strip() for part in raw.split(",") if part.strip()]
    if urls:
        return [{"url": url, "source": "RSS Feed", "category": "general"} for url in urls]
    return [dict(feed) for feed in DEFAULT_RSS_FEEDS]


def _make_item_id(url: str, title: str) -> str:
    key = (url or title or "untitled").strip()
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return f"rss_{digest}"


def _clean_html(raw_value: Optional[str]) -> tuple[str, Optional[str]]:
    if not raw_value:
        return "", None
    unescaped = html.unescape(raw_value)
    soup = BeautifulSoup(unescaped, "html.parser")
    img_tag = soup.find("img")
    img_src = str(img_tag.get("src")).strip() if img_tag and img_tag.get("src") else None
    text = " ".join(soup.get_text(" ", strip=True).split())
    return text, img_src


def _normalize_timestamp(raw_ts: Optional[str]) -> str:
    if raw_ts:
        text = raw_ts.strip()
        try:
            dt = parsedate_to_datetime(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError):
            pass
        try:
            iso_candidate = text.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat()
        except ValueError:
            pass
    return datetime.now(timezone.utc).isoformat()


def _estimate_read_time(text: str) -> str:
    words = len((text or "").split())
    minutes = max(1, round(words / 200))
    return f"{minutes} min read"


def _resolve_category(default_category: str, title: str, description: str) -> str:
    cat = (default_category or "general").strip().lower()
    if cat != "general":
        return cat
    try:
        classified = _CLASSIFIER.classify(f"{title} {description}")
        if isinstance(classified, dict):
            primary = str(classified.get("primary_category") or "").strip().lower()
            if primary and primary not in {"general", "unclassified"}:
                return primary
    except Exception:
        pass
    return "general"


def _extract_entry_image(node: ET.Element, html_img: Optional[str]) -> Optional[str]:
    for tag in (f"{_MEDIA_NS}thumbnail", f"{_MEDIA_NS}content", "enclosure"):
        el = node.find(tag)
        if el is not None:
            url = (el.attrib.get("url") or "").strip()
            if url and (tag != "enclosure" or "image" in (el.attrib.get("type") or "image")):
                return url
    return html_img


def _child_text(node: ET.Element, *tags: str) -> str:
    for tag in tags:
        child = node.find(tag)
        if child is not None and child.text and child.text.strip():
            return child.text.strip()
    return ""


def parse_feed_xml(
    xml_text: str,
    *,
    source_name: str,
    category: str = "general",
    limit: int = 8,
) -> List[Dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML into normalized Samachar news feed items."""
    if not xml_text or not xml_text.strip():
        return []

    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError:
        return []

    items: List[Dict[str, Any]] = []
    rss_entries = root.findall("./channel/item")
    is_atom = False
    if not rss_entries:
        rss_entries = root.findall(f"./{_ATOM_NS}entry")
        is_atom = bool(rss_entries)

    channel_title = _child_text(root, "./channel/title", f"./{_ATOM_NS}title") or source_name

    for entry in rss_entries[: max(1, limit)]:
        if is_atom:
            title_raw = _child_text(entry, f"{_ATOM_NS}title")
            link_url = ""
            for link_el in entry.findall(f"{_ATOM_NS}link"):
                href = (link_el.attrib.get("href") or "").strip()
                rel = (link_el.attrib.get("rel") or "alternate").strip()
                if href and rel in {"alternate", ""}:
                    link_url = href
                    break
                if href and not link_url:
                    link_url = href
            desc_raw = _child_text(entry, f"{_ATOM_NS}summary", f"{_ATOM_NS}content")
            pub_raw = _child_text(entry, f"{_ATOM_NS}updated", f"{_ATOM_NS}published")
        else:
            title_raw = _child_text(entry, "title")
            link_url = _child_text(entry, "link", "guid")
            desc_raw = _child_text(entry, "description", f"{_CONTENT_NS}encoded")
            pub_raw = _child_text(entry, "pubDate", "published", "updated")

        title, _ = _clean_html(title_raw)
        description, html_img = _clean_html(desc_raw)
        if not title or not link_url:
            continue
        if not description:
            description = title

        published_iso = _normalize_timestamp(pub_raw)
        image_url = _extract_entry_image(entry, html_img)
        resolved_category = _resolve_category(category, title, description)
        item_id = _make_item_id(link_url, title)

        items.append(
            {
                "id": item_id,
                "title": title,
                "description": description[:500],
                "summary": description[:500],
                "url": link_url,
                "source": source_name or channel_title,
                "category": resolved_category,
                "imageUrl": image_url,
                "publishedAt": published_iso,
                "timestamp": published_iso,
                "scrapedAt": datetime.now(timezone.utc).isoformat(),
                "readTime": _estimate_read_time(description),
                "origin": "rss_feed",
            }
        )

    return items


def _row_to_feed_item(row: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a DatabaseManager scraped_news row into a normalized feed item."""
    content_val = row.get("content")
    parsed: Dict[str, Any] = {}
    if isinstance(content_val, str) and content_val.strip().startswith("{"):
        try:
            loaded = json.loads(content_val)
            if isinstance(loaded, dict):
                parsed = loaded
        except json.JSONDecodeError:
            parsed = {}
    elif isinstance(content_val, dict):
        parsed = content_val

    title = str(parsed.get("title") or row.get("url") or f"Article {row.get('id')}")
    description = str(
        parsed.get("description")
        or parsed.get("summary")
        or (content_val if isinstance(content_val, str) and not parsed else "")
    )
    published = str(parsed.get("publishedAt") or parsed.get("timestamp") or row.get("scrapedAt") or "")
    origin = str(parsed.get("origin") or "scraped_db")

    return {
        "id": str(row.get("id") or _make_item_id(str(row.get("url") or ""), title)),
        "title": title,
        "description": description,
        "summary": str(parsed.get("summary") or description),
        "url": str(row.get("url") or parsed.get("url") or ""),
        "source": str(parsed.get("source") or "Samachar DB"),
        "category": str(parsed.get("category") or row.get("category") or "general").lower(),
        "imageUrl": parsed.get("imageUrl"),
        "publishedAt": published,
        "timestamp": published,
        "scrapedAt": str(row.get("scrapedAt") or published),
        "readTime": parsed.get("readTime") or _estimate_read_time(description),
        "origin": origin,
        **({"tickers": parsed["tickers"]} if isinstance(parsed.get("tickers"), list) else {}),
        **({"market_sentiment": parsed["market_sentiment"]} if parsed.get("market_sentiment") else {}),
    }


def _persist_feed_items(db: Any, items: List[Dict[str, Any]]) -> int:
    if db is None or not items:
        return 0
    saved = 0
    for item in items:
        try:
            payload = {
                "id": item["id"],
                "url": item["url"],
                "scrapedAt": item.get("scrapedAt") or item.get("timestamp") or datetime.now(timezone.utc).isoformat(),
                "category": item.get("category") or "general",
                "content": json.dumps(item, ensure_ascii=False),
            }
            if db.add_scraped_news(payload):
                saved += 1
        except Exception:
            continue
    return saved


_TREND_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "after",
    "amid", "under", "about", "amidst", "will", "says", "said", "reports", "news",
    "update", "updates", "live", "today", "market", "markets", "stock", "stocks",
    "india", "indian", "world", "global", "new", "more", "than", "why", "how",
}


def _extract_trend_tokens(item: Dict[str, Any]) -> tuple[set[str], set[str]]:
    title = str(item.get("title") or "").lower()
    words = {
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", title)
        if tok not in _TREND_STOPWORDS and not tok.isdigit()
    }
    tickers = {
        str(t).strip().upper()
        for t in (item.get("tickers") or [])
        if str(t).strip()
    }
    return words, tickers


def _base_source_key(source: Any) -> str:
    raw = str(source or "unknown").strip().lower()
    if " (" in raw:
        raw = raw.split(" (", 1)[0].strip()
    return raw


def _parse_iso_dt(raw: Any) -> Optional[datetime]:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _annotate_trending(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compute multi-source story cluster scores (trend_sources, trend_score, is_trending)."""
    if not items:
        return items

    parsed_times = [_parse_iso_dt(item.get("publishedAt") or item.get("timestamp")) for item in items]
    valid_times = [dt for dt in parsed_times if dt is not None]
    reference_now = max(valid_times) if valid_times else datetime.now(timezone.utc)
    tokens_by_idx = [_extract_trend_tokens(item) for item in items]

    for idx, item in enumerate(items):
        words_i, tickers_i = tokens_by_idx[idx]
        dt_i = parsed_times[idx]
        age_hours = (
            max(0.0, (reference_now - dt_i).total_seconds() / 3600.0)
            if dt_i is not None
            else 12.0
        )
        matched_sources = {_base_source_key(item.get("source"))}

        if age_hours <= 12.0 and (words_i or tickers_i):
            for jdx, other in enumerate(items):
                if idx == jdx:
                    continue
                dt_j = parsed_times[jdx]
                if dt_j is not None and abs((reference_now - dt_j).total_seconds()) / 3600.0 > 12.0:
                    continue
                words_j, tickers_j = tokens_by_idx[jdx]
                shared_words = words_i & words_j
                shared_tickers = tickers_i & tickers_j
                union_count = len(words_i | words_j) or 1
                jaccard = len(shared_words) / union_count
                if (len(shared_words) >= 2 and jaccard >= 0.25) or (shared_tickers and len(shared_words) >= 1) or len(shared_words) >= 3:
                    matched_sources.add(_base_source_key(other.get("source")))

        source_count = len(matched_sources)
        recency_weight = max(0.2, 1.0 - (age_hours / 12.0))
        item["trend_sources"] = source_count
        item["trend_score"] = round(source_count * recency_weight, 2)
        item["is_trending"] = source_count >= 2

    return items


class SamacharNewsFeedService:
    """Fetches, caches, and persists Samachar's native RSS and market news feeds."""

    _lock = Lock()
    _cached_items: List[Dict[str, Any]] = []
    _last_refresh_epoch: float = 0.0
    _feed_errors: Dict[str, str] = {}
    _cached_marketaux_items: List[Dict[str, Any]] = []
    _last_marketaux_epoch: float = 0.0

    @classmethod
    def reset_cache(cls) -> None:
        with cls._lock:
            cls._cached_items = []
            cls._last_refresh_epoch = 0.0
            cls._feed_errors = {}
            cls._cached_marketaux_items = []
            cls._last_marketaux_epoch = 0.0

    @staticmethod
    def _live_rss_disabled() -> bool:
        disabled_flag = (os.getenv("SAMACHAR_DISABLE_LIVE_RSS") or "").strip().lower() in {"1", "true", "yes"}
        return disabled_flag or bool(os.getenv("PYTEST_CURRENT_TEST"))

    @staticmethod
    def _cache_ttl_seconds() -> float:
        raw = (os.getenv("SAMACHAR_RSS_CACHE_TTL_SECONDS") or "300").strip()
        try:
            return max(30.0, float(raw))
        except ValueError:
            return 300.0

    @staticmethod
    def _max_items_per_feed() -> int:
        raw = (os.getenv("SAMACHAR_RSS_MAX_PER_FEED") or "8").strip()
        try:
            return max(1, min(30, int(raw)))
        except ValueError:
            return 8

    @staticmethod
    def _clean_api_key(env_name: str) -> Optional[str]:
        val = (os.getenv(env_name) or "").strip()
        if not val or val.lower().startswith(("your_", "replace_", "placeholder")):
            return None
        return val

    @classmethod
    def _is_recent_enough(cls, published_iso: str) -> bool:
        if cls._live_rss_disabled():
            return True
        raw_days = (os.getenv("SAMACHAR_FEED_MAX_AGE_DAYS") or "7").strip()
        try:
            max_days = max(0, int(raw_days))
        except ValueError:
            max_days = 7
        if max_days <= 0 or not published_iso:
            return True
        try:
            dt = datetime.fromisoformat(published_iso.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_days = (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() / 86400.0
            return age_days <= max_days
        except ValueError:
            return True

    @classmethod
    async def _fetch_finnhub_news(
        cls,
        client: httpx.AsyncClient,
        limit: int,
    ) -> tuple[str, List[Dict[str, Any]], Optional[str]]:
        api_key = cls._clean_api_key("FINNHUB_API_KEY")
        if not api_key:
            return "Finnhub Markets", [], None
        try:
            resp = await client.get(
                "https://finnhub.io/api/v1/news",
                params={"category": "general", "token": api_key},
                headers={"User-Agent": "BHIV-Samachar-NewsFeed/1.0"},
            )
            resp.raise_for_status()
            rows = resp.json()
            if not isinstance(rows, list):
                return "Finnhub Markets", [], "Unexpected Finnhub response format"
            items: List[Dict[str, Any]] = []
            now_iso = datetime.now(timezone.utc).isoformat()
            for entry in rows[: max(1, min(20, limit))]:
                if not isinstance(entry, dict):
                    continue
                headline = str(entry.get("headline") or "").strip()
                url = str(entry.get("url") or "").strip()
                if not headline or not url:
                    continue
                summary = str(entry.get("summary") or headline).strip()
                epoch = entry.get("datetime")
                if isinstance(epoch, (int, float)) and epoch > 0:
                    published_iso = datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat()
                else:
                    published_iso = now_iso
                raw_related = str(entry.get("related") or "")
                tickers = [t.strip().upper() for t in raw_related.split(",") if t.strip()][:5]
                src_label = str(entry.get("source") or "Finnhub").strip()
                items.append(
                    {
                        "id": _make_item_id(url, headline),
                        "title": headline,
                        "description": summary[:500],
                        "summary": summary[:500],
                        "url": url,
                        "source": f"Finnhub ({src_label})" if src_label.lower() != "finnhub" else "Finnhub",
                        "category": "markets",
                        "imageUrl": str(entry.get("image") or "").strip() or None,
                        "publishedAt": published_iso,
                        "timestamp": published_iso,
                        "scrapedAt": now_iso,
                        "readTime": _estimate_read_time(summary),
                        "origin": "market_api",
                        **({"tickers": tickers} if tickers else {}),
                    }
                )
            return "Finnhub Markets", items, None
        except Exception as exc:
            return "Finnhub Markets", [], str(exc)

    @classmethod
    async def _fetch_marketaux_news(
        cls,
        client: httpx.AsyncClient,
        limit: int,
    ) -> tuple[str, List[Dict[str, Any]], Optional[str]]:
        api_key = cls._clean_api_key("MARKETAUX_API_KEY")
        if not api_key:
            return "Marketaux", [], None

        raw_interval = (os.getenv("SAMACHAR_MARKETAUX_MIN_INTERVAL_SECONDS") or "1200").strip()
        try:
            min_interval = max(60.0, float(raw_interval))
        except ValueError:
            min_interval = 1200.0

        with cls._lock:
            if cls._cached_marketaux_items and (time.time() - cls._last_marketaux_epoch) < min_interval:
                return "Marketaux", [dict(x) for x in cls._cached_marketaux_items], None

        try:
            resp = await client.get(
                "https://api.marketaux.com/v1/news/all",
                params={"language": "en", "limit": max(1, min(3, limit)), "api_token": api_key},
                headers={"User-Agent": "BHIV-Samachar-NewsFeed/1.0"},
            )
            resp.raise_for_status()
            payload = resp.json()
            rows = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                return "Marketaux", [], "Unexpected Marketaux response format"

            items: List[Dict[str, Any]] = []
            now_iso = datetime.now(timezone.utc).isoformat()
            for entry in rows:
                if not isinstance(entry, dict):
                    continue
                title = str(entry.get("title") or "").strip()
                url = str(entry.get("url") or "").strip()
                if not title or not url:
                    continue
                summary = str(entry.get("description") or entry.get("snippet") or title).strip()
                published_iso = _normalize_timestamp(entry.get("published_at"))
                tickers: List[str] = []
                sentiment_scores: List[float] = []
                for ent in entry.get("entities") or []:
                    if not isinstance(ent, dict):
                        continue
                    sym = str(ent.get("symbol") or "").strip().upper()
                    if sym and sym not in tickers:
                        tickers.append(sym)
                    sc = ent.get("sentiment_score")
                    if isinstance(sc, (int, float)):
                        sentiment_scores.append(float(sc))

                market_sentiment: Optional[str] = None
                if sentiment_scores:
                    avg_sent = sum(sentiment_scores) / len(sentiment_scores)
                    if avg_sent >= 0.15:
                        market_sentiment = "bullish"
                    elif avg_sent <= -0.15:
                        market_sentiment = "bearish"
                    else:
                        market_sentiment = "neutral"

                src_label = str(entry.get("source") or "Marketaux").strip()
                items.append(
                    {
                        "id": _make_item_id(url, title),
                        "title": title,
                        "description": summary[:500],
                        "summary": summary[:500],
                        "url": url,
                        "source": f"Marketaux ({src_label})" if src_label else "Marketaux",
                        "category": "markets",
                        "imageUrl": str(entry.get("image_url") or "").strip() or None,
                        "publishedAt": published_iso,
                        "timestamp": published_iso,
                        "scrapedAt": now_iso,
                        "readTime": _estimate_read_time(summary),
                        "origin": "market_api",
                        **({"tickers": tickers[:5]} if tickers else {}),
                        **({"market_sentiment": market_sentiment} if market_sentiment else {}),
                    }
                )

            with cls._lock:
                cls._cached_marketaux_items = [dict(x) for x in items]
                cls._last_marketaux_epoch = time.time()

            return "Marketaux", items, None
        except Exception as exc:
            with cls._lock:
                cached_copy = [dict(x) for x in cls._cached_marketaux_items]
            return "Marketaux", cached_copy, str(exc)

    @classmethod
    async def _fetch_single_feed(
        cls,
        client: httpx.AsyncClient,
        feed: Dict[str, str],
        limit: int,
    ) -> tuple[str, List[Dict[str, Any]], Optional[str]]:
        url = feed["url"]
        source = feed.get("source") or "RSS Feed"
        category = feed.get("category") or "general"
        try:
            resp = await client.get(url, headers={"User-Agent": "BHIV-Samachar-NewsFeed/1.0"})
            resp.raise_for_status()
            parsed = parse_feed_xml(resp.text, source_name=source, category=category, limit=limit)
            return source, parsed, None
        except Exception as exc:
            return source, [], str(exc)

    @classmethod
    async def refresh_feeds(
        cls,
        db: Any = None,
        *,
        custom_feeds: Optional[List[Dict[str, str]]] = None,
        limit_per_feed: Optional[int] = None,
    ) -> Dict[str, Any]:
        feeds = custom_feeds if custom_feeds is not None else get_configured_feeds()
        limit = limit_per_feed or cls._max_items_per_feed()

        collected: List[Dict[str, Any]] = []
        errors: Dict[str, str] = {}
        seen_ids: set[str] = set()

        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
            tasks = [cls._fetch_single_feed(client, feed, limit) for feed in feeds]
            if not cls._live_rss_disabled():
                tasks.append(cls._fetch_finnhub_news(client, limit=max(limit, 12)))
                tasks.append(cls._fetch_marketaux_news(client, limit=3))
            results = await asyncio.gather(*tasks)

        for source, items, err in results:
            if err:
                errors[source] = err
            for item in items:
                if not cls._is_recent_enough(str(item.get("publishedAt") or item.get("timestamp") or "")):
                    continue
                item_id = item["id"]
                if item_id in seen_ids:
                    continue
                seen_ids.add(item_id)
                collected.append(item)

        collected.sort(key=lambda row: str(row.get("timestamp") or ""), reverse=True)
        persisted = _persist_feed_items(db, collected)

        with cls._lock:
            cls._cached_items = collected
            cls._last_refresh_epoch = time.time()
            cls._feed_errors = errors

        return {
            "refreshed": True,
            "fetched_count": len(collected),
            "persisted_count": persisted,
            "sources_attempted": len(feeds),
            "feed_errors": errors,
            "items": collected,
        }

    @classmethod
    async def get_feed(
        cls,
        db: Any = None,
        *,
        category: str = "all",
        search: str = "",
        limit: int = 60,
        force_refresh: bool = False,
        sort_by: str = "latest",
    ) -> Dict[str, Any]:
        refreshed = False
        with cls._lock:
            cache_age = time.time() - cls._last_refresh_epoch
            cache_stale = (not cls._cached_items) or (cache_age >= cls._cache_ttl_seconds())

        if force_refresh or (cache_stale and not cls._live_rss_disabled()):
            refresh_result = await cls.refresh_feeds(db=db)
            refreshed = bool(refresh_result.get("refreshed"))

        merged_by_id: Dict[str, Dict[str, Any]] = {}

        if db is not None:
            try:
                for row in db.get_scraped_news(limit=max(limit, 100)):
                    normalized = _row_to_feed_item(row)
                    merged_by_id[normalized["id"]] = normalized
            except Exception:
                pass

        with cls._lock:
            for cached in cls._cached_items:
                merged_by_id.setdefault(cached["id"], dict(cached))
            feed_errors = dict(cls._feed_errors)

        cat_filter = (category or "all").strip().lower()
        search_filter = (search or "").strip().lower()

        filtered: List[Dict[str, Any]] = []
        for item in merged_by_id.values():
            if item.get("origin") != "scraped_db" and not cls._is_recent_enough(
                str(item.get("publishedAt") or item.get("timestamp") or "")
            ):
                continue
            item_cat = str(item.get("category") or "general").lower()
            if cat_filter and cat_filter != "all" and item_cat != cat_filter:
                continue
            if search_filter:
                haystack = f"{item.get('title', '')} {item.get('description', '')} {item.get('source', '')}".lower()
                if search_filter not in haystack:
                    continue
            filtered.append(item)

        filtered = _annotate_trending(filtered)

        if (sort_by or "latest").strip().lower() == "trending":
            ordered = sorted(
                filtered,
                key=lambda row: (
                    1 if row.get("is_trending") else 0,
                    float(row.get("trend_score") or 0.0),
                    str(row.get("timestamp") or ""),
                ),
                reverse=True,
            )[: max(1, min(200, limit))]
        else:
            # Keep manually scraped / custom DB articles before bulk RSS items within same recency tier
            scraped_first = sorted(
                [row for row in filtered if row.get("origin") == "scraped_db"],
                key=lambda row: str(row.get("timestamp") or ""),
                reverse=True,
            )
            rss_rest = sorted(
                [row for row in filtered if row.get("origin") != "scraped_db"],
                key=lambda row: str(row.get("timestamp") or ""),
                reverse=True,
            )
            ordered = (scraped_first + rss_rest)[: max(1, min(200, limit))]

        return {
            "success": True,
            "count": len(ordered),
            "refreshed": refreshed,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "sources_count": len(get_configured_feeds()),
            "feed_errors": feed_errors,
            "items": ordered,
        }
