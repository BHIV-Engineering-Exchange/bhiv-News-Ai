"""Tests for Samachar's native RSS news feed service and Sankalp decoupling."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import jwt

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import database  # noqa: E402
from main import app  # noqa: E402
from news_feed.rss_service import SamacharNewsFeedService, parse_feed_xml  # noqa: E402


SAMPLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
  <channel>
    <title>Sample World Feed</title>
    <item>
      <title>AI Semiconductor &amp; Cloud Summit Opens</title>
      <link>https://news.example.com/tech/ai-summit</link>
      <description>&lt;p&gt;Major cloud and artificial intelligence leaders announced chip partnerships.&lt;/p&gt;</description>
      <pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate>
      <media:thumbnail url="https://cdn.example.com/thumb.jpg" />
    </item>
    <item>
      <title>Central Bank Holds Benchmark Rates</title>
      <link>https://news.example.com/biz/rates</link>
      <description>&lt;img src="https://cdn.example.com/rates.png"/&gt; Inflation outlook steadies.</description>
      <pubDate>Fri, 18 Dec 2026 09:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

SAMPLE_ATOM_XML = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Tech Atom Feed</title>
  <entry>
    <title>Open Source Quantum Simulator Update</title>
    <link rel="alternate" href="https://atom.example.com/quantum-sim"/>
    <updated>2026-12-18T08:30:00Z</updated>
    <summary>New release improves circuit compilation speeds.</summary>
  </entry>
</feed>
"""


def _mint_user_token(secret: str = "test-news-feed-secret", is_guest: bool = False) -> str:
    payload = {
        "user_id": "guest_feed" if is_guest else "usr_feed_editor",
        "email": None if is_guest else "editor@blackholeinfiverse.com",
        "roles": [] if is_guest else ["editor"],
        "allowedApps": ["samachar"],
        "isGuest": is_guest,
        "lifecycle_status": "ACTIVE",
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def test_parse_rss2_and_atom_feeds():
    rss_items = parse_feed_xml(SAMPLE_RSS_XML, source_name="Sample World", category="general", limit=5)
    assert len(rss_items) == 2
    assert rss_items[0]["title"] == "AI Semiconductor & Cloud Summit Opens"
    assert rss_items[0]["imageUrl"] == "https://cdn.example.com/thumb.jpg"
    assert rss_items[0]["origin"] == "rss_feed"
    assert rss_items[0]["category"] == "technology"

    assert rss_items[1]["imageUrl"] == "https://cdn.example.com/rates.png"
    assert "Inflation outlook steadies." in rss_items[1]["description"]

    atom_items = parse_feed_xml(SAMPLE_ATOM_XML, source_name="Atom Tech", category="technology", limit=5)
    assert len(atom_items) == 1
    assert atom_items[0]["url"] == "https://atom.example.com/quantum-sim"
    assert atom_items[0]["category"] == "technology"


def test_news_feed_endpoints_persist_and_exclude_sankalp(monkeypatch, tmp_path):
    monkeypatch.setenv("JWT_SECRET", "test-news-feed-secret")
    monkeypatch.setenv("MONGODB_URL", "")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "feed_test.db"))
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "output"))
    database._db_manager = None
    database._db_connection_error = None
    SamacharNewsFeedService.reset_cache()

    async def fake_fetch_single(cls, client, feed, limit):
        if feed["category"] == "technology":
            return feed["source"], parse_feed_xml(SAMPLE_ATOM_XML, source_name=feed["source"], category="technology", limit=limit), None
        return feed["source"], parse_feed_xml(SAMPLE_RSS_XML, source_name=feed["source"], category=feed["category"], limit=limit), None

    monkeypatch.setattr(SamacharNewsFeedService, "_fetch_single_feed", classmethod(fake_fetch_single))

    guest_headers = {"Authorization": f"Bearer {_mint_user_token(is_guest=True)}"}
    editor_headers = {"Authorization": f"Bearer {_mint_user_token(is_guest=False)}"}

    with TestClient(app) as client:
        # Guest cannot POST refresh
        denied = client.post("/api/v1/news-feed/refresh", headers=guest_headers)
        assert denied.status_code == 403

        # Sources endpoint works
        sources = client.get("/api/v1/news-feed/sources", headers=guest_headers)
        assert sources.status_code == 200
        assert sources.json()["count"] >= 5

        # Authenticated refresh populates SQLite scraped_news
        refreshed = client.post("/api/v1/news-feed/refresh", headers=editor_headers)
        assert refreshed.status_code == 200
        assert refreshed.json()["persisted_count"] >= 2

        # News feed supports category & search filters
        tech = client.get("/api/v1/news-feed?category=technology", headers=guest_headers)
        assert tech.status_code == 200
        tech_items = tech.json()["items"]
        assert len(tech_items) >= 1
        assert all(item["category"] == "technology" for item in tech_items)

        # Live feed contains Samachar RSS items and ZERO sankalp_export items
        live = client.get("/api/v1/live-feed", headers=guest_headers)
        assert live.status_code == 200
        body = live.json()
        assert "sankalp_snapshot_generated_at" not in body
        assert all(item.get("origin") != "sankalp_export" for item in body["items"])
        assert any(item.get("origin") == "rss_feed" for item in body["items"])


