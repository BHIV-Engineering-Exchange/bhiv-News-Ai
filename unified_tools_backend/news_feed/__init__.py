"""Samachar native RSS news feed ingestion and aggregation package."""

from news_feed.rss_service import (
    DEFAULT_RSS_FEEDS,
    SamacharNewsFeedService,
    get_configured_feeds,
    parse_feed_xml,
)

__all__ = [
    "DEFAULT_RSS_FEEDS",
    "SamacharNewsFeedService",
    "get_configured_feeds",
    "parse_feed_xml",
]
