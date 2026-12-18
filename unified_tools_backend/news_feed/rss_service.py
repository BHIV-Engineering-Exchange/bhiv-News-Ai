"""Samachar native RSS news feed service with SQLite/MongoDB persistence."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
import os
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


class SamacharNewsFeedService:
    """Fetches, caches, and persists Samachar's native RSS news feed."""

    _lock = Lock()
    _cached_items: List[Dict[str, Any]] = []
    _last_refresh_epoch: float = 0.0
    _feed_errors: Dict[str, str] = {}

    @classmethod
    def reset_cache(cls) -> None:
        with cls._lock:
            cls._cached_items = []
            cls._last_refresh_epoch = 0.0
            cls._feed_errors = {}

    @staticmethod
    def _live_rss_disabled() -> bool:
        disabled_flag = (os.getenv("SAMACHAR_DISABLE_LIVE_RSS") or "").strip().lower() in {"1", "true", "yes"}
        return disabled_flag or bool(os.getenv("PYTEST_CURRENT_TEST"))

    @staticmethod
    def _cache_ttl_seconds() -> float:
        raw = (os.getenv("SAMACHAR_RSS_CACHE_TTL_SECONDS") or "900").strip()
        try:
            return max(30.0, float(raw))
        except ValueError:
            return 900.0

    @staticmethod
    def _max_items_per_feed() -> int:
        raw = (os.getenv("SAMACHAR_RSS_MAX_PER_FEED") or "8").strip()
        try:
            return max(1, min(30, int(raw)))
        except ValueError:
            return 8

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
            results = await asyncio.gather(
                *(cls._fetch_single_feed(client, feed, limit) for feed in feeds)
            )

        for source, items, err in results:
            if err:
                errors[source] = err
            for item in items:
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
            item_cat = str(item.get("category") or "general").lower()
            if cat_filter and cat_filter != "all" and item_cat != cat_filter:
                continue
            if search_filter:
                haystack = f"{item.get('title', '')} {item.get('description', '')} {item.get('source', '')}".lower()
                if search_filter not in haystack:
                    continue
            filtered.append(item)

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
