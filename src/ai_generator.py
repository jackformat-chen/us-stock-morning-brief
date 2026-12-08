"""使用 Google Gemini API 產出結構化繁體中文書面報告與 6-10 分鐘深度 Podcast 講稿。"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime
from typing import Any

from google import genai
from google.genai import types

from .config import AppConfig, mode_display_title

logger = logging.getLogger(__name__)

FALLBACK_TEXT_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]


def _generate_with_retry(
    client: genai.Client,
    primary_model: str,
    contents: str,
    config: types.GenerateContentConfig,
) -> Any:
    """遇到 Gemini 503/429 瞬間塞車時自動退避重試，必要時切換備用模型。"""
    models_to_try = [primary_model] + [m for m in FALLBACK_TEXT_MODELS if m != primary_model]
    last_exc: Exception | None = None

    for model_name in models_to_try:
        for attempt, delay in enumerate((0, 8, 20), start=1):
            if delay:
                logger.info("等待 %d 秒後重試模型 %s（第 %d 次）...", delay, model_name, attempt)
                time.sleep(delay)
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                last_exc = exc
                err_str = str(exc)
                if "503" in err_str or "429" in err_str or "UNAVAILABLE" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    logger.warning("模型 %s 暫時忙碌（第 %d 次）：%s", model_name, attempt, exc)
                    continue
                logger.warning("模型 %s 發生非暫時性錯誤，改試下一個備用模型：%s", model_name, exc)
                break

    raise RuntimeError(f"所有 Gemini 文字模型均暫時無法回應：{last_exc}") from last_exc


def _build_context_payload(
    dt_taipei: datetime,
    brief_mode: str,
    market_data: dict[str, Any],
    news_data: dict[str, Any],
    fear_greed_data: dict[str, Any] | None = None,
    weinstein_data: dict[str, Any] | None = None,
) -> str:
    payload = {
        "taipei_date": dt_taipei.strftime("%Y-%m-%d"),
        "taipei_weekday": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"][dt_taipei.weekday()],
        "brief_mode": brief_mode,
        "brief_title": mode_display_title(brief_mode),
        "market_data": market_data,
        "cnn_fear_and_greed": fear_greed_data or {"display": "暫時無法取得"},
        "weinstein_stage_analysis": weinstein_data or {"indices": []},
        "news_data": news_data,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def generate_markdown_report(
    cfg: AppConfig,
    dt_taipei: datetime,
    brief_mode: str,
    market_data: dict[str, Any],
    news_data: dict[str, Any],
    fear_greed_data: dict[str, Any] | None = None,
    weinstein_data: dict[str, Any] | None = None,
) -> str:
    """呼叫 Gemini 生成適合長輩與手機閱讀的結構化繁體中文 Markdown 早報。"""
    if not cfg.gemini_api_key:
        raise RuntimeError("尚未設定 GEMINI_API_KEY，無法呼叫 Gemini AI。")

    client = genai.Client(api_key=cfg.gemini_api_key)
    date_str = dt_taipei.strftime("%Y年%m月%d日")
    weekday_str = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"][dt_taipei.weekday()]
    title_label = mode_display_title(brief_mode)

    mode_guidance = {
        "daily": (
            "這是「隔夜美股深度早報」。請聚焦台灣昨晚到今早之間發生的美股收盤表現、"
            "盤後重要財報或突發消息、總經動態，以及每檔自選股的漲跌原因；"
            "溫斯坦四階段部分請以「簡潔速覽」方式呈現三大指數上週五確認階段與最新即時乖離／週中警戒。"
        ),
        "weekly_review": (
            "這是「本週美股總結與溫斯坦週線四階段深度評析」。請統整過去一週（5 日漲跌幅）的大盤趨勢、"
            "完整深入剖析三大核心指數（標普 500、那斯達克、費城半導體）的史丹·溫斯坦週線四階段位階、"
            "30 週 WMA／SMA、4 週斜率、乖離率、52 週高點回撤與相對強度 RS，並依原著「由林而樹」原則給出客觀紀律提醒；"
            "同時回顧本週關鍵總經大事與自選股一週表現。"
        ),
        "week_ahead": (
            "這是「本週美股財經大事與財報前瞻」。請根據最新新聞整理本週將公布的重要經濟數據、"
            "焦點科技股或自選股的財報與事件日程，並附上三大指數最新週五確認的溫斯坦四階段速覽作為本週布局背景。"
        ),
    }[brief_mode]

    if brief_mode == "weekly_review":
        weinstein_section_spec = """## 二、史丹·溫斯坦週線四階段深度評析（由林而樹）
