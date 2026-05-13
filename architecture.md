# Architecture — Video Transcript Summary Service

Service for analyzing video content using LLM (via OpenRouter API) and producing structured summaries with speaker moments, key points, and action items.

## Project Structure

```
transcript_video_service/
├── pyproject.toml              # Project metadata, dependencies, CLI entry point
├── .env.example                # Environment variable template
├── .gitignore                  # Git ignore rules
├── architecture.md             # This file
├── app/
│   ├── __init__.py             # Package init, version (__version__ = "0.1.0")
│   ├── main.py                 # FastAPI application entry point
│   ├── config.py               # Settings from env via pydantic-settings
│   ├── models.py               # Pydantic data models for LLM response
│   ├── prompts.py              # System and user prompts for LLM
│   ├── analyzer.py             # Core analysis logic (OpenRouter API)
│   ├── storage.py              # UUID-based storage for videos and analysis JSON
│   ├── export.py               # Shared self-contained HTML export renderer (used by web + CLI)
│   ├── api/
│   │   ├── __init__.py         # API package init
│   │   └── routes.py           # REST API endpoints (health, analyze)
│   ├── cli/
│   │   ├── __init__.py         # CLI package init
│   │   └── commands.py         # Typer CLI with analyze command
│   └── web/
│       ├── __init__.py         # Web UI package init
│       ├── routes.py           # HTML web routes (GET /, POST /analyze, GET /result/{id}, GET /videos/{id}, GET /download/{id})
│       └── templates/
│           ├── base.html       # Base layout (HTML5, dark theme, inline CSS)
│           ├── index.html      # Upload form with drag & drop
│           ├── result.html     # Analysis results display
│           └── export.html     # Self-contained HTML report (inline CSS/JS, video as base64 data URI)
```

## Module Details

### [pyproject.toml](pyproject.toml)
Project configuration using PEP 621 with hatchling build backend. Dependencies: fastapi, uvicorn, typer, httpx, pydantic, pydantic-settings, python-multipart, rich, jinja2. CLI entry point: `tvs = app.cli.commands:app`. Ruff configured with target Python 3.11, line-length 100.

### [.env.example](.env.example)
Environment variable template documenting: `OPENROUTER_API_KEY` (required), `MODEL_NAME`, `MAX_FILE_SIZE_MB`, `CHUNK_DURATION_MIN`, `PRICE_INPUT_PER_1M`, `PRICE_OUTPUT_PER_1M`.

### [app/config.py](app/config.py)
Configuration module using pydantic-settings v2.

- **`Settings(BaseSettings)`** — loads from environment / `.env` file
  - `OPENROUTER_API_KEY: str` — required, API key for OpenRouter
  - `MODEL_NAME: str` — LLM model (default: `google/gemini-2.5-flash-preview`)
  - `MAX_FILE_SIZE_MB: int` — max upload size (default: 500)
  - `OPENROUTER_BASE_URL: str` — API base URL (default: `https://openrouter.ai/api/v1`)
  - `PRICE_INPUT_PER_1M: float` — cost per 1M prompt tokens in USD (default: 0.075)
  - `PRICE_OUTPUT_PER_1M: float` — cost per 1M completion tokens in USD (default: 0.30)
  - `CHUNK_DURATION_MIN: int` — per-chunk length in minutes for batch mode (default: 5). Videos longer than this are split into N chunks and analyzed separately before being merged.
  - `MAX_OUTPUT_TOKENS: int` — upper bound on `max_tokens` sent to OpenRouter (default: 16000). Protects against truncated responses.
- **`get_settings() -> Settings`** — cached singleton via `lru_cache`

### [app/models.py](app/models.py)
Pydantic v2 models for structured LLM output.

- **`KeyPoint`** — text (str), timestamp (str | None). Represents a key point discussed or shown in the video, optionally anchored to an absolute timestamp ("HH:MM:SS" or "MM:SS"). `timestamp=None` when not determinable.
- **`SpeakerMoment`** — speaker (str), timestamp (str), text (str)
- **`ActionItem`** — description (str), assignee (str | None), deadline (str | None), timestamp (str | None). `timestamp` is the absolute moment in the full video when the action item was mentioned, or `None` if not determinable.
- **`VideoAnalysis`** — title, summary, key_points (list[KeyPoint]), speaker_moments, action_items, duration_estimate. Has a `@model_validator(mode="before")` method `_coerce_key_points` that provides backward compatibility with legacy responses/files where `key_points` was `list[str]`: each string is wrapped as `{"text": <str>, "timestamp": None}`. Dict/KeyPoint items pass through unchanged.
- **`ChunkInfo`** — chunk_index, total_chunks, time_range. Metadata of each chunk in batch mode.
- **`UsageStats`** — prompt_tokens, completion_tokens, total_tokens, cost_usd, cost_per_minute_usd, tokens_per_minute.
- **`AnalysisResult`** — wraps `VideoAnalysis` with `UsageStats`, `chunks_processed`, and `chunk_details`.

