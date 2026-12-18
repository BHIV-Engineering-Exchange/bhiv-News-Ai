"""Tests for Samachar's cleaned news analysis, pluggable LLM client, and honest fallbacks."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import jwt
import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from analysis.llm_client import SamacharLLMClient, _clean_secret, _extract_json_object  # noqa: E402
import main as backend_main  # noqa: E402


def test_unified_workflow_respects_option_a_guest_and_option_b_strict(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-workflow-secret")

    async def fake_scrape(url: str, max_pages: int = 1):
        return {
            "url": url,
            "title": "Sample Headline",
            "content": "According to official reports, markets opened higher today.",
            "author": "Reporter",
            "date": "2026-12-18",
        }

    async def fake_search(*args, **kwargs):
        return {"videos": [], "total_results": 0, "fallback_used": False}

    monkeypatch.setattr(backend_main.ScrapingService, "scrape_website", fake_scrape)
    monkeypatch.setattr(backend_main.VideoSearchService, "search_videos", fake_search)

    guest_tok = jwt.encode(
        {"user_id": "guest_abc", "isGuest": True, "allowedApps": ["samachar"]},
        "test-workflow-secret",
        algorithm="HS256",
    )

    with TestClient(backend_main.app) as client:
        monkeypatch.setenv("BHIV_AUTH_STRICT", "false")
        ok_resp = client.post(
            "/api/unified-news-workflow",
            json={"url": "https://example.com/news"},
            headers={"Authorization": f"Bearer {guest_tok}"},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["success"] is True

        monkeypatch.setenv("BHIV_AUTH_STRICT", "true")
        blocked_resp = client.post(
            "/api/unified-news-workflow",
            json={"url": "https://example.com/news"},
            headers={"Authorization": f"Bearer {guest_tok}"},
        )
        assert blocked_resp.status_code == 403


SAMPLE_GNEWS_CORROBORATION = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Google News Search</title>
    <item><title>Policy Bill Approved - Reuters</title><link>https://reuters.com/1</link></item>
    <item><title>Parliament Passes Policy Bill - BBC News</title><link>https://bbc.com/2</link></item>
    <item><title>Lawmakers Back Policy Bill - The Hindu</title><link>https://thehindu.com/3</link></item>
    <item><title>Policy Bill Details Explained - AP News</title><link>https://apnews.com/4</link></item>
  </channel>
</rss>
"""


def test_llm_client_filters_placeholders_and_parses_json(monkeypatch):
    assert _clean_secret("sk-...") is None
    assert _clean_secret("https://d52770bec07e.ngrok-free.app") is None
    assert _clean_secret("your_api_key") is None
    assert _clean_secret("gsk_real_looking_test_key_12345") == "gsk_real_looking_test_key_12345"

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_groq_key_123456")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTestGeminiKey123456")
    monkeypatch.setenv("BLACKHOLE_LLM_URL", "https://d52770bec07e.ngrok-free.app")
    providers = [p["name"] for p in SamacharLLMClient.get_configured_providers()]
    assert "blackhole-llm" not in providers
    assert providers[:2] == ["groq", "gemini"]

    parsed = _extract_json_object('```json\n{"factual_score": 88, "authenticity_rating": "AUTHENTIC"}\n```')
    assert parsed is not None
    assert parsed["factual_score"] == 88
    assert parsed["authenticity_rating"] == "AUTHENTIC"


@pytest.mark.asyncio
async def test_claim_verification_uses_google_news_rss_when_serper_unset(monkeypatch):
    monkeypatch.setattr(backend_main, "SERPER_API_KEY", None)

    class _FakeResp:
        status_code = 200
        text = SAMPLE_GNEWS_CORROBORATION

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, *args, **kwargs):
            return _FakeResp()

    monkeypatch.setattr(backend_main.httpx, "AsyncClient", _FakeAsyncClient)

    result = await backend_main.VettingService.search_claim_verification("Parliament approves policy bill")
    assert result["provider"] == "google_news_rss"
    assert result["verification_found"] is True
    assert result["confidence"] >= 80
    assert result["search_results_count"] == 4


@pytest.mark.asyncio
async def test_video_search_returns_empty_honestly_without_mock_rickroll(monkeypatch):
    async def empty_list(*args, **kwargs):
        return []

    monkeypatch.setattr(backend_main.VideoSearchService, "get_real_youtube_videos_fast", empty_list)
    monkeypatch.setattr(backend_main.VideoSearchService, "search_real_videos_web_scraping", empty_list)
    monkeypatch.setattr(backend_main, "YOUTUBE_API_KEY", None)
    monkeypatch.setattr(backend_main, "TWITTER_BEARER_TOKEN", None)

    res = await backend_main.VideoSearchService.search_videos("Policy update", max_results=3)
    assert res["videos"] == []
    assert res["total_results"] == 0
    assert res["fallback_used"] is False