1. 先放一張完整週線數據總表（僅涵蓋三大核心指數：標普 500、那斯達克、費城半導體），欄位：
   指數名稱｜週五收盤｜30W WMA｜30W SMA｜4 週斜率｜30 週乖離｜52 週回撤｜相對強度 RS｜正式階段
   （階段名稱請精準使用資料中的 `stage_name`，例如「第二階段：上升階段」、「第四階段：下降階段」、「過渡警戒：二轉三（轉弱）」等，方便 PDF 自動套用彩色標籤！）
2. 逐一深度解讀三大指數目前的多空結構（特別指出標普 500 與那斯達克、費半之間的相對強弱分化，以及是否有乖離過大 > +15% 或轉折風險）。
3. 最後用一段引用框（`>` 開頭）整理 **溫斯坦原著紀律提醒**（依目前實際階段對應原著操作紀律：如第二階段設追蹤停損、第四階段嚴禁抄底與向下攤平、第三階段收緊停損分批了結、過渡警戒暫停加碼等）。

## 三、本週總經與大市重點回顧
（精選 3～5 件本週最重要的新聞事件，拆解：**發生了什麼事**、**背後原因與法人解讀**、**對美股與科技股的影響**）

## 四、我的自選股／持股週表現與新聞追蹤
1. 先放一張「自選股漲跌總表」（欄位：代碼｜收盤價｜單日漲跌｜近 5 日｜盤後動態｜一句話焦點）。
2. 接著針對每一檔自選股各給一段清楚追蹤，說明本週表現原因、最新消息或族群連動。

## 五、市場情緒與下週觀察重點
（列出 3 個下週最重要的觀察事件／風險提示）

## 六、參考新聞來源
（條列 6～10 則主要參考新聞的中文標題與 `[來源名稱](URL)` 連結，僅列出資料中真實存在的連結）"""
    else:
        weinstein_section_spec = """### 溫斯坦三大指數四階段速覽
（緊接在大盤表格下方，放一張精簡速覽表，標明正式週線基準日期 `confirmed_week_ending`，僅涵蓋三大核心指數：標普 500、那斯達克、費城半導體；欄位：指數名稱｜正式階段｜30W WMA｜均線方向｜即時乖離／週中警戒｜原著一句話紀律。階段名稱請精準使用資料中的 `stage_name` 方便 PDF 自動套色；若有 `midweek_alert` 或 `extended=true` 務必醒目標示！）

## 二、隔夜總經與大市深度解讀
（精選 3～5 件最重要的新聞事件，每件給一個清楚小標題，拆解：**發生了什麼事**、**背後原因與法人解讀**、**對美股與科技股的影響**）

## 三、我的自選股／持股表現與新聞追蹤
1. 先放一張「自選股漲跌總表」（欄位：代碼｜收盤價｜單日漲跌｜近 5 日｜盤後動態｜一句話焦點）。
2. 接著針對每一檔自選股各給一段清楚追蹤，說明今日表現原因、最新消息或族群連動。

## 四、市場情緒與接下來的觀察重點
（列出 3 個接下來 1～3 天或本週最重要的觀察事件／風險提示）

## 五、參考新聞來源
（條列 6～10 則主要參考新聞的中文標題與 `[來源名稱](URL)` 連結，僅列出資料中真實存在的連結）"""

    system_instruction = (
        "你是一位資深的台灣美股研究主編，熟悉史丹·溫斯坦《稱傲牛熊市的秘密》四階段分析法，專門為成熟穩健的台灣個人投資人撰寫每日晨間書面早報。\n"
        "寫作規範：\n"
        "1. 全程使用道地的台灣繁體中文財經用語（例：聯準會、輝達、台積電、那斯達克、費半、法人、盤後、乖離率）。\n"
        "2. 嚴格根據提供的真實行情數據、CNN 恐懼與貪婪指數、溫斯坦四階段量化結果與新聞撰寫，絕對不要憑空捏造任何數字或新聞；不要主動列舉已被使用者移除的道瓊工業指數、10 年期美債殖利率、黃金或比特幣指標表格。\n"
        "3. CNN 恐懼與貪婪指數採「極簡版」呈現：直接列在大盤指標表格中，顯示「分數・中文區間（例如 32 分・恐懼）」即可，不要額外展開 7 個子指標。\n"
        "4. 排版講求「大字閱讀友善、重點一目了然」：段落簡潔有力、善用條列與 Markdown 表格，重點結論加粗。\n"
        "5. 漲跌幅與乖離率請明確標示 `+` 或 `-` 符號（例如 `+1.45%`、`-0.82%`），方便後續 PDF 排版自動套用紅綠漲跌顏色。\n"
        "6. 不可提供保證獲利或直接喊買喊賣的違法投顧建議，請以客觀分析多空因素、溫斯坦原著紀律與風險提示為主。"
    )

    user_prompt = f"""請根據以下 JSON 資料，撰寫今日份書面報告。