def test_finnhub_and_marketaux_fetchers_normalize_tickers_and_respect_cooldown(monkeypatch):
    import asyncio

    SamacharNewsFeedService.reset_cache()
    monkeypatch.setenv("FINNHUB_API_KEY", "test_finnhub_key_123")
    monkeypatch.setenv("MARKETAUX_API_KEY", "test_marketaux_key_123")
    monkeypatch.setenv("SAMACHAR_MARKETAUX_MIN_INTERVAL_SECONDS", "1200")

    calls = []

    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    class _FakeClient:
        async def get(self, url, **kwargs):
            calls.append(url)
            if "finnhub.io" in url:
                return _FakeResp([
                    {
                        "category": "business",
                        "datetime": 1798028487,
                        "headline": "Chipmakers rally on AI demand",
                        "image": "https://cdn.example.com/fh.jpg",
                        "related": "NVDA,AMD",
                        "source": "MarketWatch",
                        "summary": "Semiconductor shares gained sharply.",
                        "url": "https://finnhub.example.com/1",
                    }
                ])
            return _FakeResp({
                "data": [
                    {
                        "title": "Indian banks post strong credit growth",
                        "description": "Quarterly loan growth beat estimates.",
                        "url": "https://marketaux.example.com/1",
                        "image_url": "https://cdn.example.com/mx.jpg",
                        "published_at": "2026-12-23T12:00:00.000000Z",
                        "source": "mint.in",
                        "entities": [{"symbol": "HDFCBANK.NS", "sentiment_score": 0.42}],
                    }
                ]
            })

    async def _run():
        client = _FakeClient()
        _, fh_items, fh_err = await SamacharNewsFeedService._fetch_finnhub_news(client, limit=5)
        _, mx_first, mx_err1 = await SamacharNewsFeedService._fetch_marketaux_news(client, limit=3)
        _, mx_second, mx_err2 = await SamacharNewsFeedService._fetch_marketaux_news(client, limit=3)
        return fh_items, fh_err, mx_first, mx_err1, mx_second, mx_err2

    fh_items, fh_err, mx_first, mx_err1, mx_second, mx_err2 = asyncio.run(_run())
    assert fh_err is None and len(fh_items) == 1
    assert fh_items[0]["category"] == "markets"
    assert fh_items[0]["tickers"] == ["NVDA", "AMD"]
    assert mx_err1 is None and mx_err2 is None and len(mx_first) == 1
    assert mx_first[0]["tickers"] == ["HDFCBANK.NS"]
    assert mx_first[0]["market_sentiment"] == "bullish"
    assert mx_second == mx_first
    # Marketaux should only have hit HTTP once because of cooldown
    assert sum(1 for u in calls if "marketaux.com" in u) == 1
    SamacharNewsFeedService.reset_cache()


def test_trending_annotation_clusters_multi_source_stories():
    from news_feed.rss_service import _annotate_trending

    items = [
        {
            "id": "1",
            "title": "RBI holds benchmark repo rate steady amid inflation moderation",
            "source": "Economic Times Markets",
            "publishedAt": "2026-12-23T11:30:00+00:00",
            "timestamp": "2026-12-23T11:30:00+00:00",
            "tickers": ["RBI"],
        },
        {
            "id": "2",
            "title": "Central bank RBI keeps repo rate unchanged as inflation cools",
            "source": "LiveMint Markets",
            "publishedAt": "2026-12-23T11:15:00+00:00",
            "timestamp": "2026-12-23T11:15:00+00:00",
            "tickers": ["RBI"],
        },
        {
            "id": "3",
            "title": "Unique science discovery about deep ocean corals",
            "source": "BBC Science",
            "publishedAt": "2026-12-23T11:50:00+00:00",
            "timestamp": "2026-12-23T11:50:00+00:00",
        },
    ]
    annotated = _annotate_trending(items)
    by_id = {x["id"]: x for x in annotated}
    assert by_id["1"]["is_trending"] is True
    assert by_id["1"]["trend_sources"] == 2
    assert by_id["2"]["is_trending"] is True
    assert by_id["3"]["is_trending"] is False
    assert by_id["3"]["trend_sources"] == 1
    assert by_id["1"]["trend_score"] > by_id["3"]["trend_score"]
