"""從多個免費公開財經來源抓取隔夜美股與自選股新聞。"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote_plus

import feedparser
import requests
import yfinance as yf

logger = logging.getLogger(__name__)

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    )
}

MARKET_RSS_FEEDS: list[tuple[str, str]] = [
    ("CNBC Markets", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("CNBC Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"),
    ("Yahoo Finance", "https://finance.yahoo.com/news/rssindex"),
    ("MarketWatch Top", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    (
        "Google News US Markets",
        "https://news.google.com/rss/search?q=US+stock+market+OR+Federal+Reserve+OR+Wall+Street+when:1d&hl=en-US&gl=US&ceid=US:en",
    ),
]


def _clean_html(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:450]


def _parse_entry_time(entry: Any) -> datetime | None:
    for key in ("published", "updated"):
        raw = entry.get(key)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                pass
    for key in ("published_parsed", "updated_parsed"):
        st = entry.get(key)
        if st:
            try:
                return datetime(*st[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    return None


def _fetch_rss(source_name: str, url: str, cutoff_utc: datetime, max_items: int = 12) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=15)
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        for entry in feed.entries[: max_items * 2]:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            if not title:
                continue
            pub_dt = _parse_entry_time(entry)
            if pub_dt and pub_dt < cutoff_utc:
                continue
            summary = _clean_html(entry.get("summary") or entry.get("description") or "")
            items.append(
                {
                    "source": source_name,
                    "title": title,
                    "summary": summary,
                    "link": link,
                    "published_utc": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "",
                }
            )
            if len(items) >= max_items:
                break
    except Exception as exc:
        logger.warning("抓取 RSS [%s] 失敗: %s", source_name, exc)
    return items


def _fetch_ticker_news(symbol: str, cutoff_utc: datetime, max_items: int = 5) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    # 來源 1: yfinance 內建新聞
    try:
        raw_news = yf.Ticker(symbol).news or []
        for entry in raw_news:
            content = entry.get("content") if isinstance(entry.get("content"), dict) else entry
            title = (content.get("title") or "").strip()
            if not title:
                continue

            pub_dt: datetime | None = None
            pub_raw = content.get("pubDate") or entry.get("providerPublishTime")
            if isinstance(pub_raw, (int, float)):
                pub_dt = datetime.fromtimestamp(pub_raw, tz=timezone.utc)
            elif isinstance(pub_raw, str):
                try:
                    pub_dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00")).astimezone(timezone.utc)
                except Exception:
                    pass

            if pub_dt and pub_dt < cutoff_utc:
                continue

            canonical = content.get("canonicalUrl")
            link = ""
            if isinstance(canonical, dict):
                link = canonical.get("url") or ""
            if not link:
                link = content.get("clickThroughUrl", {}).get("url", "") if isinstance(content.get("clickThroughUrl"), dict) else ""
            if not link:
                link = entry.get("link") or ""

            provider = content.get("provider", {})
            source = provider.get("displayName") if isinstance(provider, dict) else (entry.get("publisher") or "Yahoo Finance")

            items.append(
                {
                    "source": source or "Yahoo Finance",
                    "title": title,
                    "summary": _clean_html(content.get("summary") or content.get("description") or ""),
                    "link": link,
                    "published_utc": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "",
                }
            )
            if len(items) >= max_items:
                break
    except Exception as exc:
        logger.debug("yfinance 抓取 %s 新聞失敗: %s", symbol, exc)

    # 來源 2: Google News RSS 針對個股補強
    if len(items) < max_items:
        q = quote_plus(f"{symbol} stock when:2d")
        gn_url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
        gn_items = _fetch_rss(f"Google News ({symbol})", gn_url, cutoff_utc, max_items=max_items)
        items.extend(gn_items)

    return _deduplicate(items)[:max_items]


def _deduplicate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in items:
        key = re.sub(r"\W+", "", item["title"].lower())[:80]
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def fetch_all_news(watchlist: list[str], brief_mode: str) -> dict[str, Any]:
    """依早報模式決定新聞時間視窗並抓取大市＋自選股新聞。"""
    now_utc = datetime.now(timezone.utc)
    if brief_mode == "weekly_review":
        lookback_hours = 168  # 近 7 天
    elif brief_mode == "week_ahead":
        lookback_hours = 72
    else:
        lookback_hours = 28  # 涵蓋隔夜盤前、盤中與盤後

    cutoff_utc = now_utc - timedelta(hours=lookback_hours)
    logger.info("正在抓取美股大盤與總經新聞（回溯 %d 小時）...", lookback_hours)

    market_news: list[dict[str, Any]] = []
    for source_name, url in MARKET_RSS_FEEDS:
        market_news.extend(_fetch_rss(source_name, url, cutoff_utc, max_items=10))

    # 週一前瞻模式額外抓取「本週財經日曆／財報預告」新聞
    if brief_mode == "week_ahead":
        ahead_url = (
            "https://news.google.com/rss/search?q="
            "Wall+Street+week+ahead+earnings+economic+calendar+when:3d&hl=en-US&gl=US&ceid=US:en"
        )
        market_news.extend(_fetch_rss("Google News Week Ahead", ahead_url, cutoff_utc, max_items=12))

    market_news = _deduplicate(market_news)[:28]

    logger.info("正在抓取 %d 檔自選股新聞...", len(watchlist))
    ticker_news: dict[str, list[dict[str, Any]]] = {}
    for sym in watchlist:
        ticker_news[sym] = _fetch_ticker_news(sym, cutoff_utc, max_items=5)

    return {
        "lookback_hours": lookback_hours,
        "market_news": market_news,
        "ticker_news": ticker_news,
    }