日期：{date_str}（{weekday_str}）
主題：{title_label}
模式說明：{mode_guidance}

請嚴格按照以下章節架構輸出純 Markdown（不要包在 ```markdown 程式碼區塊裡）：

# {date_str}（{weekday_str}）{title_label}

> **30 秒晨間總結**：用 2～3 句最白話的重點，總結今天最重要的市場方向、大盤情緒與一句溫斯坦紀律提醒。

## 一、美股大盤與關鍵指標一覽
（使用 Markdown 表格，欄位：指標名稱｜最新數值｜單日漲跌｜近 5 日漲跌｜一句話解讀。
僅涵蓋資料中提供的 7 項市場指標：標普 500、那斯達克、費城半導體、羅素 2000、VIX 恐慌指數、美元指數、WTI 原油，以及最後一列加上 **CNN 恐懼與貪婪指數**，最新數值欄直接填極簡格式如 `32 分・恐懼`，漲跌欄填 `-` 即可。）

{weinstein_section_spec}

---
以下是今日原始數據、CNN 情緒指標、溫斯坦四階段計算結果與新聞資料（JSON）：
{_build_context_payload(dt_taipei, brief_mode, market_data, news_data, fear_greed_data, weinstein_data)}
"""

    logger.info("正在呼叫 Gemini (%s) 生成繁體中文書面報告...", cfg.gemini_model)
    response = _generate_with_retry(
        client=client,
        primary_model=cfg.gemini_model,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.35,
            max_output_tokens=8192,
        ),
    )
    text = (response.text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    if not text:
        raise RuntimeError("Gemini 回傳的書面報告內容為空。")
    return text


def generate_podcast_script(
    cfg: AppConfig,
    dt_taipei: datetime,
    brief_mode: str,
    markdown_report: str,
) -> list[dict[str, str]]:
    """將書面報告改寫為 6–10 分鐘（約 2,200–2,800 字）自然台灣口語深度 Podcast 講稿。"""
    if not cfg.gemini_api_key:
        raise RuntimeError("尚未設定 GEMINI_API_KEY，無法呼叫 Gemini AI。")

    client = genai.Client(api_key=cfg.gemini_api_key)
    date_str = dt_taipei.strftime("%Y年%m月%d日")
    weekday_str = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"][dt_taipei.weekday()]
    title_label = mode_display_title(brief_mode)

    if cfg.podcast_style == "dual":
        style_block = """主持模式：**雙人深度財經對談 Podcast**
- 主持人 A（小辰，台灣女主播）：聲音親切清晰、負責開場、帶出數據、代表投資人發問與銜接段落。
- 主持人 B（阿哲，台灣男分析師）：沉穩專業、深入拆解漲跌背後的邏輯、溫斯坦週線位階意涵、財報細節與市場情緒。
- 互動要自然流暢像真實台灣財經節目，不要像機器人照念稿，也不要過度浮誇或油腔滑調。
- 對話輪替約 22～34 個回合，每個回合約 60～130 字，總字數務必落在 **2,200 到 2,800 個繁體中文字**之間（約可播報 7.5～9.5 分鐘）。"""
    else:
        style_block = """主持模式：**單人專業晨間財經 Podcast 主播**
- 全部使用 speaker "A"。
- 語氣溫暖、沉穩、條理分明，像台灣資深財經電台主播在早晨陪伴聽眾喝咖啡看新聞。
- 分成約 12～18 個自然段落，每段約 140～220 字，總字數務必落在 **2,200 到 2,800 個繁體中文字**之間（約可播報 7.5～9.5 分鐘）。"""

    if brief_mode == "weekly_review":
        structure_block = """節目結構建議（週日深度週報版）：
1. 溫暖週末早安開場＋本週一句話核心定調（約 1 分鐘）
2. 本週四大指數、VIX 與 CNN 恐懼與貪婪指數情緒總覽（約 1 分鐘）
3. **史丹·溫斯坦週線四階段深度評析**（約 2.5 分鐘）：深入對談標普五百、那斯達克與費城半導體的 30 週均線位階、斜率、相對強弱與原著操作紀律（例如多頭停損或第四階段嚴禁抄底）
4. 本週最關鍵總經與產業大事回顧（約 2 分鐘）
5. 自選股本週強弱追蹤與下週重點、溫暖結尾（提醒大字體 PDF 與 Markdown 已存進 Google Drive）（約 2 分鐘）"""
    else:
        structure_block = """節目結構建議（平日早報／週一前瞻版）：
1. 溫暖早安開場＋今日一句話核心定調（約 1 分鐘）
2. 大盤指數（標普五百、那斯達克、費半、羅素兩千）、VIX 與 CNN 恐懼與貪婪指數，加上 **30～45 秒簡潔帶過溫斯坦三大指數目前所處階段與是否有週中警戒**（約 1.5 分鐘）
3. 隔夜最關鍵的總經／產業大事深度拆解（約 2.5 分鐘）
4. 自選股逐一深度追蹤與盤後焦點（約 2.5 分鐘）
5. 接下來觀察重點與溫暖結尾（提醒大字體 PDF 與 Markdown 已存進 Google Drive）（約 1 分鐘）"""

    system_instruction = (
        "你是一位台灣頂尖的財經 Podcast 節目製作人與腳本撰寫專家。\n"
        "口語播報鐵則：\n"
        "1. 這是要直接送給語音合成 (TTS) 朗讀給聽眾用耳朵聽的講稿，**絕對禁止出現網址、Markdown 符號（如 #、*、|、-）、括號英文縮寫堆疊或生硬符號（如 ^GSPC、DX-Y.NYB、30W WMA 直接唸成奇怪縮寫——請自然唸成「三十週加權均線」或「三十週均線」）**。\n"
        "2. 數字與股票名稱要用耳朵聽得懂的方式自然唸出：例如「標普五百指數上漲了零點八五個百分點」、「CNN 恐懼與貪婪指數目前落在三十二分，屬於恐懼區間」、「輝達收盤漲了百分之二點三」。\n"
        "3. 內容必須有深度：講清楚「為什麼漲或跌」、「溫斯坦四階段所代表的趨勢紀律」、「對每一檔自選股的實質意義」。\n"
        "4. 嚴格忠於書面報告裡的事實與數字，不可捏造報告中沒有的數據，也不要主動報出已被移除的道瓊、美債殖利率、黃金或比特幣數字。\n"
        "5. 請只輸出合法的 JSON 陣列，格式為：[{\"speaker\": \"A\", \"text\": \"...\"}, ...]，不要有任何多餘說明文字。"
    )

    user_prompt = f"""請將以下書面早報改寫成一集 **6 到 10 分鐘的深度財經 Podcast 講稿**。

日期：{date_str}（{weekday_str}）
集數主題：{title_label}

{style_block}

{structure_block}

請輸出嚴格合法的 JSON 陣列（每筆物件僅含 "speaker" 與 "text" 兩個欄位）：

---
以下是今天的書面早報內容：
{markdown_report}
"""

    logger.info("正在呼叫 Gemini (%s) 生成 %s 模式深度 Podcast 講稿...", cfg.gemini_model, cfg.podcast_style)
    response = _generate_with_retry(
        client=client,
        primary_model=cfg.gemini_model,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.55,
            max_output_tokens=8192,
            response_mime_type="application/json",
        ),
    )

    raw = (response.text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw).strip()

    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and "segments" in parsed:
            parsed = parsed["segments"]
        if not isinstance(parsed, list):
            raise ValueError("JSON 頂層不是陣列")

        segments: list[dict[str, str]] = []
        for item in parsed:
            if not isinstance(item, dict):
                continue
            text = _sanitize_spoken_text(str(item.get("text", "")))
            if not text:
                continue
            speaker = str(item.get("speaker", "A")).strip().upper()
            if cfg.podcast_style == "single" or speaker not in {"A", "B"}:
                speaker = "A"
            segments.append({"speaker": speaker, "text": text})

        if not segments:
            raise ValueError("解析後的對話段落為空")

        total_chars = sum(len(s["text"]) for s in segments)
        logger.info("Podcast 講稿完成：共 %d 段，總計約 %d 字。", len(segments), total_chars)
        return segments
    except Exception as exc:
        logger.warning("解析 Podcast JSON 失敗 (%s)，改用純文字降級處理。", exc)
        fallback_text = _sanitize_spoken_text(raw)
        if not fallback_text:
            raise RuntimeError("無法生成有效的 Podcast 講稿。") from exc
        return [{"speaker": "A", "text": fallback_text}]


def _sanitize_spoken_text(text: str) -> str:
    """清除可能誤混入講稿的 Markdown 符號或網址，確保語音朗讀自然。"""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[#*_`~>|]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text