### [app/prompts.py](app/prompts.py)
LLM prompt constants (Russian output required).

- **`SYSTEM_PROMPT`** — defines video analyst role and required JSON schema matching VideoAnalysis. Schema declares `key_points` as an array of `{text, timestamp}` objects and `action_items` with an optional `timestamp`. Both timestamps are absolute (from the start of the full video) and may be `null` when not determinable.
- **`USER_PROMPT`** — instructs the LLM to analyze the attached single-file video using the schema above.
- **`CHUNK_USER_PROMPT`** — user prompt for per-chunk analysis in batch mode. Formatted with `chunk_index`, `total_chunks`, `time_range`, and `offset`. Explicitly states that timestamps in `speaker_moments`, `key_points`, and `action_items` must be ABSOLUTE (offset added to in-chunk timecodes); `null` is used for key points / action items whose moment is not determinable.
- **`MERGE_SYSTEM_PROMPT`** — system prompt for merging per-chunk analyses into a single coherent report. Mirrors the SYSTEM_PROMPT schema (objects in `key_points`, optional `timestamp` in `action_items`) and specifies absolute timestamps plus chronological ordering rules.
- **`MERGE_USER_PROMPT`** — user prompt for the merge step. Formatted with `count`, `duration`, and `chunks_json`.

### [app/analyzer.py](app/analyzer.py)
Core async analysis module. Supports single-pass analysis and automatic batch mode (split → analyze chunks → LLM merge) plus optional segment trimming and adaptive compression via ffmpeg/ffprobe.

- **`analyze_video(file_path: Path, start_time: str | None = None, end_time: str | None = None, on_progress: ProgressCallback | None = None) -> AnalysisResult`** — main entry point. Optionally trims the input via `_trim_video`, measures duration with ffprobe, decides between single-pass and batch mode based on `Settings.CHUNK_DURATION_MIN`, and returns an `AnalysisResult` with aggregated `UsageStats`, `chunks_processed`, and `chunk_details`. Requires both `start_time` and `end_time` if either is provided.
- **`_analyze_single(file_path, user_prompt, progress, pct_start, pct_end) -> tuple[VideoAnalysis, dict]`** — analyze one file (whole video or single chunk): adaptive compression if size > `_MAX_CHUNK_MB`, base64 encoding, multimodal OpenRouter request, JSON validation. Returns parsed `VideoAnalysis` plus raw usage dict.
- **`_merge_analyses(chunk_analyses, chunk_infos, total_duration_str, progress, pct_start, pct_end) -> tuple[VideoAnalysis, dict]`** — second-pass LLM call (text-only, no video) that reconciles per-chunk analyses into a single coherent `VideoAnalysis` using `MERGE_SYSTEM_PROMPT` / `MERGE_USER_PROMPT`.
- **`_call_openrouter(messages, settings=None) -> tuple[dict, dict]`** — low-level HTTP client for OpenRouter `/chat/completions`. Enforces `response_format={"type":"json_object"}`, `max_tokens=settings.MAX_OUTPUT_TOKENS`, and a `(connect=30s, write=120s, read=300s)` timeout. Raises `APIError` on 401/429/5xx/network errors and on `finish_reason in {length, max_tokens}` (truncated output), `AnalysisError` on malformed JSON/shape. Returns (parsed content, usage dict).
- **`_calc_usage(usage_dicts, duration_minutes, settings=None) -> UsageStats`** — aggregates per-call usage dicts, computes `cost_usd` from `PRICE_INPUT_PER_1M` / `PRICE_OUTPUT_PER_1M`, and derives `cost_per_minute_usd` / `tokens_per_minute` when duration is known.
- **`_get_video_duration(file_path: Path) -> float | None`** — runs `ffprobe -show_format -print_format json` and returns the duration in seconds, or `None` on any failure (missing ffprobe, unreadable file).
- **`_trim_video(file_path: Path, start: str, end: str) -> Path`** — invokes `ffmpeg -ss … -to … -c copy` for stream-copy trimming to a `NamedTemporaryFile`. Raises `AnalysisError` on ffmpeg failure or empty output. Caller owns the returned path.
- **`_compress_video(file_path: Path, target_mb: float) -> Path`** — re-encodes to ≤720p `libx264` with an adaptive video bitrate targeting `target_mb` and AAC 64 kbps audio, `+faststart` flag. Used automatically by `_analyze_single` when a chunk exceeds `_MAX_CHUNK_MB`.
- **`_split_video(file_path: Path, chunk_seconds: int) -> list[tuple[Path, float, float]]`** — splits input into sequential chunks via repeated `_trim_video` calls. Returns `(chunk_path, start_sec, end_sec)` triples so absolute timestamps can be reconstructed.
- **`_get_mime_type(file_path: Path) -> str`** — determines MIME type from extension (supports mp4, webm, mov, avi, mkv). Raises `AnalysisError` for unknown extensions.
- **`_extract_json(text: str) -> dict`** — robust JSON extraction with fallback (direct parse → ```json``` fenced block → `raw_decode` from the first `{`). Tolerates LLM prose, markdown fences, and trailing garbage.
- **`_format_seconds(seconds: float) -> str`** — formats a float second count as `HH:MM:SS`.
- **`_parse_time_to_seconds(time_str: str) -> float`** — parses `HH:MM:SS`, `MM:SS`, or raw seconds to a float.
- **`ProgressCallback = Callable[[str, int], None]`** — type alias. Each call delivers `(message, percent)`. Default no-op is `_noop_progress`.
- **`_MAX_CHUNK_MB = 10`** — module-level target size per chunk after compression (soft limit enforced by `_analyze_single`).
- **Exceptions:**
  - `AnalysisError` — base exception
  - `FileTooLargeError(AnalysisError)` — file exceeds MAX_FILE_SIZE_MB
  - `APIError(AnalysisError)` — HTTP/network/finish_reason errors from OpenRouter

