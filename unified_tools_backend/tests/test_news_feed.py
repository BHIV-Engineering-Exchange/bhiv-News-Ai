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
