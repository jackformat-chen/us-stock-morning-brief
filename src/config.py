"""集中管理環境變數、排程模式與路徑設定。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

TAIPEI_TZ = timezone(timedelta(hours=8))
PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class AppConfig:
    gemini_api_key: str
    gemini_model: str
    google_service_account_json: str
    google_drive_folder_id: str
    podcast_style: str  # "dual" | "single"
    tts_rate: str
    color_scheme: str  # "tw" | "us"
    podcast_base_url: str
    podcast_secret_path: str
    podcast_keep_days: int
    brief_mode_override: str  # "" | "daily" | "weekly_review" | "week_ahead"
    output_dir: Path
    docs_dir: Path
    local_watchlist_path: Path

    @classmethod
    def from_env(cls) -> "AppConfig":
        podcast_style = os.getenv("PODCAST_STYLE", "dual").strip().lower()
        if podcast_style not in {"dual", "single"}:
            podcast_style = "dual"

        color_scheme = os.getenv("COLOR_SCHEME", "tw").strip().lower()
        if color_scheme not in {"tw", "us"}:
            color_scheme = "tw"

        secret_path = os.getenv("PODCAST_SECRET_PATH", "private-brief").strip().strip("/")
        if not secret_path:
            secret_path = "private-brief"

        try:
            keep_days = max(3, int(os.getenv("PODCAST_KEEP_DAYS", "14")))
        except ValueError:
            keep_days = 14

        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
            google_service_account_json=os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip(),
            google_drive_folder_id=os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip(),
            podcast_style=podcast_style,
            tts_rate=os.getenv("TTS_RATE", "-3%").strip() or "-3%",
            color_scheme=color_scheme,
            podcast_base_url=os.getenv("PODCAST_BASE_URL", "").strip().rstrip("/"),
            podcast_secret_path=secret_path,
            podcast_keep_days=keep_days,
            brief_mode_override=os.getenv("BRIEF_MODE", "").strip().lower(),
            output_dir=PROJECT_ROOT / "output",
            docs_dir=PROJECT_ROOT / "docs",
            local_watchlist_path=PROJECT_ROOT / "watchlist.txt",
        )


def now_taipei() -> datetime:
    """回傳目前台灣時間 (UTC+8)。"""
    return datetime.now(TAIPEI_TZ)


def determine_brief_mode(dt_taipei: datetime, override: str = "") -> str:
    """依台灣時間星期幾決定當日早報模式。

    - 週二～週六 (weekday 1..5): daily（隔夜美股深度早報）
    - 週日 (weekday 6): weekly_review（本週美股總結與持股週報）
    - 週一 (weekday 0): week_ahead（本週財經大事、重要數據與財報前瞻）
    """
    if override in {"daily", "weekly_review", "week_ahead"}:
        return override

    wd = dt_taipei.weekday()  # 0=Mon, ..., 6=Sun
    if wd == 6:
        return "weekly_review"
    if wd == 0:
        return "week_ahead"
    return "daily"


def mode_display_title(mode: str) -> str:
    mapping = {
        "daily": "隔夜美股深度早報",
        "weekly_review": "本週美股總結與持股週報",
        "week_ahead": "本週美股財經大事與財報前瞻",
    }
    return mapping.get(mode, "美股深度早報")
