"""FastAPI application entrypoint for JClipe Local-First OS."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import ensure_directories, get_settings
from app.database import init_db
from app.routers import business_os, core, finishing, health, phase5, pipeline, retention
from app.services.job_runner import recover_interrupted_jobs
from app.services.watchlist_runner import start_background_scheduler, stop_background_scheduler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_directories()
    init_db()
    recover_interrupted_jobs()
    start_background_scheduler()
    try:
        yield
    finally:
        stop_background_scheduler()


settings = get_settings()
ensure_directories()

app = FastAPI(
    title="JClipe Local-First AI Clipping & Business OS",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/storage", StaticFiles(directory=str(settings.storage_dir)), name="storage")
app.mount("/assets", StaticFiles(directory=str(settings.assets_dir)), name="assets")

app.include_router(health.router)
app.include_router(core.router)
app.include_router(pipeline.router)
app.include_router(finishing.router)
app.include_router(retention.router)
app.include_router(business_os.router)
app.include_router(phase5.router)
