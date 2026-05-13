"""REST API endpoints for video analysis."""

import tempfile
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, UploadFile

from app.analyzer import APIError, AnalysisError, FileTooLargeError, analyze_video
from app.config import get_settings
from app.models import AnalysisResult

router = APIRouter(prefix="/api", tags=["api"])

ALLOWED_EXTENSIONS = {".mp4", ".webm"}


@router.get("/health")
async def health_check() -> dict:
    """Return service health status and current model name."""
    settings = get_settings()
    return {"status": "ok", "model": settings.MODEL_NAME}


@router.post("/analyze", response_model=AnalysisResult)
async def analyze(
    file: UploadFile,
    start_time: str | None = Form(None, description="Start time (HH:MM:SS or seconds)"),
    end_time: str | None = Form(None, description="End time (HH:MM:SS or seconds)"),
) -> AnalysisResult:
    """Analyze an uploaded video file and return structured summary.

    Accepts multipart/form-data with a video file (mp4 or webm).
    Optional start_time/end_time to analyze only a specific segment.

    Raises:
        HTTPException 413: File exceeds maximum allowed size.
        HTTPException 422: Unsupported file format.
        HTTPException 502: OpenRouter API error.
    """
    # Validate file extension
    if file.filename is None:
        raise HTTPException(status_code=422, detail="Filename is required.")

    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported file format '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    # Validate file size
    settings = get_settings()
    max_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024

    tmp_path: Path | None = None
    try:
        # Save to temporary file
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp_path = Path(tmp.name)
            content = await file.read()

            if len(content) > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"File size exceeds maximum of {settings.MAX_FILE_SIZE_MB} MB.",
                )

            tmp.write(content)

        # Run analysis
        result = await analyze_video(tmp_path, start_time=start_time, end_time=end_time)
        return result

    except HTTPException:
        raise
    except FileTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc))
    except APIError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except AnalysisError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        # Clean up temporary file
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()
