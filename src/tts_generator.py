"""使用免費 Microsoft Edge Neural TTS 合成自然台灣中文 6–10 分鐘深度 Podcast MP3。"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path

import edge_tts
from mutagen.mp3 import MP3
from pydub import AudioSegment

logger = logging.getLogger(__name__)

# 台灣中文高擬真神經網路語音
VOICE_HOST_A = "zh-TW-HsiaoChenNeural"  # 女主播（小辰）：清晰親切
VOICE_HOST_B = "zh-TW-YunJheNeural"     # 男分析師（阿哲）：沉穩專業


async def _synthesize_segment(text: str, voice: str, rate: str, out_path: Path, retries: int = 3) -> None:
    """合成單一段落音檔，內建自動重試避免網路短暫波動。"""
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
            await communicate.save(str(out_path))
            if out_path.exists() and out_path.stat().st_size > 0:
                return
        except Exception as exc:
            last_exc = exc
            logger.warning("語音合成第 %d 次重試失敗 (%s): %s", attempt, voice, exc)
            await asyncio.sleep(1.5 * attempt)
    raise RuntimeError(f"語音合成失敗 ({voice}): {last_exc}")


async def _synthesize_all_segments(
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
        voice = VOICE_HOST_B if speaker == "B" else VOICE_HOST_A
        seg_path = tmp_dir / f"seg_{idx:03d}_{speaker}.mp3"
        await _synthesize_segment(text, voice=voice, rate=rate, out_path=seg_path)
        results.append((speaker, seg_path))
    return results


def generate_podcast_mp3(
    segments: list[dict[str, str]],
    mp3_path: Path,
    rate: str = "-3%",
) -> tuple[Path, int, int]:
    """將多段對話／單人講稿合成並串接為單一高品質 MP3。

    回傳：(mp3_path, duration_seconds, file_size_bytes)
    """
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("正在使用 Edge Neural TTS 合成 %d 段台灣中文語音（語速 %s）...", len(segments), rate)

    with tempfile.TemporaryDirectory(prefix="brief_tts_") as tmp:
        tmp_dir = Path(tmp)
        synthesized = asyncio.run(_synthesize_all_segments(segments, rate=rate, tmp_dir=tmp_dir))
        if not synthesized:
            raise RuntimeError("沒有任何可合成的語音段落。")

        combined = AudioSegment.silent(duration=400)
        prev_speaker: str | None = None

        for idx, (speaker, seg_file) in enumerate(synthesized):
            clip = AudioSegment.from_mp3(str(seg_file))
            if idx > 0:
                # 換主持人停頓 380ms，同一位主持人換段停頓 550ms，聽起來更自然
                pause_ms = 380 if speaker != prev_speaker else 550
                combined += AudioSegment.silent(duration=pause_ms)
            combined += clip
            prev_speaker = speaker

        combined += AudioSegment.silent(duration=600)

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
