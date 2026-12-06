"""抓取美股主要指數、總經指標與自選股收盤／盤後行情（使用免費 yfinance）。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import yfinance as yf

logger = logging.getLogger(__name__)

MAJOR_INDICES: list[tuple[str, str]] = [
    ("^GSPC", "標普 500 指數 (S&P 500)"),
    ("^IXIC", "那斯達克綜合指數 (Nasdaq)"),
    ("^DJI", "道瓊工業指數 (Dow Jones)"),
    ("^SOX", "費城半導體指數 (PHLX Semiconductor)"),
    ("^RUT", "羅素 2000 小型股指數 (Russell 2000)"),
]

MACRO_INDICATORS: list[tuple[str, str, str]] = [
    ("^TNX", "美國 10 年期公債殖利率", "%"),
    ("^VIX", "VIX 恐慌指數", ""),
    ("DX-Y.NYB", "美元指數 (DXY)", ""),
    ("CL=F", "WTI 原油期貨", "USD"),
    ("GC=F", "黃金期貨", "USD"),
    ("BTC-USD", "比特幣 (BTC)", "USD"),
]


def _safe_float(val: Any) -> float | None:
    try:
        if val is None:
            return None
        f = float(val)
        if f != f:  # NaN check
            return None
        return f
    except (TypeError, ValueError):
        return None


def _fetch_single_quote(symbol: str, label: str = "", unit: str = "USD") -> dict[str, Any]:
    """抓取單一標的之最新收盤價、單日漲跌、近 5 日漲跌與盤後資訊。"""
    result: dict[str, Any] = {
        "symbol": symbol,
        "name": label or symbol,
        "unit": unit,
        "close": None,
        "prev_close": None,
        "change": None,
        "change_pct": None,
        "week_change_pct": None,
        "post_market_price": None,
        "post_market_change_pct": None,
        "volume": None,
        "avg_volume": None,
        "as_of": None,
        "error": None,
    }
    try:
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period="10d", interval="1d", auto_adjust=False)
        if hist is None or hist.empty:
            result["error"] = "無法取得歷史行情"
            return result

        hist = hist.dropna(subset=["Close"])
        if hist.empty:
            result["error"] = "收盤價資料為空"
            return result

        latest_row = hist.iloc[-1]
        close = _safe_float(latest_row["Close"])
        result["close"] = round(close, 2) if close is not None else None
        result["volume"] = int(latest_row["Volume"]) if _safe_float(latest_row.get("Volume")) else None

        try:
            last_idx = hist.index[-1]
            result["as_of"] = last_idx.strftime("%Y-%m-%d")
        except Exception:
            pass

        if len(hist) >= 2:
            prev_close = _safe_float(hist.iloc[-2]["Close"])
            if close is not None and prev_close:
                change = close - prev_close
                change_pct = (change / prev_close) * 100.0
                result["prev_close"] = round(prev_close, 2)
                result["change"] = round(change, 2)
                result["change_pct"] = round(change_pct, 2)

        if len(hist) >= 6:
            week_base = _safe_float(hist.iloc[-6]["Close"])
            if close is not None and week_base:
                result["week_change_pct"] = round(((close - week_base) / week_base) * 100.0, 2)

        # 嘗試補充名稱、均量與盤後報價（某些指數可能沒有 info 欄位，需保護）
        try:
            info = ticker.info or {}
            if not label:
                result["name"] = info.get("shortName") or info.get("longName") or symbol
            avg_vol = _safe_float(info.get("averageVolume"))
            if avg_vol:
                result["avg_volume"] = int(avg_vol)

            post_price = _safe_float(info.get("postMarketPrice"))
            post_pct = _safe_float(info.get("postMarketChangePercent"))
            if post_price is not None:
                result["post_market_price"] = round(post_price, 2)
            if post_pct is not None:
                # yfinance 有時回傳比例（如 0.015）或百分比（如 1.5），依數值合理範圍正規化
                if abs(post_pct) <= 0.5 and post_price and close:
                    calc_pct = ((post_price - close) / close) * 100.0
                    result["post_market_change_pct"] = round(calc_pct, 2)
                else:
                    result["post_market_change_pct"] = round(post_pct, 2)
            elif post_price is not None and close:
                result["post_market_change_pct"] = round(((post_price - close) / close) * 100.0, 2)
        except Exception as exc:
            logger.debug("補充 %s 詳細資訊失敗（可忽略）: %s", symbol, exc)

    except Exception as exc:
        logger.warning("抓取 %s 行情失敗: %s", symbol, exc)
        result["error"] = str(exc)

    return result


def fetch_market_snapshot(watchlist: list[str]) -> dict[str, Any]:
    """抓取大盤指數、總經指標與使用者自選股的完整快照。"""
    logger.info("正在抓取美股主要指數與總經指標...")
    indices = [_fetch_single_quote(sym, name, unit="") for sym, name in MAJOR_INDICES]
    macro = [_fetch_single_quote(sym, name, unit=unit) for sym, name, unit in MACRO_INDICATORS]

    logger.info("正在抓取 %d 檔自選股行情: %s", len(watchlist), ", ".join(watchlist))
    stocks = [_fetch_single_quote(sym, label="", unit="USD") for sym in watchlist]

    return {
        "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "indices": indices,
        "macro": macro,
        "watchlist": stocks,
    }
