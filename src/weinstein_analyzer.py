"""史丹·溫斯坦（Stan Weinstein）四階段週線分析模組。

嚴格依據《稱傲牛熊市的秘密》量化規格實作：
- 追蹤三大核心指數：^GSPC（基準）、^IXIC、^SOX
- 以 30 週加權移動平均線 (30W WMA) 為主基準，輔以 30W SMA、4 週斜率、乖離率、52 週高點回撤與相對強度 (RS)
- 平日自動排除尚未收盤的當週週 K（維持上週五正式確認階段），並附加最新日線收盤相對 30W WMA 的即時乖離與週中警戒
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

import yfinance as yf

try:
    from zoneinfo import ZoneInfo

    US_EASTERN_TZ = ZoneInfo("America/New_York")
except Exception:
    US_EASTERN_TZ = timezone(timedelta(hours=-5))

logger = logging.getLogger(__name__)

BENCHMARK_SYMBOL = "^GSPC"

WEINSTEIN_INDICES: list[tuple[str, str]] = [
    ("^GSPC", "標普 500 指數 (S&P 500)"),
    ("^IXIC", "那斯達克綜合指數 (Nasdaq)"),
    ("^SOX", "費城半導體指數 (PHLX Semiconductor)"),
]

SLOPE_THRESHOLD_PCT = 0.5
EXTENDED_BIAS_PCT = 15.0
DRAWDOWN_LOW_ZONE_PCT = -15.0

STAGE_METADATA: dict[str, dict[str, str]] = {
    "STAGE_1": {
        "stage_name": "第一階段：底部階段",
        "short_label": "第一階段（底部）",
        "action_short": "觀望等待，不急於抄底。",
        "discipline": (
            "買賣力量均衡，盤整可能持續數月，過早進場會浪費時間成本。"
            "應列入觀察清單，靜待帶量向上突破阻力區與 30 週均線。"
        ),
    },
    "STAGE_2": {
        "stage_name": "第二階段：上升階段",
        "short_label": "第二階段（上升）",
        "action_short": "唯一理想買入與持有階段（偏多操作）。",
        "discipline": (
            "只要 30 週均線持續上揚且回檔未跌破前波低點與均線，應耐心持有，"
            "並搭配追蹤停損賣單（設於前波整理低點與 30 週均線下方）。"
        ),
    },
    "STAGE_3": {
        "stage_name": "第三階段：頂部階段",
        "short_label": "第三階段（頂部）",
        "action_short": "停止新買進，分批獲利了結，收緊停損。",
        "discipline": (
            "30 週均線走平且高檔震盪劇烈，多數利多消息易於此時見報。"
            "投資者可先賣出一半鎖定利潤，另一半將停損賣單緊密上移至高檔支撐區下方。"
        ),
    },
    "STAGE_4": {
        "stage_name": "第四階段：下降階段",
        "short_label": "第四階段（下降）",
        "action_short": "嚴格禁止買入、抄底與向下攤平。",
        "discipline": (
            "絕對不可因為跌深、便宜、低本益比或高股息而抄底，更不可向下攤平，"
            "靜待止跌打底進入第一階段。"
        ),
    },
    "TRANSITION_2_TO_3": {
        "stage_name": "過渡警戒：二轉三（轉弱）",
        "short_label": "過渡警戒（二轉三轉弱）",
        "action_short": "提高警覺，檢查停損位，暫停加碼。",
        "discipline": (
            "價格跌破仍在上揚的 30 週均線，須嚴密提防頭部成形，"
            "檢視追蹤停損位置並暫停新資金投入。"
        ),
    },
    "TRANSITION_4_TO_1": {
        "stage_name": "過渡警戒：四轉一（反彈）",
        "short_label": "過渡警戒（四轉一反彈）",
        "action_short": "視為空頭反彈，均線仍下彎不可買進。",
        "discipline": (
            "原著戒律明確規定：30 週均線仍處於下降狀態時，"
            "即使價格站上均線，也絕對不可進場做多。"
        ),
    },
}


def _last_completed_us_friday(now_utc: datetime | None = None) -> date:
    """回傳截至目前為止，最近一個已完成美股收盤的週五日期（美東時間）。"""
    now_et = (now_utc or datetime.now(timezone.utc)).astimezone(US_EASTERN_TZ)
    wd = now_et.weekday()  # 0=Mon .. 4=Fri, 5=Sat, 6=Sun

    if wd == 4 and now_et.hour >= 16:
        return now_et.date()
    if wd == 5:
        return now_et.date() - timedelta(days=1)
    if wd == 6:
        return now_et.date() - timedelta(days=2)

    # 週一～週四，或週五美東 16:00 收盤前：退回上週五
    days_back = (wd - 4) % 7
    if days_back == 0:
        days_back = 7
    return now_et.date() - timedelta(days=days_back)


def _compute_wma_series(closes: list[float], period: int = 30) -> list[float | None]:
    """計算加權移動平均線序列（第 i 筆權重為 i，30 週總權重為 465）。"""
    denom = period * (period + 1) / 2.0
    out: list[float | None] = [None] * len(closes)
    for idx in range(period - 1, len(closes)):
        window = closes[idx - period + 1 : idx + 1]
        weighted_sum = sum((i + 1) * val for i, val in enumerate(window))
        out[idx] = weighted_sum / denom
    return out


def _compute_sma_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    for idx in range(period - 1, len(values)):
        window = values[idx - period + 1 : idx + 1]
        out[idx] = sum(window) / period
    return out


def _fetch_confirmed_weekly_and_latest_daily(
    symbol: str,
    last_friday: date,
) -> tuple[list[tuple[date, float, float]], tuple[date, float] | None]:
    """抓取至少 2 年週線（自動排除未收完的本週週 K），並抓取最新日線收盤價。

    回傳：
      - weekly_bars: [(week_start_date, close, high), ...]
      - latest_daily: (daily_date, daily_close) | None
    """
    ticker = yf.Ticker(symbol)
    wk_df = ticker.history(period="2y", interval="1wk", auto_adjust=False)
    if wk_df is None or wk_df.empty:
        raise RuntimeError(f"{symbol} 無法取得週線歷史資料")

    wk_df = wk_df.dropna(subset=["Close", "High"])
    weekly_bars: list[tuple[date, float, float]] = []
    for ts, row in wk_df.iterrows():
        bar_date = ts.date()
        # 排除週一開始日大於「最近已完成週五」的未收完週 K
        if bar_date > last_friday:
            continue
        weekly_bars.append((bar_date, float(row["Close"]), float(row["High"])))

    if len(weekly_bars) < 35:
        raise RuntimeError(f"{symbol} 有效週線筆數不足（僅 {len(weekly_bars)} 週，至少需 35 週）")

    latest_daily: tuple[date, float] | None = None
    try:
        d_df = ticker.history(period="10d", interval="1d", auto_adjust=False)
        if d_df is not None and not d_df.empty:
            d_df = d_df.dropna(subset=["Close"])
            if not d_df.empty:
                latest_daily = (d_df.index[-1].date(), float(d_df.iloc[-1]["Close"]))
    except Exception as exc:
        logger.debug("取得 %s 最新日線收盤價失敗（可忽略）: %s", symbol, exc)

    return weekly_bars, latest_daily


def _classify_stage(
    close_t: float,
    wma_t: float,
    slope_4w_pct: float,
    drawdown_52w_pct: float,
    prior_26w_declining: bool,
) -> str:
    """依 stan_weinstein.md 第 3 節四階段決策樹指派唯一狀態碼。"""
    if close_t > wma_t and slope_4w_pct > SLOPE_THRESHOLD_PCT:
        return "STAGE_2"
    if close_t < wma_t and slope_4w_pct < -SLOPE_THRESHOLD_PCT:
        return "STAGE_4"
    if close_t < wma_t and slope_4w_pct > SLOPE_THRESHOLD_PCT:
        return "TRANSITION_2_TO_3"
    if close_t > wma_t and slope_4w_pct < -SLOPE_THRESHOLD_PCT:
        return "TRANSITION_4_TO_1"

    # 均線走平：-0.5% <= slope <= +0.5%
    if prior_26w_declining or drawdown_52w_pct <= DRAWDOWN_LOW_ZONE_PCT:
        return "STAGE_1"
    return "STAGE_3"


def _compute_rs_trend(
    target_bars: list[tuple[date, float, float]],
    bench_bars: list[tuple[date, float, float]],
) -> dict[str, Any]:
    """計算相對 S&P 500 的相對強度 RS、10 週均線與近 4 週斜率趨勢。"""
    bench_map = {d: c for d, c, _ in bench_bars if c > 0}
    rs_values: list[float] = []
    for d, c, _ in target_bars:
        bc = bench_map.get(d)
        if bc:
            rs_values.append(c / bc)

    if len(rs_values) < 12:
        return {"rs_trend_code": "Neutral", "rs_trend_zh": "資料不足"}

    rs_ma10 = _compute_sma_series(rs_values, period=10)
    curr_rs = rs_values[-1]
    curr_ma10 = rs_ma10[-1]
    rs_4w_ago = rs_values[-5]
    rs_slope_4w_pct = ((curr_rs - rs_4w_ago) / rs_4w_ago) * 100.0 if rs_4w_ago else 0.0

    if curr_ma10 is not None and curr_rs > curr_ma10 and rs_slope_4w_pct > 0:
        return {
            "rs_trend_code": "Outperforming",
            "rs_trend_zh": "強勢（跑贏標普 500）",
            "rs_slope_4w_pct": round(rs_slope_4w_pct, 2),
        }
    if curr_ma10 is not None and curr_rs < curr_ma10 and rs_slope_4w_pct < 0:
        return {
            "rs_trend_code": "Underperforming",
            "rs_trend_zh": "弱勢（落後標普 500）",
            "rs_slope_4w_pct": round(rs_slope_4w_pct, 2),
        }
    return {
        "rs_trend_code": "Neutral",
        "rs_trend_zh": "中性（與標普 500 同步）",
        "rs_slope_4w_pct": round(rs_slope_4w_pct, 2),
    }


def _evaluate_midweek_alert(
    stage_code: str,
    wma_30: float,
    live_close: float | None,
    live_bias_pct: float | None,
) -> str | None:
    if live_close is None or live_bias_pct is None:
        return None
    if stage_code == "STAGE_2" and live_close < wma_30:
        return "週中即時跌破 30 週均線，須警戒轉弱！"
    if stage_code == "STAGE_4" and live_close > wma_30:
        return "週中站上仍下彎的 30 週均線（空頭反彈，仍不可買進）"
    if stage_code == "STAGE_2" and live_bias_pct > EXTENDED_BIAS_PCT:
        return f"即時乖離達 +{live_bias_pct:.2f}%（超過 +15%），勿追高"
    if stage_code == "STAGE_1" and live_close > wma_30 and live_bias_pct >= 1.5:
        return "週中向上突破 30 週均線，觀察週五收盤是否確認進入第二階段"
    if stage_code == "STAGE_3" and live_close < wma_30 and live_bias_pct <= -1.5:
        return "週中跌破 30 週均線，提防跌入第四階段"
    return None


def analyze_weinstein_stages() -> dict[str, Any]:
    """針對三大核心指數執行完整史丹·溫斯坦四階段週線分析。"""
    last_friday = _last_completed_us_friday()
    logger.info("正在執行史丹·溫斯坦三大指數四階段分析（正式週線基準：%s 週五收盤）...", last_friday)

    raw_weekly: dict[str, list[tuple[date, float, float]]] = {}
    raw_daily: dict[str, tuple[date, float] | None] = {}

    for sym, _ in WEINSTEIN_INDICES:
        try:
            wk_bars, latest_d = _fetch_confirmed_weekly_and_latest_daily(sym, last_friday)
            raw_weekly[sym] = wk_bars
            raw_daily[sym] = latest_d
        except Exception as exc:
            logger.warning("溫斯坦週線資料抓取失敗 (%s): %s", sym, exc)

    bench_bars = raw_weekly.get(BENCHMARK_SYMBOL, [])
    results: list[dict[str, Any]] = []

    for sym, name in WEINSTEIN_INDICES:
        bars = raw_weekly.get(sym)
        if not bars:
            results.append({"symbol": sym, "name": name, "error": "無法取得週線資料"})
            continue

        closes = [c for _, c, _ in bars]
        highs = [h for _, _, h in bars]
        wma_series = _compute_wma_series(closes, period=30)
        sma_series = _compute_sma_series(closes, period=30)

        close_t = closes[-1]
        wma_t = wma_series[-1]
        sma_t = sma_series[-1]
        wma_4w_ago = wma_series[-5]

        if wma_t is None or wma_4w_ago is None or sma_t is None:
            results.append({"symbol": sym, "name": name, "error": "均線歷史長度不足"})
            continue

        slope_4w_pct = ((wma_t - wma_4w_ago) / wma_4w_ago) * 100.0
        bias_30w_pct = ((close_t - wma_t) / wma_t) * 100.0
        high_52w = max(highs[-52:])
        drawdown_52w_pct = ((close_t - high_52w) / high_52w) * 100.0 if high_52w else 0.0

        # 檢查過去 26 週內是否曾處於下跌趨勢（用來區分第一階段底部 vs 第三階段頂部）
        prior_26w_declining = False
        if len(wma_series) >= 27 and wma_series[-27] is not None:
            prior_26w_declining = wma_t < wma_series[-27]

        stage_code = _classify_stage(
            close_t=close_t,
            wma_t=wma_t,
            slope_4w_pct=slope_4w_pct,
            drawdown_52w_pct=drawdown_52w_pct,
            prior_26w_declining=prior_26w_declining,
        )
        meta = STAGE_METADATA[stage_code]

        if slope_4w_pct > SLOPE_THRESHOLD_PCT:
            slope_direction = "上揚"
        elif slope_4w_pct < -SLOPE_THRESHOLD_PCT:
            slope_direction = "下彎"
        else:
            slope_direction = "走平"

        extended = stage_code == "STAGE_2" and bias_30w_pct > EXTENDED_BIAS_PCT

        if sym == BENCHMARK_SYMBOL:
            rs_info = {"rs_trend_code": "Benchmark", "rs_trend_zh": "大盤基準"}
        elif bench_bars:
            rs_info = _compute_rs_trend(bars, bench_bars)
        else:
            rs_info = {"rs_trend_code": "Neutral", "rs_trend_zh": "無法比對"}

        # 計算平日最新日線收盤相對 30W WMA 的即時乖離與週中警戒
        latest_d = raw_daily.get(sym)
        live_date_str: str | None = None
        live_close: float | None = None
        live_bias_pct: float | None = None
        is_midweek = False
        if latest_d is not None:
            d_date, d_close = latest_d
            live_date_str = d_date.strftime("%Y-%m-%d")
            live_close = round(d_close, 2)
            live_bias_pct = round(((d_close - wma_t) / wma_t) * 100.0, 2)
            is_midweek = d_date > last_friday

        midweek_alert = _evaluate_midweek_alert(
            stage_code=stage_code,
            wma_30=wma_t,
            live_close=live_close if is_midweek else None,
            live_bias_pct=live_bias_pct if is_midweek else None,
        )

        item = {
            "symbol": sym,
            "name": name,
            "weekly_close": round(close_t, 2),
            "wma_30": round(wma_t, 2),
            "sma_30": round(sma_t, 2),
            "slope_4w_pct": round(slope_4w_pct, 2),
            "slope_direction": slope_direction,
            "bias_30w_pct": round(bias_30w_pct, 2),
            "drawdown_52w_pct": round(drawdown_52w_pct, 2),
            "extended": extended,
            "rs_trend_code": rs_info["rs_trend_code"],
            "rs_trend_zh": rs_info["rs_trend_zh"],
            "stage_code": stage_code,
            "stage_name": meta["stage_name"],
            "short_label": meta["short_label"],
            "action_short": meta["action_short"],
            "discipline": meta["discipline"],
            "is_midweek_reference": is_midweek,
            "latest_daily_date": live_date_str,
            "latest_daily_close": live_close,
            "live_bias_30w_pct": live_bias_pct,
            "midweek_alert": midweek_alert,
        }
        results.append(item)
        logger.info(
            "溫斯坦判讀 [%s] %s｜30W WMA=%.2f｜斜率=%+.2f%%(%s)｜週乖離=%+.2f%%",
            sym,
            meta["stage_name"],
            wma_t,
            slope_4w_pct,
            slope_direction,
            bias_30w_pct,
        )

    return {
        "confirmed_week_ending": last_friday.strftime("%Y-%m-%d"),
        "indices": results,
    }