### [app/storage.py](app/storage.py)
UUID-based storage module for uploaded videos and their analysis results. Artifacts live in a temporary directory so that subsequent requests (result page, download, raw video streaming) can reuse them without re-running the analysis.

- **`VIDEO_DIR: Path`** — `Path(tempfile.gettempdir()) / "tvs_videos"`. Target directory for stored video copies and JSON sidecars. Created lazily.
- **`save_video(src: Path, suffix: str) -> str`** — copies *src* into `VIDEO_DIR` under `<uuid4.hex><suffix>` (e.g. `.mp4`, `.webm`) using `shutil.copyfile`; calls `cleanup_old()` first, creates `VIDEO_DIR` if missing, and returns the UUID hex as the video id. The original file is not touched.
- **`get_video_path(video_id: str) -> Path | None`** — globs `VIDEO_DIR/<video_id>.*` and returns the first entry whose suffix is a recognized video extension (`.mp4`, `.webm`, `.mov`, `.avi`, `.mkv`); JSON sidecars are skipped. Returns `None` if nothing matches or `VIDEO_DIR` does not exist.
- **`save_analysis(video_id: str, result: AnalysisResult) -> None`** — serializes *result* via `AnalysisResult.model_dump_json()` and writes it to `VIDEO_DIR/<video_id>.json` (UTF-8). Creates `VIDEO_DIR` if necessary.
- **`load_analysis(video_id: str) -> AnalysisResult | None`** — reads `VIDEO_DIR/<video_id>.json` and rehydrates it via `AnalysisResult.model_validate_json`. Returns `None` if the sidecar is absent; validation errors propagate.
- **`cleanup_old(max_age_hours: int = 24) -> None`** — iterates `VIDEO_DIR`, deletes files whose `st_mtime` is older than `max_age_hours`. Swallows per-entry `OSError` so one broken file cannot abort the sweep; missing `VIDEO_DIR` is a no-op. Invoked from `save_video()` on every new save.
- **`_analysis_path(video_id: str) -> Path`** — internal helper returning `VIDEO_DIR/<video_id>.json`.

### [app/export.py](app/export.py)
Shared renderer for the self-contained HTML report (`export.html`). Used by both the web `/download/{id}` route and the CLI so there is a single source of truth.

