"""
backend/api/routes/setup.py — Onboarding, credentials, and manual sync endpoints.
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional

from backend.db.init_db import get_db
from backend.db.crud import is_setup_complete, get_email_count, get_config, set_config
from backend.db.credentials import save_credentials, clear_credentials, load_credentials
from backend.indexing.imap_fetcher import IMAPFetcher
from backend.indexing.pipeline import run_initial, run_incremental

router = APIRouter()


class SetupCredentials(BaseModel):
    email: str
    app_password: str
    k: int = 100
    imap_host: Optional[str] = "imap.gmail.com"
    imap_port: Optional[int] = 993


@router.get("/status")
def get_status(db: Session = Depends(get_db)):
    """Check if setup wizard should be shown. Returns email if connected."""
    setup_done = is_setup_complete(db)
    email = None
    if setup_done:
        creds = load_credentials(db)
        if creds:
            email = creds.get("email")
    return {
        "setup_complete": setup_done,
        "email": email,
        "email_count": get_email_count(db),
        "last_synced_uid": get_config(db, "last_fetched_uid"),
    }


@router.post("/credentials")
async def submit_credentials(req: SetupCredentials, db: Session = Depends(get_db)):
    """
    Validates IMAP, saves securely, starts initial indexing stream.
    Returns SSE stream of progress messages.
    """
    # Allow re-setup if setup_complete is not set (e.g. after reset)
    if is_setup_complete(db):
        raise HTTPException(status_code=400, detail="Setup already complete. Use /reset first.")

    imap_host = req.imap_host or "imap.gmail.com"
    imap_port = req.imap_port or 993

    # 1. Test IMAP connection
    fetcher = IMAPFetcher(imap_host, imap_port, req.email, req.app_password)
    if not fetcher.test_connection():
        raise HTTPException(status_code=401, detail="Invalid IMAP credentials. Check email and App Password.")

    # 2. Save credentials securely
    save_credentials(db, req.email, req.app_password, imap_host=imap_host, imap_port=imap_port)

    # 3. Stream initial fetch & index
    return StreamingResponse(
        run_initial(k=req.k),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )


@router.post("/sync")
def sync_incremental(db: Session = Depends(get_db)):
    """Triggers an incremental IMAP fetch. Returns result JSON."""
    if not is_setup_complete(db):
        raise HTTPException(status_code=400, detail="Setup not complete. Please connect your account first.")
    result = run_incremental()
    if result.get("error"):
        raise HTTPException(status_code=500, detail=result["error"])
    return {"new_emails": result["new_emails"]}


@router.post("/reset")
def reset_system(db: Session = Depends(get_db)):
    """Wipes credentials and setup_complete flag so the setup screen re-appears."""
    clear_credentials(db)
    # Clear setup_complete so UI shows setup screen again
    set_config(db, "setup_complete", "false")
    return {"status": "Reset complete. Local email records are retained in the database."}
