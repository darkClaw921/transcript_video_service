"""Self-contained HTML report rendering — shared by web and CLI."""

from __future__ import annotations

import asyncio
import base64
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.analyzer import _compress_video, _get_mime_type
from app.models import AnalysisResult

TEMPLATES_DIR = Path(__file__).parent / "web" / "templates"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)

EXPORT_TARGET_MB = 30
SKIP_COMPRESS_BELOW_MB = 15


def _cache_path_for(video_path: Path) -> Path:
    """Return the cached compressed path for *video_path*.

    Cache lives next to the original (if writable) or in a temp subdir.
    """
    cache_name = f"{video_path.stem}.export.mp4"
    candidate = video_path.with_name(cache_name)
    try:
        candidate.parent.mkdir(parents=True, exist_ok=True)
        if candidate.parent.is_dir() and (
            candidate.exists() or candidate.parent.stat().st_mode & 0o200
        ):
            return candidate
    except OSError:
        pass
    fallback = Path(tempfile.gettempdir()) / "tvs_export_cache"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback / cache_name


async def prepare_export_video(
    video_path: Path, target_mb: float = EXPORT_TARGET_MB
) -> Path:
    """Return a path to a compressed MP4 suitable for embedding as a data URI.

    Skips compression when the source file is already under
    :data:`SKIP_COMPRESS_BELOW_MB`. Caches the compressed output so repeated
    calls reuse it.
    """
    size_mb = video_path.stat().st_size / (1024 * 1024)
    if size_mb <= SKIP_COMPRESS_BELOW_MB:
        return video_path

    cache = _cache_path_for(video_path)
    if cache.exists() and cache.stat().st_size > 0:
        return cache

    compressed = await _compress_video(video_path, target_mb=target_mb)
    try:
        compressed.replace(cache)
        return cache
    except OSError:
        return compressed


def build_video_data_uri(video_path: Path) -> str:
    """Read a video file and return a base64 `data:` URI."""
    mime = _get_mime_type(video_path)
    b64 = base64.b64encode(video_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


async def render_export_html_async(
    result: AnalysisResult,
    video_path: Path,
    video_id: str = "",
    target_mb: float = EXPORT_TARGET_MB,
) -> str:
    """Async version: compresses video first (if needed), then renders."""
    export_video = await prepare_export_video(video_path, target_mb=target_mb)
    template = _env.get_template("export.html")
    return template.render(
        analysis=result.analysis,
        usage=result.usage,
        video_data_uri=build_video_data_uri(export_video),
        video_id=video_id,
    )


def render_export_html(
    result: AnalysisResult,
    video_path: Path,
    video_id: str = "",
    target_mb: float = EXPORT_TARGET_MB,
) -> str:
    """Blocking wrapper around :func:`render_export_html_async`."""
    return asyncio.run(
        render_export_html_async(result, video_path, video_id, target_mb)
    )
