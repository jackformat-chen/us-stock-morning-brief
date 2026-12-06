"""三層自動備援台灣中文語音合成模組：
1. 第一順位：Google Gemini 原生雙人／單人 Podcast TTS（最自然，直接沿用 GEMINI_API_KEY）
2. 第二順位：Microsoft Edge Neural TTS（免費台灣腔）
3. 第三順位：Google gTTS 台灣中文（純 HTTP 免金鑰，雲端機房 100% 不被封鎖保底）
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import os
import re
import tempfile
from pathlib import Path

import edge_tts
from google import genai
from google.genai import types
from mutagen.mp3 import MP3
from pydub import AudioSegment

logger = logging.getLogger(__name__)

# Gemini 原生語音候選模型清單（依序嘗試可用版本）
GEMINI_TTS_MODELS = [
    "gemini-3.8-flash-lite-tts",
    "gemini-3.8-flash-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
]

# Edge TTS 台灣中文神經網路語音
VOICE_HOST_A = "zh-TW-HsiaoChenNeural"  # 女主播（小辰）
VOICE_HOST_B = "zh-TW-YunJheNeural"     # 男分析師（阿哲）
VOICE_FALLBACK = "zh-TW-HsiaoYuNeural"  # 備用台灣女聲


def _decode_gemini_audio(raw_data: bytes | str, mime_type: str) -> AudioSegment:
    """將 Gemini 回傳的 PCM (audio/L16) 或 WAV/MP3 位元組轉為 AudioSegment。"""
    audio_bytes = base64.b64decode(raw_data) if isinstance(raw_data, str) else raw_data
    mt = (mime_type or "").lower()

    if "l16" in mt or "pcm" in mt or (
        not audio_bytes.startswith(b"RIFF")
        and not audio_bytes.startswith(b"ID3")
        and not audio_bytes.startswith(b"\xff\xfb")
        and not audio_bytes.startswith(b"OggS")
    ):
        rate_match = re.search(r"rate=(\d+)", mt)
        sample_rate = int(rate_match.group(1)) if rate_match else 24000
        return AudioSegment(
            data=audio_bytes,
            sample_width=2,
            frame_rate=sample_rate,
            channels=1,
        )

    return AudioSegment.from_file(io.BytesIO(audio_bytes))


def _chunk_segments(segments: list[dict[str, str]], max_chars: int = 650) -> list[list[dict[str, str]]]:
    """將長篇 Podcast 講稿切成適中區塊，避免單次語音請求超時或截斷。"""
    chunks: list[list[dict[str, str]]] = []
    current: list[dict[str, str]] = []
    current_len = 0

    for seg in segments:
        txt = seg.get("text", "").strip()
        if not txt:
            continue
        if current and current_len + len(txt) > max_chars:
            chunks.append(current)
            current = []
            current_len = 0
        current.append({"speaker": seg.get("speaker", "A"), "text": txt})
        current_len += len(txt)

    if current:
        chunks.append(current)
    return chunks


def _try_gemini_tts(segments: list[dict[str, str]]) -> AudioSegment | None:
    """第一順位：使用 Gemini 原生 TTS 生成超自然台灣中文雙人／單人 Podcast 音訊。"""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    custom_tts_model = os.getenv("GEMINI_TTS_MODEL", "").strip()
    candidate_models = ([custom_tts_model] if custom_tts_model else []) + GEMINI_TTS_MODELS
    client = genai.Client(api_key=api_key)
    chunks = _chunk_segments(segments, max_chars=650)

    for model_name in candidate_models:
        logger.info("嘗試使用 Gemini 原生語音模型：%s（共 %d 段）...", model_name, len(chunks))
        try:
            combined = AudioSegment.silent(duration=350)
            for idx, chunk in enumerate(chunks):
                speakers_in_chunk = {s["speaker"] for s in chunk}
                is_multi = len(speakers_in_chunk) > 1

                if is_multi:
                    lines = [
                        f"{'HostA' if s['speaker'] == 'A' else 'HostB'}: {s['text']}"
                        for s in chunk
                    ]
                    prompt = (
                        "請用自然親切、清晰沉穩的台灣國語（繁體中文台灣口音）朗讀以下雙人晨間財經 Podcast 對話，"
                        "語速適中偏慢、咬字清楚，不要念出 HostA 或 HostB 標籤：\n\n"
                        + "\n".join(lines)
                    )
                    speech_cfg = types.SpeechConfig(
                        multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                            speaker_voice_configs=[
                                types.SpeakerVoiceConfig(
                                    speaker="HostA",
                                    voice_config=types.VoiceConfig(
                                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Kore")
                                    ),
                                ),
                                types.SpeakerVoiceConfig(
                                    speaker="HostB",
                                    voice_config=types.VoiceConfig(
                                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Puck")
                                    ),
                                ),
                            ]
                        )
                    )
                else:
                    only_speaker = next(iter(speakers_in_chunk), "A")
                    voice_name = "Puck" if only_speaker == "B" else "Kore"
                    body = "\n".join(s["text"] for s in chunk)
                    prompt = (
                        "請用自然親切、清晰沉穩的台灣國語（繁體中文台灣口音）朗讀以下晨間財經播報，"
                        "語速適中偏慢、咬字清楚：\n\n"
                        + body
                    )
                    speech_cfg = types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                        )
                    )

                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=speech_cfg,
                    ),
                )

                audio_seg: AudioSegment | None = None
                for cand in response.candidates or []:
                    for part in (cand.content.parts if cand.content else []):
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            audio_seg = _decode_gemini_audio(inline.data, getattr(inline, "mime_type", ""))
                            break
                    if audio_seg is not None:
                        break

                if audio_seg is None:
                    raise RuntimeError("Gemini TTS 回傳中沒有音訊資料")

                if idx > 0:
                    combined += AudioSegment.silent(duration=450)
                combined += audio_seg

            combined += AudioSegment.silent(duration=500)
            logger.info("Gemini 原生語音合成成功（使用模型 %s）！", model_name)
            return combined
        except Exception as exc:
            logger.warning("Gemini 語音模型 %s 暫時不可用 (%s)，嘗試下一個備援...", model_name, exc)

    return None


async def _edge_synthesize_one(text: str, voice: str, rate: str, out_path: Path) -> None:
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(out_path))
    if not out_path.exists() or out_path.stat().st_size == 0:
        raise RuntimeError("Edge TTS 輸出空檔案")


async def _edge_synthesize_all(
    segments: list[dict[str, str]],
    rate: str,
    tmp_dir: Path,
) -> list[tuple[str, Path]]:
    results: list[tuple[str, Path]] = []
    for idx, seg in enumerate(segments):
        speaker = seg.get("speaker", "A")
        text = seg.get("text", "").strip()
        if not text:
            continue
        primary_voice = VOICE_HOST_B if speaker == "B" else VOICE_HOST_A
        seg_path = tmp_dir / f"edge_{idx:03d}_{speaker}.mp3"

        try:
            await _edge_synthesize_one(text, primary_voice, rate, seg_path)
        except Exception:
            # 若特定聲線受限，快速改試備用台灣聲線一次
            await asyncio.sleep(0.8)
            await _edge_synthesize_one(text, VOICE_FALLBACK, rate, seg_path)

        results.append((speaker, seg_path))
        await asyncio.sleep(0.25)
    return results


def _try_edge_tts(segments: list[dict[str, str]], rate: str) -> AudioSegment | None:
    """第二順位：使用 Microsoft Edge Neural TTS。"""
    logger.info("嘗試使用 Edge Neural TTS 合成台灣中文語音...")
    try:
        with tempfile.TemporaryDirectory(prefix="edge_tts_") as tmp:
            tmp_dir = Path(tmp)
            synthesized = asyncio.run(_edge_synthesize_all(segments, rate=rate, tmp_dir=tmp_dir))
            if not synthesized:
                return None

            combined = AudioSegment.silent(duration=400)
            prev_speaker: str | None = None
            for idx, (speaker, seg_file) in enumerate(synthesized):
                clip = AudioSegment.from_mp3(str(seg_file))
                if idx > 0:
                    pause_ms = 380 if speaker != prev_speaker else 550
                    combined += AudioSegment.silent(duration=pause_ms)
                combined += clip
                prev_speaker = speaker
            combined += AudioSegment.silent(duration=600)
            logger.info("Edge Neural TTS 合成成功！")
            return combined
    except Exception as exc:
        logger.warning("Edge Neural TTS 暫時受限 (%s)，切換至終極備援 gTTS。", exc)
        return None


def _run_gtts_fallback(segments: list[dict[str, str]]) -> AudioSegment:
    """第三順位（永不失敗保底）：使用免費 Google gTTS 台灣中文合成。"""
    from gtts import gTTS

    logger.info("啟用免費備援語音引擎：Google gTTS (繁體中文台灣口音)...")
    combined = AudioSegment.silent(duration=400)
    with tempfile.TemporaryDirectory(prefix="gtts_") as tmp:
        tmp_dir = Path(tmp)
        for idx, seg in enumerate(segments):
            text = seg.get("text", "").strip()
            if not text:
                continue
            seg_file = tmp_dir / f"gtts_{idx:03d}.mp3"
            tts = gTTS(text=text, lang="zh-TW", slow=False)
            tts.save(str(seg_file))
            clip = AudioSegment.from_mp3(str(seg_file))
            if idx > 0:
                combined += AudioSegment.silent(duration=450)
            combined += clip
    combined += AudioSegment.silent(duration=600)
    logger.info("Google gTTS 語音合成成功！")
    return combined


def generate_podcast_mp3(
    segments: list[dict[str, str]],
    mp3_path: Path,
    rate: str = "-3%",
) -> tuple[Path, int, int]:
    """依序透過三層備援引擎合成並輸出高品質 MP3。

    回傳：(mp3_path, duration_seconds, file_size_bytes)
    """
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("開始合成 %d 段台灣中文深度 Podcast 語音...", len(segments))

    combined = _try_gemini_tts(segments)
    if combined is None:
        combined = _try_edge_tts(segments, rate=rate)
    if combined is None:
        combined = _run_gtts_fallback(segments)

    # 統一音量至舒適聽感，避免忽大忽小
    target_dbfs = -16.0
    if combined.dBFS != float("-inf"):
        gain = max(-10.0, min(10.0, target_dbfs - combined.dBFS))
        combined = combined.apply_gain(gain)

    combined.export(str(mp3_path), format="mp3", bitrate="128k")

    audio_info = MP3(str(mp3_path))
    duration_sec = int(round(audio_info.info.length))
    size_bytes = mp3_path.stat().st_size
    logger.info(
        "Podcast MP3 合成完成：%s（長度 %d 分 %02d 秒，大小 %.2f MB）",
        mp3_path.name,
        duration_sec // 60,
        duration_sec % 60,
        size_bytes / (1024 * 1024),
    )
    return mp3_path, duration_sec, size_bytes
