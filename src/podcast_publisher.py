"""維護 GitHub Pages 私人 Podcast RSS、latest.mp3（供 iPhone 捷徑）與大字體網頁播放器。"""

from __future__ import annotations

import html
import json
import logging
import shutil
from datetime import datetime
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw

from .config import AppConfig

logger = logging.getLogger(__name__)


def _format_duration_hhmmss(seconds: int) -> str:
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _ensure_cover_png(cover_path: Path) -> None:
    """產生 Apple Podcasts 規範的 1400x1400 乾淨封面圖（避免 RSS 封面驗證失敗）。"""
    if cover_path.exists():
        return
    size = 1400
    img = Image.new("RGB", (size, size), color=(15, 23, 42))
    draw = ImageDraw.Draw(img)

    # 柔和深藍漸層背景
    for y in range(size):
        ratio = y / size
        r = int(15 + (30 - 15) * ratio)
        g = int(23 + (58 - 23) * ratio)
        b = int(42 + (95 - 42) * ratio)
        draw.line([(0, y), (size, y)], fill=(r, g, b))

    # 裝飾卡片框與上升走勢折線圖圖示
    draw.rounded_rectangle([(120, 120), (1280, 1280)], radius=90, outline=(217, 119, 6), width=14)
    points = [(240, 960), (470, 790), (670, 860), (920, 520), (1140, 360)]
    draw.line(points, fill=(245, 158, 11), width=36, joint="curve")
    for px, py in points:
        draw.ellipse([(px - 28, py - 28), (px + 28, py + 28)], fill=(254, 243, 199))

    # 簡潔太陽圓點象徵晨間早報
    draw.ellipse([(240, 240), (420, 420)], fill=(251, 191, 36))

    img.save(str(cover_path), format="PNG", optimize=True)


