# app/main.py

FastAPI application entry point. Creates FastAPI app with title/description/version. Configures CORS middleware (allow all origins for dev). Sets up Jinja2Templates for app/web/templates/. Includes API router from app.api.routes with /api prefix. Web router placeholder for Phase 3. Entry point: uvicorn.run on port 8000 with reload.
