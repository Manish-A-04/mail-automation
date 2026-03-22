"""
backend/api/main.py — FastAPI Application Factory.
Mounts routers, handles CORS, and loads indexes if setup is complete.
"""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from config.settings import settings
from config.logging_config import setup_logging
from backend.db.init_db import init_db, SessionLocal
from backend.db.crud import is_setup_complete
from backend.indexing.pipeline import load_indexes

from backend.api.routes import query, emails, health, setup

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup & Shutdown logic."""
    setup_logging()
    logger.info("Starting AI Email OS Agent...")
    
    # Init SQLite DB
    init_db()
    
    # Try to load indexes from disk if setup was completed previously
    with SessionLocal() as db:
        if is_setup_complete(db):
            logger.info("Setup complete flag found. Loading indexes...")
            load_indexes()
        else:
            logger.info("Setup incomplete. Skipping index load until onboarding finishes.")

    yield
    
    logger.info("Shutting down...")


app = FastAPI(
    title="AI Email OS Agent",
    description="Deterministic low-resource AI Email pipeline",
    lifespan=lifespan
)

# CORS (Frontend will be served locally or from same host)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For dev. Tighten in true prod.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Routers
app.include_router(setup.router, prefix="/api/setup", tags=["Setup"])
app.include_router(query.router, prefix="/api/query", tags=["Query"])
app.include_router(emails.router, prefix="/api/emails", tags=["Emails"])
app.include_router(health.router, prefix="/api/health", tags=["Health"])

# Serve frontend static files
import os
frontend_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "frontend")
if os.path.exists(frontend_dir):
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
