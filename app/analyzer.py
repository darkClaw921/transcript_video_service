"""Core video analysis module — sends video to OpenRouter LLM and parses the response."""

import asyncio
import base64
import json
import math
import mimetypes
import re
import tempfile
from collections.abc import Callable
from pathlib import Path

import httpx

from app.config import get_settings
from app.models import AnalysisResult, ChunkInfo, UsageStats, VideoAnalysis
from app.prompts import (
    CHUNK_USER_PROMPT,
    MERGE_SYSTEM_PROMPT,
    MERGE_USER_PROMPT,
    SYSTEM_PROMPT,
    USER_PROMPT,
)


class AnalysisError(Exception):
    """Base exception for video analysis errors."""


class FileTooLargeError(AnalysisError):
    """Raised when the video file exceeds the maximum allowed size."""


class APIError(AnalysisError):
    """Raised when the OpenRouter API returns an error."""


ProgressCallback = Callable[[str, int], None]  # (message, percent)


def _noop_progress(msg: str, pct: int) -> None:
    pass


def _format_seconds(seconds: float) -> str:
    """Format seconds as HH:MM:SS."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _parse_time_to_seconds(time_str: str) -> float:
    """Parse HH:MM:SS or plain seconds to float seconds."""
    if ":" in time_str:
        parts = time_str.split(":")
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
    return float(time_str)


def _get_mime_type(file_path: Path) -> str:
    """Determine MIME type from file extension."""
    mime_type, _ = mimetypes.guess_type(str(file_path))
    if mime_type is None:
        suffix = file_path.suffix.lower()
        mime_map = {
            ".mp4": "video/mp4",
            ".webm": "video/webm",
            ".mov": "video/quicktime",
            ".avi": "video/x-msvideo",
            ".mkv": "video/x-matroska",
        }
        mime_type = mime_map.get(suffix)
    if mime_type is None:
        raise AnalysisError(f"Unsupported file format: {file_path.suffix}")
    return mime_type


def _try_parse(candidate: str) -> dict | None:
    """Attempt to parse *candidate* as a JSON object via strict + raw_decode.

    Handles the double-encoding case (a JSON string whose content is itself
    a JSON object — Gemini does this occasionally) by recursing once.
    """
    candidate = candidate.strip().lstrip("\ufeff")
    if not candidate:
        return None

    try:
        obj = json.loads(candidate)
    except json.JSONDecodeError:
        obj = None

    if isinstance(obj, str):
        try:
            inner = json.loads(obj)
            if isinstance(inner, dict):
                return inner
        except json.JSONDecodeError:
            pass
    elif isinstance(obj, dict):
        return obj

    try:
        obj, _ = json.JSONDecoder().raw_decode(candidate)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    return None


def _find_balanced_object(text: str) -> str | None:
    """Scan *text* for the largest balanced ``{...}`` block, respecting strings.

    Returns the substring or ``None`` if no balanced object is found. Used as a
    last-resort recovery when `raw_decode` fails due to trailing garbage inside
    the object (stray braces, commentary, duplicate keys).
    """
    start = text.find("{")
    if start < 0:
        return None

    depth = 0
    in_string = False
    escape = False

    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _dump_debug(text: str) -> Path | None:
    """Persist a failing LLM response to disk for post-mortem inspection."""
    try:
        debug_dir = Path(tempfile.gettempdir()) / "tvs_debug"
        debug_dir.mkdir(parents=True, exist_ok=True)
        import time

        out = debug_dir / f"llm_{int(time.time() * 1000)}.txt"
        out.write_text(text, encoding="utf-8")
        return out
    except Exception:
        return None


def _extract_json(text: str) -> dict:
    """Extract JSON object from LLM response text.

    Tolerates: markdown fences, leading prose, trailing garbage, double-encoded
    JSON strings, and unmatched trailing braces.
    """
    stripped = text.strip().lstrip("\ufeff")

    parsed = _try_parse(stripped)
    if parsed is not None:
        return parsed

    match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", stripped, re.DOTALL)
    if match:
        parsed = _try_parse(match.group(1))
        if parsed is not None:
            return parsed

    first_brace = stripped.find("{")
    if first_brace >= 0:
        parsed = _try_parse(stripped[first_brace:])
        if parsed is not None:
            return parsed

    balanced = _find_balanced_object(stripped)
    if balanced is not None:
        parsed = _try_parse(balanced)
        if parsed is not None:
            return parsed

    dump_path = _dump_debug(stripped)
    hint = f" Полный ответ сохранён в {dump_path}." if dump_path else ""
    raise AnalysisError(
        f"Failed to parse JSON from LLM response (len={len(stripped)}).{hint} "
        f"Начало: {stripped[:200]!r} ... Хвост: {stripped[-200:]!r}"
    )


# --- ffmpeg helpers ---

async def _get_video_duration(file_path: Path) -> float | None:
    """Get video duration in seconds using ffprobe."""
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        str(file_path),
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await proc.communicate()
        if proc.returncode == 0:
            data = json.loads(stdout.decode())
            return float(data["format"]["duration"])
    except Exception:
        pass
    return None


async def _trim_video(file_path: Path, start: str, end: str) -> Path:
    """Trim video to the specified time range using ffmpeg (stream copy, fast)."""
    suffix = file_path.suffix
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.close()
    out_path = Path(tmp.name)

    cmd = [
        "ffmpeg", "-y",
        "-ss", start,
        "-to", end,
        "-i", str(file_path),
        "-c", "copy",
        "-avoid_negative_ts", "make_zero",
        str(out_path),
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        out_path.unlink(missing_ok=True)
        raise AnalysisError(f"ffmpeg trimming failed: {stderr.decode()[:300]}")

    if not out_path.exists() or out_path.stat().st_size == 0:
        out_path.unlink(missing_ok=True)
        raise AnalysisError("ffmpeg produced an empty file — check start/end times")

    return out_path


_MAX_CHUNK_MB = 10  # target size per chunk after compression


async def _compress_video(file_path: Path, target_mb: float) -> Path:
    """Compress video: 720p, adaptive bitrate, AAC 64k."""
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
    tmp.close()
    out_path = Path(tmp.name)

    duration = await _get_video_duration(file_path)
    if duration and duration > 0:
        target_bitrate = int((target_mb * 8 * 1024) / duration)  # kbps
        video_bitrate = f"{max(target_bitrate - 64, 200)}k"
    else:
        video_bitrate = "500k"

    cmd = [
        "ffmpeg", "-y",
        "-i", str(file_path),
        "-vf", "scale='min(1280,iw)':'min(720,ih)':force_original_aspect_ratio=decrease",
        "-c:v", "libx264", "-preset", "fast",
        "-b:v", video_bitrate,
        "-c:a", "aac", "-b:a", "64k",
        "-movflags", "+faststart",
        str(out_path),
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        out_path.unlink(missing_ok=True)
        raise AnalysisError(f"ffmpeg compression failed: {stderr.decode()[:300]}")

    if not out_path.exists() or out_path.stat().st_size == 0:
        out_path.unlink(missing_ok=True)
        raise AnalysisError("ffmpeg compression produced an empty file")

    return out_path


async def _split_video(file_path: Path, chunk_seconds: int) -> list[tuple[Path, float, float]]:
    """Split video into chunks. Returns list of (path, start_sec, end_sec)."""
    duration = await _get_video_duration(file_path)
    if duration is None:
        raise AnalysisError("Cannot determine video duration for splitting")

    num_chunks = math.ceil(duration / chunk_seconds)
    chunks: list[tuple[Path, float, float]] = []

    for i in range(num_chunks):
        start_sec = i * chunk_seconds
        end_sec = min((i + 1) * chunk_seconds, duration)
        start_str = _format_seconds(start_sec)
        end_str = _format_seconds(end_sec)

        chunk_path = await _trim_video(file_path, start_str, end_str)
        chunks.append((chunk_path, start_sec, end_sec))

    return chunks


# --- API call ---

async def _call_openrouter(
    messages: list[dict],
    settings=None,
) -> tuple[dict, dict]:
    """Send a request to OpenRouter and return (parsed_content, usage_dict).

    Returns the parsed JSON content and the raw usage data.
    """
    if settings is None:
        settings = get_settings()

    payload = {
        "model": settings.MODEL_NAME,
        "response_format": {"type": "json_object"},
        "max_tokens": settings.MAX_OUTPUT_TOKENS,
        "messages": messages,
    }

    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }

    url = f"{settings.OPENROUTER_BASE_URL}/chat/completions"

    timeout = httpx.Timeout(connect=30.0, write=120.0, read=300.0, pool=30.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise APIError(f"Request timed out: {type(exc).__name__}")
        except httpx.RequestError as exc:
            raise APIError(f"Network error ({type(exc).__name__}): {exc}")

    if response.status_code == 401:
        raise APIError("Invalid API key. Check your OPENROUTER_API_KEY.")
    if response.status_code == 429:
        raise APIError("Rate limit exceeded. Please try again later.")
    if response.status_code >= 500:
        body = response.text[:300] if response.text else "no body"
        raise APIError(f"OpenRouter server error (HTTP {response.status_code}). Response: {body}")
    if response.status_code != 200:
        raise APIError(f"API error (HTTP {response.status_code}): {response.text[:300]}")

    try:
        response_data = response.json()
    except json.JSONDecodeError:
        raise APIError(f"Invalid JSON response from API: {response.text[:200]}")

    try:
        choice = response_data["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError) as exc:
        raise AnalysisError(f"Unexpected API response structure: {exc}")

    finish_reason = choice.get("finish_reason") or choice.get("native_finish_reason")
    if finish_reason and str(finish_reason).lower() in {"length", "max_tokens"}:
        raise APIError(
            f"Ответ LLM обрезан по лимиту токенов (finish_reason={finish_reason}). "
            f"Увеличьте MAX_OUTPUT_TOKENS в .env (сейчас {settings.MAX_OUTPUT_TOKENS}) "
            f"или уменьшите CHUNK_DURATION_MIN."
        )

    try:
        parsed = _extract_json(content)
    except AnalysisError:
        usage = response_data.get("usage", {})
        completion_tokens = usage.get("completion_tokens")
        tail = content[-300:] if len(content) > 300 else content
        raise AnalysisError(
            f"Не удалось распарсить JSON от LLM. "
            f"finish_reason={finish_reason}, completion_tokens={completion_tokens}, "
            f"content_len={len(content)}. Хвост ответа: ...{tail!r}"
        )
    usage = response_data.get("usage", {})
    return parsed, usage


# --- Single chunk analysis ---

async def _analyze_single(
    file_path: Path,
    user_prompt: str,
    progress: ProgressCallback,
    pct_start: int,
    pct_end: int,
) -> tuple[VideoAnalysis, dict]:
    """Analyze a single video file (or chunk). Returns (analysis, usage_dict)."""
    settings = get_settings()
    compressed_path: Path | None = None

    try:
        actual_path = file_path
        file_size_mb = actual_path.stat().st_size / (1024 * 1024)

        # Compress if needed
        if file_size_mb > _MAX_CHUNK_MB:
            pct_compress = pct_start + (pct_end - pct_start) * 15 // 100
            progress(f"Сжатие ({file_size_mb:.1f} MB)...", pct_compress)
            compressed_path = await _compress_video(actual_path, target_mb=_MAX_CHUNK_MB * 0.9)
            actual_path = compressed_path
            new_size = actual_path.stat().st_size / (1024 * 1024)
            progress(f"Сжато: {file_size_mb:.1f} -> {new_size:.1f} MB", pct_start + (pct_end - pct_start) * 20 // 100)

        # Encode
        pct_encode = pct_start + (pct_end - pct_start) * 25 // 100
        progress("Кодирование в base64...", pct_encode)
        file_bytes = actual_path.read_bytes()
        b64_data = base64.b64encode(file_bytes).decode("utf-8")

        mime_type = _get_mime_type(actual_path)
        data_uri = f"data:{mime_type};base64,{b64_data}"

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ]

        pct_send = pct_start + (pct_end - pct_start) * 35 // 100
        progress("Отправка в OpenRouter API...", pct_send)

        pct_wait = pct_start + (pct_end - pct_start) * 50 // 100
        progress("Ожидание ответа от LLM...", pct_wait)

        parsed, usage = await _call_openrouter(messages, settings)

        pct_parse = pct_start + (pct_end - pct_start) * 90 // 100
        progress("Разбор ответа...", pct_parse)

        try:
            analysis = VideoAnalysis.model_validate(parsed)
        except Exception as exc:
            raise AnalysisError(f"Failed to validate LLM response: {exc}")

        return analysis, usage

    finally:
        if compressed_path is not None and compressed_path.exists():
            compressed_path.unlink()


# --- Merge multiple analyses ---

async def _merge_analyses(
    chunk_analyses: list[VideoAnalysis],
    chunk_infos: list[ChunkInfo],
    total_duration_str: str,
    progress: ProgressCallback,
    pct_start: int,
    pct_end: int,
) -> tuple[VideoAnalysis, dict]:
    """Merge multiple chunk analyses into one using LLM."""
    settings = get_settings()

    chunks_data = []
    for info, analysis in zip(chunk_infos, chunk_analyses):
        chunks_data.append({
            "chunk": f"{info.chunk_index}/{info.total_chunks}",
            "time_range": info.time_range,
            "analysis": analysis.model_dump(),
        })

    chunks_json = json.dumps(chunks_data, ensure_ascii=False, indent=2)

    user_prompt = MERGE_USER_PROMPT.format(
        count=len(chunk_analyses),
        duration=total_duration_str,
        chunks_json=chunks_json,
    )

    messages = [
        {"role": "system", "content": MERGE_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    pct_mid = pct_start + (pct_end - pct_start) // 2
    progress("Объединение результатов через LLM...", pct_mid)

    parsed, usage = await _call_openrouter(messages, settings)

    try:
        merged = VideoAnalysis.model_validate(parsed)
    except Exception as exc:
        raise AnalysisError(f"Failed to validate merged response: {exc}")

    return merged, usage


# --- Usage calculation ---

def _calc_usage(
    usage_dicts: list[dict],
    duration_minutes: float | None,
    settings=None,
) -> UsageStats:
    """Aggregate usage dicts into UsageStats."""
    if settings is None:
        settings = get_settings()

    prompt_tokens = sum(u.get("prompt_tokens", 0) for u in usage_dicts)
    completion_tokens = sum(u.get("completion_tokens", 0) for u in usage_dicts)
    total_tokens = sum(u.get("total_tokens", 0) for u in usage_dicts) or (prompt_tokens + completion_tokens)

    input_cost = (prompt_tokens / 1_000_000) * settings.PRICE_INPUT_PER_1M
    output_cost = (completion_tokens / 1_000_000) * settings.PRICE_OUTPUT_PER_1M
    total_cost = input_cost + output_cost

    cost_per_minute = None
    tokens_per_minute = None
    if duration_minutes and duration_minutes > 0:
        cost_per_minute = round(total_cost / duration_minutes, 6)
        tokens_per_minute = round(total_tokens / duration_minutes, 1)

    return UsageStats(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        cost_usd=round(total_cost, 6),
        cost_per_minute_usd=cost_per_minute,
        tokens_per_minute=tokens_per_minute,
    )


# --- Main entry point ---

async def analyze_video(
    file_path: Path,
    start_time: str | None = None,
    end_time: str | None = None,
    on_progress: ProgressCallback | None = None,
) -> AnalysisResult:
    """Analyze a video file. Splits into chunks for long videos.

    Args:
        file_path: Path to the video file.
        start_time: Optional start time for trimming (HH:MM:SS or seconds).
        end_time: Optional end time for trimming (HH:MM:SS or seconds).

    Returns:
        AnalysisResult with video analysis and usage statistics.
    """
    settings = get_settings()
    progress = on_progress or _noop_progress
    trimmed_path: Path | None = None
    chunk_paths: list[Path] = []

    try:
        # Step 1: Trim if needed
        actual_path = file_path
        if start_time and end_time:
            progress("Обрезка видео...", 2)
            trimmed_path = await _trim_video(file_path, start_time, end_time)
            actual_path = trimmed_path
            progress("Видео обрезано", 5)
        elif start_time or end_time:
            raise AnalysisError("Both start_time and end_time must be provided for trimming")

        # Step 2: Get duration
        progress("Определение длительности...", 6)
        duration_sec = None
        if start_time and end_time:
            duration_sec = _parse_time_to_seconds(end_time) - _parse_time_to_seconds(start_time)
        else:
            duration_sec = await _get_video_duration(actual_path)

        duration_minutes = (duration_sec / 60.0) if duration_sec else None
        chunk_seconds = settings.CHUNK_DURATION_MIN * 60

        # Step 3: Decide — single or batch
        needs_batch = duration_sec is not None and duration_sec > chunk_seconds

        if not needs_batch:
            # --- Single file analysis ---
            progress("Анализ видео (один фрагмент)...", 8)
            analysis, usage_dict = await _analyze_single(
                actual_path, USER_PROMPT, progress, pct_start=8, pct_end=95,
            )
            usage = _calc_usage([usage_dict], duration_minutes, settings)
            progress("Готово!", 100)
            return AnalysisResult(analysis=analysis, usage=usage, chunks_processed=1)

        # --- Batch processing ---
        num_chunks = math.ceil(duration_sec / chunk_seconds)
        progress(
            f"Видео {duration_minutes:.0f} мин — разбивка на {num_chunks} фрагментов "
            f"по {settings.CHUNK_DURATION_MIN} мин...",
            7,
        )

        # Split
        time_offset = _parse_time_to_seconds(start_time) if start_time else 0.0
        chunks = await _split_video(actual_path, chunk_seconds)
        chunk_paths = [c[0] for c in chunks]
        progress(f"Нарезано {len(chunks)} фрагментов", 10)

        # Process each chunk
        chunk_analyses: list[VideoAnalysis] = []
        chunk_infos: list[ChunkInfo] = []
        usage_dicts: list[dict] = []

        # Reserve: 10-80% for chunks, 80-95% for merge, 95-100% done
        chunk_pct_total = 70  # from 10% to 80%

        for i, (cpath, start_sec, end_sec) in enumerate(chunks):
            abs_start = time_offset + start_sec
            abs_end = time_offset + end_sec
            time_range = f"{_format_seconds(abs_start)} — {_format_seconds(abs_end)}"

            chunk_info = ChunkInfo(
                chunk_index=i + 1,
                total_chunks=num_chunks,
                time_range=time_range,
            )
            chunk_infos.append(chunk_info)

            pct_start = 10 + (chunk_pct_total * i // num_chunks)
            pct_end = 10 + (chunk_pct_total * (i + 1) // num_chunks)

            progress(
                f"Фрагмент {i + 1}/{num_chunks} ({time_range})...",
                pct_start,
            )

            user_prompt = CHUNK_USER_PROMPT.format(
                chunk_index=i + 1,
                total_chunks=num_chunks,
                time_range=time_range,
                offset=_format_seconds(abs_start),
            )

            try:
                analysis, usage_dict = await _analyze_single(
                    cpath, user_prompt, progress, pct_start=pct_start, pct_end=pct_end,
                )
            except AnalysisError as exc:
                progress(
                    f"Фрагмент {i + 1}/{num_chunks} пропущен: {exc}",
                    pct_end,
                )
                chunk_infos.pop()
                continue

            chunk_analyses.append(analysis)
            usage_dicts.append(usage_dict)

            progress(f"Фрагмент {i + 1}/{num_chunks} готов", pct_end)

        if not chunk_analyses:
            raise AnalysisError(
                "Все фрагменты видео не удалось проанализировать — проверьте логи "
                f"(см. {Path(tempfile.gettempdir()) / 'tvs_debug'} для дампов LLM-ответов)."
            )

        # Merge
        progress("Объединение фрагментов...", 82)
        total_duration_str = f"{duration_minutes:.0f} мин" if duration_minutes else "неизвестно"

        merged_analysis, merge_usage = await _merge_analyses(
            chunk_analyses, chunk_infos, total_duration_str,
            progress, pct_start=82, pct_end=95,
        )
        usage_dicts.append(merge_usage)

        # Calculate total usage
        usage = _calc_usage(usage_dicts, duration_minutes, settings)

        progress("Готово!", 100)
        return AnalysisResult(
            analysis=merged_analysis,
            usage=usage,
            chunks_processed=num_chunks,
            chunk_details=chunk_infos,
        )

    finally:
        if trimmed_path is not None and trimmed_path.exists():
            trimmed_path.unlink()
        for p in chunk_paths:
            if p.exists():
                p.unlink()
