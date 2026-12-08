"""將 Markdown 書面報告轉為「大字體、高對比、手機與長輩閱讀友善」的精美 PDF。"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

import markdown
from weasyprint import HTML

logger = logging.getLogger(__name__)

STAGE_BADGE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(第二階段[：:]上升階段|第二階段（上升）)"), "badge-stage2"),
    (re.compile(r"(第四階段[：:]下降階段|第四階段（下降）)"), "badge-stage4"),
    (re.compile(r"(第一階段[：:]底部階段|第一階段（底部）|第三階段[：:]頂部階段|第三階段（頂部）)"), "badge-stage13"),
    (
        re.compile(
            r"(過渡警戒[：:]二轉三（轉弱）|過渡警戒（二轉三轉弱）|過渡警戒[：:]四轉一（反彈）|過渡警戒（四轉一反彈）)"
        ),
        "badge-stage-warn",
    ),
]


def _highlight_badges(html_body: str) -> str:
    """自動為漲跌幅百分比 (+X.XX% / -X.XX%) 與溫斯坦四階段標籤套用高對比彩色徽章。"""
    pct_pattern = re.compile(r"(?<![A-Za-z0-9\"'=/-])([+-]\d+(?:\.\d+)?%)(?![A-Za-z0-9\"'=])")

    parts = re.split(r"(<[^>]+>)", html_body)
    for idx, part in enumerate(parts):
        if part.startswith("<"):
            continue

        # 1. 套用溫斯坦四階段彩色標籤
        updated = part
        for stage_re, cls_name in STAGE_BADGE_PATTERNS:
            updated = stage_re.sub(rf'<span class="{cls_name}">\1</span>', updated)

        # 2. 套用漲跌幅百分比紅綠標籤（避免重複包到已插入的 span 屬性）
        sub_parts = re.split(r"(<[^>]+>)", updated)
        for j, sp in enumerate(sub_parts):
            if sp.startswith("<"):
                continue

            def _repl(match: re.Match[str]) -> str:
                val = match.group(1)
                cls = "badge-up" if val.startswith("+") else "badge-down"
                return f'<span class="{cls}">{val}</span>'

            sub_parts[j] = pct_pattern.sub(_repl, sp)

        parts[idx] = "".join(sub_parts)
    return "".join(parts)


def _build_css(color_scheme: str = "tw") -> str:
    if color_scheme == "us":
        up_fg, up_bg = "#14532D", "#DCFCE7"
        down_fg, down_bg = "#991B1B", "#FEE2E2"
    else:
        # 台灣投資習慣：紅漲綠跌，採高對比溫和色系護眼
        up_fg, up_bg = "#B91C1C", "#FEE2E2"
        down_fg, down_bg = "#166534", "#DCFCE7"

    return f"""
@page {{
    size: A4;
    margin: 16mm 14mm 18mm 14mm;
    @bottom-center {{
        content: "美股晨間深度早報  ·  第 " counter(page) " / " counter(pages) " 頁";
        font-family: "Noto Sans CJK TC", "Noto Sans TC", "Microsoft JhengHei", "PingFang TC", sans-serif;
        font-size: 11pt;
        color: #4B5563;
    }}
}}

* {{
    box-sizing: border-box;
}}

body {{
    font-family: "Noto Sans CJK TC", "Noto Sans TC", "Microsoft JhengHei", "PingFang TC", sans-serif;
    font-size: 15.5pt;
    line-height: 1.85;
    color: #111827;
    background-color: #FFFFFF;
    margin: 0;
    padding: 0;
    word-break: break-word;
}}

