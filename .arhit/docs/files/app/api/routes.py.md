# app/api/routes.py

REST API endpoints using FastAPI APIRouter with prefix /api. GET /api/health returns service status and model name. POST /api/analyze accepts UploadFile multipart upload, validates extension (.mp4/.webm) and size (MAX_FILE_SIZE_MB), saves to temp file, calls analyze_video(), returns VideoAnalysis JSON. Error handling: 413 file too large, 422 bad format/missing filename, 502 OpenRouter API error, 500 analysis error. Temp files cleaned up in finally block.
