"""主程式入口：串聯讀取自選股 -> 抓行情/CNN/溫斯坦/新聞 -> Gemini 撰稿 -> 產出 PDF/MD/MP3 -> 上傳 Google Drive 與 Podcast RSS。"""

from __future__ import annotations

import argparse
import logging
import re
import sys

from .ai_generator import generate_markdown_report, generate_podcast_script
from .config import AppConfig, determine_brief_mode, mode_display_title, now_taipei
from .drive_client import GoogleDriveClient, load_local_watchlist
from .fear_greed import fetch_cnn_fear_and_greed
from .market_data import fetch_market_snapshot
from .news_fetcher import fetch_all_news
from .pdf_exporter import export_markdown_to_pdf
from .podcast_publisher import publish_podcast_site
from .tts_generator import generate_podcast_mp3
from .weinstein_analyzer import analyze_weinstein_stages

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


def _extract_short_summary(md_text: str) -> str:
    """從 Markdown 報告擷取「30 秒晨間總結」段落作為 Podcast 集數簡介。"""
    for line in md_text.splitlines():
        clean = line.strip()
        if clean.startswith(">"):
            text = re.sub(r"^>\s*", "", clean)
            text = re.sub(r"[*_`]", "", text).strip()
            if text:
                return text
    return "每日早晨自動整理的隔夜美股大市、溫斯坦四階段位階、CNN 市場情緒與個人自選股深度分析。"


def run_pipeline(local_only: bool = False) -> int:
    cfg = AppConfig.from_env()
    dt_taipei = now_taipei()
    brief_mode = determine_brief_mode(dt_taipei, override=cfg.brief_mode_override)
    title_label = mode_display_title(brief_mode)
    date_slug = dt_taipei.strftime("%Y-%m-%d")
    year_month = dt_taipei.strftime("%Y-%m")
    weekday_str = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"][dt_taipei.weekday()]

    logger.info("========== 啟動美股晨間早報系統 ==========")
    logger.info("台灣日期：%s（%s）｜模式：%s (%s)", date_slug, weekday_str, title_label, brief_mode)

    # 1. 初始化 Google Drive（若有設定）並取得最新自選股清單
    drive_client: GoogleDriveClient | None = None
    if not local_only and cfg.google_service_account_json and cfg.google_drive_folder_id:
        try:
            drive_client = GoogleDriveClient(cfg.google_service_account_json, cfg.google_drive_folder_id)
            watchlist = drive_client.fetch_watchlist(cfg.local_watchlist_path)
        except Exception as exc:
            logger.error("初始化 Google Drive 失敗，改用本機自選股清單：%s", exc)
            watchlist = load_local_watchlist(cfg.local_watchlist_path)
    else:
        logger.info("未啟用 Google Drive（本機測試模式或尚未設定金鑰），使用本機 watchlist.txt。")
        watchlist = load_local_watchlist(cfg.local_watchlist_path)

    # 2. 抓取美股大盤與自選股行情 + CNN 恐懼與貪婪指數 + 溫斯坦三大指數四階段 + 隔夜新聞
    market_data = fetch_market_snapshot(watchlist)
    fear_greed_data = fetch_cnn_fear_and_greed()
    try:
        weinstein_data = analyze_weinstein_stages()
    except Exception as exc:
        logger.warning("溫斯坦四階段分析過程發生異常（不中斷早報產出）: %s", exc)
        weinstein_data = {"confirmed_week_ending": None, "indices": [], "error": str(exc)}

    news_data = fetch_all_news(watchlist, brief_mode=brief_mode)

    # 3. 呼叫 Gemini 產出書面 Markdown 與 6–10 分鐘深度 Podcast 講稿
    md_text = generate_markdown_report(
        cfg=cfg,
        dt_taipei=dt_taipei,
        brief_mode=brief_mode,
        market_data=market_data,
        news_data=news_data,
        fear_greed_data=fear_greed_data,
        weinstein_data=weinstein_data,
    )
    podcast_segments = generate_podcast_script(cfg, dt_taipei, brief_mode, md_text)

    # 4. 輸出本機檔案（MD、大字體 PDF、MP3）
    out_dir = cfg.output_dir / year_month
    out_dir.mkdir(parents=True, exist_ok=True)
    file_prefix = f"{date_slug}_美股早報"
    md_path = out_dir / f"{file_prefix}.md"
    pdf_path = out_dir / f"{file_prefix}.pdf"
    mp3_path = out_dir / f"{file_prefix}.mp3"

    md_path.write_text(md_text, encoding="utf-8")
    logger.info("已儲存 Markdown 書面檔：%s", md_path)

    export_markdown_to_pdf(md_text, pdf_path, dt_taipei=dt_taipei, color_scheme=cfg.color_scheme)
    mp3_path, duration_sec, size_bytes = generate_podcast_mp3(
        podcast_segments,
        mp3_path=mp3_path,
        rate=cfg.tts_rate,
    )

    # 5. 上傳至 Google Drive
    if drive_client is not None:
        logger.info("正在上傳今日 PDF / Markdown / MP3 至 Google Drive...")
        drive_client.upload_daily_bundle(year_month=year_month, pdf_path=pdf_path, md_path=md_path, mp3_path=mp3_path)
    else:
        logger.info("跳過 Google Drive 上傳（檔案已保留於 %s）。", out_dir)

    # 6. 發布私人 Podcast RSS、latest.mp3（供 iPhone 捷徑）與大字體網頁播放器
    episode_title = f"{dt_taipei.strftime('%m/%d')}（{weekday_str}）{title_label}"
    summary_text = _extract_short_summary(md_text)
    urls = publish_podcast_site(
        cfg=cfg,
        dt_taipei=dt_taipei,
        episode_title=episode_title,
        summary_text=summary_text,
        mp3_path=mp3_path,
        duration_sec=duration_sec,
        size_bytes=size_bytes,
    )

    logger.info("========== 今日早報產出全部完成！ ==========")
    logger.info("Podcast RSS 網址：%s", urls["feed_url"])
    logger.info("最新 MP3 直連網址（iPhone 捷徑用）：%s", urls["latest_mp3_url"])
    logger.info("大字體網頁播放器：%s", urls["player_url"])
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="美股隔夜 AI 晨間早報與深度 Podcast 產生器")
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="只在本機產出 PDF / Markdown / MP3，不上傳至 Google Drive",
    )
    args = parser.parse_args()
    sys.exit(run_pipeline(local_only=args.local_only))


if __name__ == "__main__":
    main()