- **`TEMPLATES_DIR: Path`** — `app/web/templates/`.
- **`_env: jinja2.Environment`** — module-level Jinja2 environment (FileSystemLoader + autoescape for `.html`/`.xml`). Built once at import time; no FastAPI `Request` dependency, so the renderer works in non-web contexts (CLI, scripts).
- **`build_video_data_uri(video_path: Path) -> str`** — reads *video_path*, base64-encodes its contents, and returns `"data:<mime>;base64,<b64>"`. MIME is resolved through `app.analyzer._get_mime_type`.
- **`render_export_html(result: AnalysisResult, video_path: Path, video_id: str = "") -> str`** — renders `export.html` with context `{analysis, usage, video_data_uri, video_id}` and returns the resulting HTML string. `video_id` is optional because CLI-mode reports have no server-side id.

### [app/main.py](app/main.py)
FastAPI application entry point.

- **`app`** — FastAPI instance with title, description, version 0.1.0
- CORS middleware configured (allow all origins for development)
- Jinja2Templates configured for `app/web/templates/`
- Includes API router (`app.api.routes`) at `/api` prefix and Web router (`app.web.routes`) at root
- Entry point: `if __name__ == "__main__": uvicorn.run()` on port 8000 with reload

### [app/api/routes.py](app/api/routes.py)
REST API endpoints with APIRouter (prefix `/api`).

- **`GET /api/health`** — returns `{"status": "ok", "model": "<model_name>"}`
- **`POST /api/analyze`** — accepts `UploadFile` plus optional `start_time` / `end_time` form fields (`HH:MM:SS` or raw seconds) for segment analysis.
  - Validates file extension (`.mp4`, `.webm` only) and size against `MAX_FILE_SIZE_MB`.
  - Saves to temporary file, calls `analyze_video(tmp_path, start_time=…, end_time=…)`, cleans up in `finally`.
  - `response_model=AnalysisResult` — returns the full `AnalysisResult` JSON (VideoAnalysis + UsageStats + chunk metadata).
  - Error responses: 413 (file too large), 422 (bad format / missing filename), 500 (analysis error), 502 (OpenRouter API error).
- **`ALLOWED_EXTENSIONS`** — `{".mp4", ".webm"}`

### [app/cli/commands.py](app/cli/commands.py)
Typer CLI application.

- **`app`** — Typer instance, entry point for `tvs` command
- **`analyze(file, json_output, start, end, html_out, no_html)`** — main command
  - Validates file existence (via Typer) and extension (.mp4, .webm, .mov, .avi, .mkv).
  - `--start` / `-s` and `--end` / `-e` take `HH:MM:SS` or raw seconds and must be supplied together (validated manually; otherwise exits with code 1).
  - Renders a Rich `Progress` bar with `SpinnerColumn`, `BarColumn`, percentage, and elapsed / remaining columns. Updates come from an `on_progress(message, percent)` callback forwarded to `analyze_video`.
  - Outputs Rich-formatted panels/tables or raw JSON (`--json` / `-j`). Uses `AnalysisResult.model_dump_json(indent=2)` for JSON mode.
  - By default writes a self-contained HTML report to `<video>.analysis.html` via `app.export.render_export_html`. Path can be overridden with `--html-out` / `-o`; generation can be disabled with `--no-html`.
  - Exits 1 on `AnalysisError`, 130 on `KeyboardInterrupt`.
- **`_render_analysis(analysis: VideoAnalysis)`** — Rich formatting: title Panel, summary Panel, key_points list (each item printed as `[timestamp] text` with bold-cyan timestamp when present, otherwise just `text`), speaker_moments Table, action_items Table with columns `# / Timestamp / Description / Assignee / Deadline` (`-` shown when any optional field is `None`).
- **`_render_usage(result: AnalysisResult)`** — renders a borderless Rich Table inside a Panel with prompt/completion/total tokens, total cost in USD, tokens-per-minute, cost-per-minute, and chunk count (only when `chunks_processed > 1`). Optional metrics are hidden when their field is `None`.
- **`SUPPORTED_EXTENSIONS`** — `{".mp4", ".webm", ".mov", ".avi", ".mkv"}` (wider set than API/Web)
- **`console`** / **`error_console`** — Rich consoles wired to stdout and stderr respectively.

### [app/web/routes.py](app/web/routes.py)
HTML web routes with APIRouter (no prefix).

