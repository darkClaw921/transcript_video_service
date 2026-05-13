"""FastAPI application entry point for Video Transcript Summary Service."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.templating import Jinja2Templates

from app.api.routes import router as api_router
from app.web.routes import router as web_router

app = FastAPI(
    title="Video Transcript Summary Service",
    description="Analyze video content using LLM and produce structured summaries.",
    version="0.1.0",
)

# CORS middleware for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Jinja2 templates for web UI (Phase 3)
templates = Jinja2Templates(directory="app/web/templates")

# API routes
app.include_router(api_router)

# Web UI routes
app.include_router(web_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