def publish_podcast_site(
    cfg: AppConfig,
    dt_taipei: datetime,
    episode_title: str,
    summary_text: str,
    mp3_path: Path,
    duration_sec: int,
    size_bytes: int,
) -> dict[str, str]:
    """將 MP3 發布至 docs/<secret_path>/，並更新 latest.mp3、feed.xml 與大字體網頁播放器。"""
    site_dir = cfg.docs_dir / cfg.podcast_secret_path
    episodes_dir = site_dir / "episodes"
    episodes_dir.mkdir(parents=True, exist_ok=True)

    # 根目錄放空白 index.html 與 .nojekyll，避免別人瀏覽根目錄就看到私人路徑
    cfg.docs_dir.mkdir(parents=True, exist_ok=True)
    (cfg.docs_dir / ".nojekyll").write_text("", encoding="utf-8")
    root_index = cfg.docs_dir / "index.html"
    if not root_index.exists():
        root_index.write_text(
            "<!DOCTYPE html><html lang='zh-Hant'><head><meta charset='utf-8'><meta name='robots' content='noindex,nofollow'>"
            "<title>Private Audio Service</title></head><body style='font-family:sans-serif;padding:40px;color:#64748b;'>"
            "<h1>Private Briefing Service</h1><p>請使用您的專屬私人連結存取每日美股早報。</p></body></html>",
            encoding="utf-8",
        )

    cover_path = site_dir / "cover.png"
    _ensure_cover_png(cover_path)

    date_slug = dt_taipei.strftime("%Y-%m-%d")
    ep_filename = f"{date_slug}.mp3"
    ep_dest = episodes_dir / ep_filename
    shutil.copy2(mp3_path, ep_dest)

    # 固定檔名 latest.mp3，方便 iPhone 捷徑直接抓取播放
    shutil.copy2(mp3_path, site_dir / "latest.mp3")

    # 讀取並更新 episodes.json（保留最新 N 天，自動清理舊檔節省 GitHub 空間）
    meta_path = site_dir / "episodes.json"
    episodes: list[dict[str, Any]] = []
    if meta_path.exists():
        try:
            episodes = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            episodes = []

    episodes = [ep for ep in episodes if ep.get("date") != date_slug]
    episodes.insert(
        0,
        {
            "date": date_slug,
            "title": episode_title,
            "summary": summary_text[:500],
            "filename": ep_filename,
            "pub_rfc2822": format_datetime(dt_taipei),
            "duration_sec": duration_sec,
            "duration_fmt": _format_duration_hhmmss(duration_sec),
            "size_bytes": size_bytes,
        },
    )

    # 清理超過保留天數的舊 MP3
    kept = episodes[: cfg.podcast_keep_days]
    kept_files = {ep["filename"] for ep in kept}
    for old_mp3 in episodes_dir.glob("*.mp3"):
        if old_mp3.name not in kept_files:
            old_mp3.unlink(missing_ok=True)
            logger.info("已清理過期 Podcast MP3：%s（Google Drive 仍永久保留）", old_mp3.name)

    meta_path.write_text(json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")

    base_url = f"{cfg.podcast_base_url}/{cfg.podcast_secret_path}" if cfg.podcast_base_url else f"./"
    base_url_clean = base_url.rstrip("/")

    # 產出標準 Apple Podcasts RSS 2.0 XML
    feed_xml = _render_rss_xml(kept, base_url_clean, dt_taipei)
    (site_dir / "feed.xml").write_text(feed_xml, encoding="utf-8")

    # 產出大字體手機播放頁面（備援重播、倍速調整與 AirPlay 使用）
    player_html = _render_large_font_player(kept)
    (site_dir / "index.html").write_text(player_html, encoding="utf-8")

    logger.info("已更新私人 Podcast RSS 與 latest.mp3：%s", site_dir)
    return {
        "feed_url": f"{base_url_clean}/feed.xml",
        "latest_mp3_url": f"{base_url_clean}/latest.mp3",
        "player_url": f"{base_url_clean}/index.html",
    }


def _render_rss_xml(episodes: list[dict[str, Any]], base_url: str, now_dt: datetime) -> str:
    items_xml: list[str] = []
    for ep in episodes:
        audio_url = f"{base_url}/episodes/{ep['filename']}"
        title = escape(ep["title"])
        desc = escape(ep.get("summary") or ep["title"])
        guid = escape(f"us-stock-brief-{ep['date']}")
        pub_date = escape(ep["pub_rfc2822"])
        duration = escape(ep["duration_fmt"])
        size_bytes = int(ep.get("size_bytes", 0))

        items_xml.append(
            f"""    <item>
      <title>{title}</title>
      <description>{desc}</description>
      <guid isPermaLink="false">{guid}</guid>
      <pubDate>{pub_date}</pubDate>
      <enclosure url="{escape(audio_url)}" length="{size_bytes}" type="audio/mpeg" />
      <itunes:duration>{duration}</itunes:duration>
      <itunes:explicit>false</itunes:explicit>
    </item>"""
        )

    joined_items = "\n".join(items_xml)
    cover_url = escape(f"{base_url}/cover.png")
    site_link = escape(f"{base_url}/index.html")
    build_date = escape(format_datetime(now_dt))

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <channel>
    <title>我的美股晨間深度早報</title>
    <link>{site_link}</link>
    <language>zh-tw</language>
    <description>每日早晨 06:30 前自動產出的隔夜美股大市、總經大事與個人自選股 6–10 分鐘深度 Podcast。</description>
    <lastBuildDate>{build_date}</lastBuildDate>
    <itunes:author>AI 美股早報主播</itunes:author>
    <itunes:summary>每日早晨自動整理隔夜美股大盤、總經事件與個人自選股深度分析。</itunes:summary>
    <itunes:explicit>false</itunes:explicit>
    <itunes:category text="Business">
      <itunes:category text="Investing" />
    </itunes:category>
    <itunes:image href="{cover_url}" />
    <itunes:block>yes</itunes:block>
{joined_items}
  </channel>
</rss>
"""


def _render_large_font_player(episodes: list[dict[str, Any]]) -> str:
    cards: list[str] = []
    for idx, ep in enumerate(episodes):
        badge = "<span class='tag'>最新一集</span>" if idx == 0 else ""
        t = html.escape(ep["title"])
        d = html.escape(ep["date"])
        dur = html.escape(ep["duration_fmt"])
        summary = html.escape(ep.get("summary") or "")
        src = html.escape(f"episodes/{ep['filename']}")
        cards.append(
            f"""<article class="card">
  <div class="meta">{badge} <span>{d}</span> · <span>片長 {dur}</span></div>
  <h2>{t}</h2>
  <p class="summary">{summary}</p>
  <audio controls preload="none" src="{src}"></audio>
</article>"""
        )

    cards_html = "\n".join(cards)
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex,nofollow" />
<title>我的美股晨間深度早報（語音播放器）</title>
<style>
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif;
    background: #F8FAFC;
    color: #0F172A;
    margin: 0;
    padding: 20px 16px 48px;
    font-size: 20px;
    line-height: 1.7;
  }}
  .wrap {{ max-width: 720px; margin: 0 auto; }}
  header {{
    background: #0F172A;
    color: #FFFFFF;
    padding: 24px;
    border-radius: 16px;
    margin-bottom: 22px;
  }}
  header h1 {{ margin: 0 0 8px; font-size: 28px; line-height: 1.3; }}
  header p {{ margin: 0; font-size: 18px; color: #CBD5E1; }}
  .speed-bar {{
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    margin-bottom: 20px;
    align-items: center;
  }}
  .speed-btn {{
    font-size: 18px;
    padding: 10px 16px;
    border-radius: 10px;
    border: 2px solid #1E3A5F;
    background: #FFFFFF;
    color: #1E3A5F;
    font-weight: 700;
    cursor: pointer;
  }}
  .speed-btn.active {{
    background: #1E3A5F;
    color: #FFFFFF;
  }}
  .card {{
    background: #FFFFFF;
    border: 2px solid #E2E8F0;
    border-radius: 16px;
    padding: 22px;
    margin-bottom: 20px;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.05);
  }}
  .meta {{ font-size: 17px; color: #475569; margin-bottom: 8px; }}
  .tag {{
    display: inline-block;
    background: #B91C1C;
    color: #FFFFFF;
    font-size: 15px;
    font-weight: 700;
    padding: 2px 10px;
    border-radius: 999px;
    margin-right: 8px;
  }}
  .card h2 {{ margin: 0 0 10px; font-size: 23px; line-height: 1.4; }}
  .summary {{ margin: 0 0 16px; font-size: 18px; color: #334155; }}
  audio {{ width: 100%; height: 52px; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>美股晨間深度早報</h1>
    <p>大字體語音播放頁 · 支援 iPhone 擴音與 AirPlay 投放至 HomePod mini</p>
  </header>
  <div class="speed-bar">
    <strong>播放倍速：</strong>
    <button class="speed-btn" onclick="setSpeed(0.9, this)">0.9x 慢速</button>
    <button class="speed-btn active" onclick="setSpeed(1.0, this)">1.0x 正常</button>
    <button class="speed-btn" onclick="setSpeed(1.25, this)">1.25x 稍快</button>
    <button class="speed-btn" onclick="setSpeed(1.5, this)">1.5x 快速</button>
  </div>
  {cards_html}
</div>
<script>
function setSpeed(rate, btn) {{
  document.querySelectorAll('audio').forEach(a => a.playbackRate = rate);
  document.querySelectorAll('.speed-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
}}
</script>
</body>
</html>
"""
