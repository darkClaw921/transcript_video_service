"""UUID-based storage for uploaded videos and their analysis results.

Videos are copied into a temporary directory (VIDEO_DIR) under a random
UUID-based filename; analysis results are persisted alongside as JSON.
This allows follow-up requests (result page, download, raw video streaming)
to reuse the stored artifacts without re-running the analysis.
"""

from __future__ import annotations

import shutil
import tempfile
import time
import uuid
from pathlib import Path

from app.models import AnalysisResult

#: Directory where uploaded videos and analysis JSON files are stored.
VIDEO_DIR: Path = Path(tempfile.gettempdir()) / "tvs_videos"


def save_video(src: Path, suffix: str) -> str:
    """Copy *src* into VIDEO_DIR under a fresh UUID and return that id.

    Parameters
    ----------
    src:
        Source video file path. The file is copied — the caller retains
        ownership of the original and is responsible for cleaning it up.
    suffix:
        File extension including the leading dot, e.g. ``".mp4"`` or
        ``".webm"``. Preserved on the stored copy so MIME detection
        continues to work.

    Returns
    -------
    str
        The generated UUID (hex, no dashes) used as the video id.
    """
    # Opportunistically expire old artifacts on every new save so the
    # temp directory does not grow unbounded.
    cleanup_old()

    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    video_id = uuid.uuid4().hex
    dst = VIDEO_DIR / f"{video_id}{suffix}"
    shutil.copyfile(src, dst)
    return video_id


def get_video_path(video_id: str) -> Path | None:
    """Return the stored video path for *video_id* or ``None``.

    Searches ``VIDEO_DIR`` for ``<video_id>.*`` and returns the first
    match whose suffix is a recognized video extension. JSON sidecar
    files are explicitly ignored.
    """
    if not VIDEO_DIR.exists():
        return None

    video_suffixes = {".mp4", ".webm", ".mov", ".avi", ".mkv"}
    for candidate in VIDEO_DIR.glob(f"{video_id}.*"):
        if candidate.suffix.lower() in video_suffixes:
            return candidate
    return None


def _analysis_path(video_id: str) -> Path:
    """Return the path of the analysis JSON sidecar for *video_id*."""
    return VIDEO_DIR / f"{video_id}.json"


def save_analysis(video_id: str, result: AnalysisResult) -> None:
    """Persist *result* as ``<video_id>.json`` next to the stored video.

    The file is written atomically-ish via ``Path.write_text`` with
    UTF-8 encoding. Uses :py:meth:`pydantic.BaseModel.model_dump_json`
    so that round-tripping through :func:`load_analysis` yields an
    equivalent object.
    """
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    _analysis_path(video_id).write_text(
        result.model_dump_json(),
        encoding="utf-8",
    )


def load_analysis(video_id: str) -> AnalysisResult | None:
    """Load and validate the analysis JSON for *video_id*.

    Returns ``None`` if no sidecar file exists. Any validation errors
    propagate to the caller (a corrupt file is not silently ignored).
    """
    path = _analysis_path(video_id)
    if not path.exists():
        return None
    return AnalysisResult.model_validate_json(path.read_text(encoding="utf-8"))


def cleanup_old(max_age_hours: int = 24) -> None:
    """Delete files in VIDEO_DIR older than *max_age_hours*.

    Both video files and their JSON sidecars are subject to cleanup.
    Individual failures (permission errors, race conditions) are
    swallowed so that one broken entry cannot stop the sweep. A missing
    VIDEO_DIR is treated as a no-op.
    """
    if not VIDEO_DIR.exists():
        return

    cutoff = time.time() - max_age_hours * 3600
    try:
        entries = list(VIDEO_DIR.iterdir())
    except OSError:
        return

    for entry in entries:
        try:
            if not entry.is_file():
                continue
            if entry.stat().st_mtime < cutoff:
                entry.unlink()
        except OSError:
            # Ignore files we cannot stat/unlink; keep scanning.
            continue