- **`GET /`** — renders `index.html` upload form page.
- **`POST /analyze`** — accepts `UploadFile` plus optional `start_time` / `end_time` form fields (blank strings are coerced to `None`) for segment analysis.
  - Validates file extension (`.mp4`, `.webm` only) and file size.
  - Writes the upload to a `tempfile.NamedTemporaryFile`, calls `analyze_video(tmp_path, start_time=…, end_time=…)`, then on success persists the video via `storage.save_video(tmp_path, suffix)` and the analysis via `storage.save_analysis(video_id, result)`.
  - On success: returns `RedirectResponse(url=f"/result/{video_id}", status_code=303)` (303 See Other so the URL is stable and refresh-safe).
  - On error: re-renders `index.html` with an error message (no JSON errors, no HTTP exceptions).
  - The temporary upload file is always removed in the `finally` block; `storage.save_video` makes an internal copy, so deleting the source is safe.
- **`GET /result/{video_id}`** — loads the persisted `AnalysisResult` via `storage.load_analysis`. Returns 404 (rendered as `index.html` with an error banner) when absent; otherwise renders `result.html` with context `{request, analysis, usage, video_id}`.
- **`GET /videos/{video_id}`** — resolves the stored video path via `storage.get_video_path` (404 if missing) and returns `starlette.responses.FileResponse`, which supports HTTP byte-Range requests automatically (required by HTML5 `<video>` seeking). MIME type is computed via `app.analyzer._get_mime_type`.
- **`GET /download/{video_id}`** — builds a self-contained HTML report. Loads the analysis, reads the video bytes, base64-encodes them into a `data:<mime>;base64,…` URI, renders `export.html` with context `{analysis, usage, video_data_uri, video_id}`, and returns `Response(media_type="text/html", headers={"Content-Disposition": 'attachment; filename="analysis.html"'})`.
- **`ALLOWED_EXTENSIONS`** — `{".mp4", ".webm"}`.

### [app/web/templates/base.html](app/web/templates/base.html)
Base Jinja2 layout template.

- HTML5 doctype, charset, viewport meta tags
- Inline CSS with dark color scheme, CSS custom properties
- Responsive design with mobile breakpoints (640px)
- Jinja2 blocks: `title`, `head`, `content`, `scripts`
- Header with service name/logo, footer, error banner support

### [app/web/templates/index.html](app/web/templates/index.html)
Video upload form page (extends base.html).

- Drag & drop zone with file input (accepts `.mp4`, `.webm`).
- Client-side file format validation via JavaScript.
- File info display (name, size) with remove button.
- Collapsible "Analyze specific segment" section with a toggle switch and two `input[name="start_time"]` / `input[name="end_time"]` text fields (accepts `HH:MM:SS` or raw seconds). When the toggle is off the fields are hidden and cleared before submit so empty strings are sent. These map to `analyze_video(start_time=…, end_time=…)` via the `POST /analyze` route.
- Loading spinner on form submission, double-submit prevention.
- Inline CSS for upload-specific styles.

### [app/web/templates/result.html](app/web/templates/result.html)
Analysis results display page (extends base.html).

- Embedded HTML5 `<video id="player" controls preload="metadata" src="/videos/{{ video_id }}">` at the top of `.card`, streamed via the Range-aware `/videos/{video_id}` endpoint. Styled `#player` with `width:100%`, `max-height:480px`, `aspect-ratio:16/9`, rounded corners.
- Jinja2 macro `render_ts(ts)` — emits `<button type="button" class="ts-link" data-ts="{{ ts }}">{{ ts }}</button>`. Reused by Speaker Moments (`td.timestamp`), Key Points (inline before `point.text` when `point.timestamp` is set), and Action Items (`.action-meta > span.ts` when `item.timestamp` is set).
- `.ts-link` style: transparent background, accent color, monospace, underline + accent-soft background on hover/focus, `cursor: pointer`, click-friendly padding.
- Title and duration estimate header, summary text block, responsive Speaker Moments table (mobile block layout at ≤640px), Action Items cards with left accent border.
- Key Points iterate over `KeyPoint` objects (`point.text`, `point.timestamp`).
- `.actions-bar` contains "Analyze Another Video" (primary) and "Скачать HTML-отчёт" (secondary, `href="/download/{{ video_id }}" download`).
- `{% block scripts %}` defines an IIFE with `parseTs(s)` (supports `HH:MM:SS`, `MM:SS`, or raw seconds) and attaches click handlers to every `.ts-link` that set `player.currentTime`, call `player.play()` (catching autoplay-block rejections), and smooth-scroll the player into view.
- Graceful handling of empty/optional fields via Jinja2 conditionals.

