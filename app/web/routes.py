"""HTML web routes for Video Transcript Summary Service."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app import storage
from app.analyzer import (
    AnalysisError,
    APIError,
    FileTooLargeError,
    _get_mime_type,
    analyze_video,
)
from app.config import get_settings
from app.export import render_export_html_async

router = APIRouter(tags=["web"])

templates = Jinja2Templates(directory="app/web/templates")

ALLOWED_EXTENSIONS = {".mp4", ".webm"}


@router.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """Render the upload form page."""
    return templates.TemplateResponse(request, "index.html")


@router.post("/analyze")
async def analyze(
    request: Request,
    file: UploadFile,
    start_time: str = Form(""),
    end_time: str = Form(""),
) -> Response:
    """Accept a video file upload, analyze it, persist, and redirect to the result page.

    On success: saves video + analysis via :mod:`app.storage` and issues a 303
    redirect to ``/result/{video_id}``. On error: re-renders the index page
    with an error message.
    """
    # Validate filename
    if file.filename is None:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"error": "Filename is required."},
        )

    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        return templates.TemplateResponse(
            request,
            "index.html",
            {"error": f"Unsupported format '{suffix}'. Allowed: {allowed}"},
        )

    # Validate file size
    settings = get_settings()
    max_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp_path = Path(tmp.name)
            content = await file.read()

            if len(content) > max_bytes:
                return templates.TemplateResponse(
                    request,
                    "index.html",
                    {"error": f"File exceeds maximum size of {settings.MAX_FILE_SIZE_MB} MB."},
                )

            tmp.write(content)

        # Run analysis
        st = start_time.strip() or None
        et = end_time.strip() or None
        result = await analyze_video(tmp_path, start_time=st, end_time=et)

        # Persist video and analysis, then redirect to the stable /result URL.
        video_id = storage.save_video(tmp_path, suffix)
        storage.save_analysis(video_id, result)

        return RedirectResponse(url=f"/result/{video_id}", status_code=303)

    except FileTooLargeError as exc:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"error": str(exc)},
        )
    except APIError as exc:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"error": f"API error: {exc}"},
        )
    except AnalysisError as exc:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"error": f"Analysis failed: {exc}"},
        )
    except Exception as exc:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"error": f"Unexpected error: {exc}"},
        )
    finally:
        # The temp file is always safe to delete: storage.save_video copies it.
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()


@router.get("/result/{video_id}", response_class=HTMLResponse)
async def result(request: Request, video_id: str) -> HTMLResponse:
    """Render the analysis result page for a previously analyzed video.

    If no analysis exists for *video_id* the index page is re-rendered with
    an error (HTTP 404 status) — this keeps the UX consistent with other
    error cases and avoids a bare JSON error response.
    """
    analysis_result = storage.load_analysis(video_id)
    if analysis_result is None:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"error": f"Analysis '{video_id}' not found."},
            status_code=404,
        )

    return templates.TemplateResponse(
        request,
        "result.html",
        {
            "analysis": analysis_result.analysis,
            "usage": analysis_result.usage,
            "video_id": video_id,
        },
    )


@router.get("/videos/{video_id}")
async def serve_video(video_id: str) -> FileResponse:
    """Serve the raw video file with HTTP Range support.

    Starlette's :class:`FileResponse` already implements byte-range requests,
    which is what HTML5 ``<video>`` needs to seek.
    """
    path = storage.get_video_path(video_id)
    if path is None:
        raise HTTPException(status_code=404, detail=f"Video '{video_id}' not found.")

    mime = _get_mime_type(path)
    return FileResponse(path, media_type=mime, filename=path.name)


@router.get("/download/{video_id}")
async def download(request: Request, video_id: str) -> Response:
    """Render a self-contained HTML report (video inlined as base64 data URI).

    The response uses ``Content-Disposition: attachment; filename="analysis.html"``
    so browsers save the file directly. The inlined data URI lets the report
    play back offline without any backend.
    """
    analysis_result = storage.load_analysis(video_id)
    if analysis_result is None:
        raise HTTPException(status_code=404, detail=f"Analysis '{video_id}' not found.")

    path = storage.get_video_path(video_id)
    if path is None:
        raise HTTPException(status_code=404, detail=f"Video '{video_id}' not found.")

    html = await render_export_html_async(analysis_result, path, video_id=video_id)

    return Response(
        content=html,
        media_type="text/html",
        headers={"Content-Disposition": 'attachment; filename="analysis.html"'},
    )