.header-banner {{
    background: linear-gradient(135deg, #0F172A 0%, #1E3A5F 100%);
    color: #FFFFFF;
    padding: 18px 22px;
    border-radius: 12px;
    margin-bottom: 20px;
}}

.header-banner .eyebrow {{
    font-size: 11.5pt;
    letter-spacing: 0.08em;
    color: #CBD5E1;
    margin-bottom: 4px;
}}

.header-banner .meta {{
    font-size: 12pt;
    color: #E2E8F0;
    margin-top: 6px;
}}

h1 {{
    font-size: 22pt;
    line-height: 1.35;
    color: #0F172A;
    margin: 0 0 14px 0;
    padding-bottom: 10px;
    border-bottom: 3px solid #1E3A5F;
}}

h2 {{
    font-size: 18pt;
    line-height: 1.4;
    color: #1E3A5F;
    margin: 26px 0 12px 0;
    padding: 8px 14px;
    background-color: #F1F5F9;
    border-left: 6px solid #1E3A5F;
    border-radius: 4px;
    page-break-after: avoid;
    break-after: avoid;
}}

h3 {{
    font-size: 16pt;
    line-height: 1.45;
    color: #111827;
    margin: 18px 0 8px 0;
    page-break-after: avoid;
    break-after: avoid;
}}

p {{
    margin: 0 0 12px 0;
}}

blockquote {{
    margin: 14px 0 18px 0;
    padding: 14px 18px;
    background-color: #FFFBEB;
    border-left: 6px solid #D97706;
    border-radius: 6px;
    font-size: 15.5pt;
    color: #1F2937;
    break-inside: avoid;
}}

blockquote p:last-child {{
    margin-bottom: 0;
}}

ul, ol {{
    margin: 8px 0 14px 0;
    padding-left: 26px;
}}

li {{
    margin-bottom: 8px;
}}

strong {{
    color: #0F172A;
    font-weight: 700;
}}

table {{
    width: 100%;
    border-collapse: collapse;
    margin: 14px 0 20px 0;
    font-size: 12.8pt;
    line-height: 1.55;
}}

thead {{
    display: table-header-group;
}}

tr {{
    break-inside: avoid;
    page-break-inside: avoid;
}}

th {{
    background-color: #1E3A5F;
    color: #FFFFFF;
    font-weight: 700;
    text-align: left;
    padding: 9px 7px;
    border: 1px solid #CBD5E1;
}}

td {{
    padding: 9px 7px;
    border: 1px solid #CBD5E1;
    vertical-align: top;
}}

tbody tr:nth-child(even) {{
    background-color: #F8FAFC;
}}

.badge-up {{
    display: inline-block;
    padding: 1px 6px;
    border-radius: 4px;
    font-weight: 700;
    color: {up_fg};
    background-color: {up_bg};
    white-space: nowrap;
}}

.badge-down {{
    display: inline-block;
    padding: 1px 6px;
    border-radius: 4px;
    font-weight: 700;
    color: {down_fg};
    background-color: {down_bg};
    white-space: nowrap;
}}

.badge-stage2 {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 5px;
    font-weight: 700;
    color: {up_fg};
    background-color: {up_bg};
    border: 1px solid {up_fg};
}}

.badge-stage4 {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 5px;
    font-weight: 700;
    color: {down_fg};
    background-color: {down_bg};
    border: 1px solid {down_fg};
}}

.badge-stage13 {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 5px;
    font-weight: 700;
    color: #1E40AF;
    background-color: #DBEAFE;
    border: 1px solid #1E40AF;
}}

.badge-stage-warn {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 5px;
    font-weight: 700;
    color: #92400E;
    background-color: #FEF3C7;
    border: 1px solid #D97706;
}}

a {{
    color: #1D4ED8;
    text-decoration: underline;
    word-break: break-all;
}}

hr {{
    border: none;
    border-top: 2px solid #E2E8F0;
    margin: 20px 0;
}}

.footer-note {{
    margin-top: 24px;
    padding: 12px 14px;
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    font-size: 12pt;
    color: #4B5563;
}}
"""


def export_markdown_to_pdf(
    markdown_text: str,
    pdf_path: Path,
    dt_taipei: datetime,
    color_scheme: str = "tw",
) -> Path:
    """將 Markdown 轉成大字體、高對比 PDF 檔案。"""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)

    html_body = markdown.markdown(
        markdown_text,
        extensions=["tables", "fenced_code", "nl2br", "sane_lists"],
    )
    html_body = _highlight_badges(html_body)

    generated_str = dt_taipei.strftime("%Y/%m/%d %H:%M（台灣時間）")
    color_hint = "台灣習慣：紅漲綠跌" if color_scheme == "tw" else "美股習慣：綠漲紅跌"

    full_html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8" />
<style>
{_build_css(color_scheme)}
</style>
</head>
<body>
  <div class="header-banner">
    <div class="eyebrow">US STOCK MORNING BRIEFING · AI 深度早報 ＆ 溫斯坦四階段</div>
    <div class="meta">產出時間：{generated_str}　｜　色標：{color_hint}　｜　大字護眼版</div>
  </div>
  {html_body}
  <div class="footer-note">
    免責聲明：本早報由 AI 自動整理公開市場行情、CNN 情緒指標、溫斯坦週線量化公式與財經新聞，僅供個人資訊彙整與研究參考，不構成任何投資建議或買賣保證。
  </div>
</body>
</html>
"""

    logger.info("正在輸出大字體 PDF：%s", pdf_path)
    HTML(string=full_html).write_pdf(str(pdf_path))
    return pdf_path