### [app/web/templates/export.html](app/web/templates/export.html)
Self-contained HTML report rendered by `GET /download/{video_id}` — does **not** extend `base.html`. Full document: `<!DOCTYPE html><html lang="ru">` with inline `<header>`, `<main>`, `<footer>` and Russian UI labels throughout (Краткое содержание / Ключевые моменты / Моменты спикеров / Действия / Использование и стоимость).

- Inline `<style>` block duplicates the full CSS used by `base.html` and `result.html` (CSS custom properties, dark theme, `.result-header`, `.section`, `.key-points`, `.moments-table`, `.action-item`, `.usage-grid`, `.ts-link`, `#player`, responsive `@media (max-width: 640px)`) so the file has zero external dependencies.
- `<video id="player" controls preload="metadata" src="{{ video_data_uri }}">` — the entire video is embedded as a `data:<mime>;base64,…` URI so the report plays back offline.
- Sections: title + duration, summary, key points (with optional `.ts-link` timestamps), speaker moments table, action items (with optional `.ts-link` timestamps), usage & cost grid (when `usage` is provided). All clickable timecodes are rendered as the same `<button class="ts-link" data-ts="…">` markup as in `result.html` (no Jinja macro — inlined directly to keep the template self-contained).
- Inline `<script>` implements `parseTs` (accepts `HH:MM:SS`, `MM:SS`, or raw seconds) and attaches click handlers to every `.ts-link` that seek the player, start playback (catching autoplay rejections), and smooth-scroll the player into view — identical behavior to `result.html`.
- Iterates `analysis.key_points` as objects (`KeyPoint(text, timestamp)`) and `analysis.action_items[i].timestamp` — compatible with the Phase-2 model changes.
- Template context required by the route: `analysis` (`VideoAnalysis`), `usage` (`UsageStats | None`), `video_data_uri` (`str`), `video_id` (`str`, currently unused inside the template).

## API Endpoints

| Method | Path                   | Description                                            | Request               | Response                                   |
|--------|------------------------|--------------------------------------------------------|-----------------------|--------------------------------------------|
| GET    | `/api/health`          | Service health check                                   | —                     | `{"status","model"}`                       |
| POST   | `/api/analyze`         | Analyze uploaded video (REST JSON, optional trim)      | `multipart/form-data` (+ `start_time`, `end_time`) | `AnalysisResult` JSON                      |
| GET    | `/`                    | Web UI upload page                                     | —                     | HTML                                       |
| POST   | `/analyze`             | Web UI: analyze, persist, and 303-redirect to `/result`| `multipart/form-data` | 303 → `/result/{video_id}` (or HTML error) |
| GET    | `/result/{video_id}`   | Render stored analysis in `result.html`                | —                     | HTML (404 → index with error banner)       |
| GET    | `/videos/{video_id}`   | Serve raw video (Range-aware via `FileResponse`)       | optional `Range:` hdr | 200 / 206 video bytes (404 JSON if missing)|
| GET    | `/download/{video_id}` | Self-contained HTML report (video inlined as base64)   | —                     | HTML with `Content-Disposition: attachment`|

## CLI Commands

```bash
# Analyze a video file with Rich output
tvs analyze video.mp4

# Analyze with JSON output
tvs analyze video.mp4 --json
tvs analyze video.mp4 -j

# Analyze a specific segment (HH:MM:SS or seconds)
tvs analyze video.mp4 --start 00:01:30 --end 00:05:00
tvs analyze video.mp4 -s 90 -e 300

# Run the FastAPI server directly
python -m app.main
# or
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Data Flow

```
CLI (commands.py) ──┐
                    ├─> analyze_video (analyzer.py) -> OpenRouter API
API (api/routes.py) ┤                                       |
                    │    VideoAnalysis <── _extract_json(response)
Web (web/routes.py) ┘   /          |              \
               Rich CLI   result.html (Web)   JSON response (API)
```

## Configuration Flow

```
.env file -> Settings (config.py) -> get_settings() -> analyzer.py, api/routes.py, web/routes.py
```

## Dependencies

- **fastapi** — Web framework for REST API and web UI
- **uvicorn** — ASGI server
- **typer** — CLI framework
- **httpx** — Async HTTP client for OpenRouter API calls
- **pydantic** / **pydantic-settings** — Data validation and settings management
- **python-multipart** — Multipart form data parsing for file uploads
- **rich** — Terminal formatting for CLI output
- **jinja2** — HTML template rendering for web UI
