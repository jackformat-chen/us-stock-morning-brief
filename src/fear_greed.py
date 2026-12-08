"""抓取並解析 CNN 恐懼與貪婪指數（Fear & Greed Index）。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import requests

logger = logging.getLogger(__name__)

CNN_FEAR_GREED_URL = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"

CNN_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://edition.cnn.com/markets/fear-and-greed",
    "Origin": "https://edition.cnn.com",
}


def classify_fear_greed_zone(score: float) -> tuple[str, str, str]:
    """將 0–100 分數對應為中文區間名稱、英文區間與分數範圍說明。"""
    rounded = int(round(score))
    if rounded <= 24:
        return "極度恐懼", "Extreme Fear", "0–24"
    if rounded <= 44:
        return "恐懼", "Fear", "25–44"
    if rounded <= 55:
        return "中性", "Neutral", "45–55"
    if rounded <= 74:
        return "貪婪", "Greed", "56–74"
    return "極度貪婪", "Extreme Greed", "75–100"


def fetch_cnn_fear_and_greed() -> dict[str, Any]:
    """向 CNN DataViz 介面抓取最新恐懼與貪婪指數並解析為極簡格式。"""
    result: dict[str, Any] = {
        "name": "CNN 恐懼與貪婪指數 (Fear & Greed Index)",
        "score": None,
        "score_int": None,
        "rating_zh": None,
        "rating_en": None,
        "score_range": None,
        "display": "暫時無法取得",
        "as_of": None,
        "error": None,
    }

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    candidate_urls = [
        CNN_FEAR_GREED_URL,
        f"{CNN_FEAR_GREED_URL}/{today_str}",
    ]

    last_error: str | None = None
    for url in candidate_urls:
        try:
            resp = requests.get(url, headers=CNN_HEADERS, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            fg = data.get("fear_and_greed") or {}
            raw_score = fg.get("score")
            if raw_score is None:
                raise ValueError("回傳 JSON 缺少 fear_and_greed.score 欄位")

            score = round(float(raw_score), 1)
            score_int = int(round(score))
            rating_zh, rating_en, score_range = classify_fear_greed_zone(score)

            result.update(
                {
                    "score": score,
                    "score_int": score_int,
                    "rating_zh": rating_zh,
                    "rating_en": rating_en,
                    "score_range": score_range,
                    "display": f"{score_int} 分・{rating_zh}（區間 {score_range}）",
                    "short_display": f"{score_int} 分・{rating_zh}",
                    "as_of": str(fg.get("timestamp") or "")[:10] or today_str,
                    "error": None,
                }
            )
            logger.info("CNN 恐懼與貪婪指數抓取成功：%s", result["display"])
            return result
        except Exception as exc:
            last_error = str(exc)
            logger.warning("抓取 CNN 恐懼與貪婪指數失敗 (%s): %s", url, exc)

    result["error"] = last_error or "未知錯誤"
    return result
