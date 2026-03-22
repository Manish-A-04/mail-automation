"""
backend/api/routes/query.py — SSE streaming endpoint for AI Email queries.
"""
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional

from backend.agent.pipeline import run_pipeline

router = APIRouter()


class QueryRequest(BaseModel):
    query: str
    user_name: Optional[str] = None
    last_draft: Optional[str] = None


@router.post("/")
async def handle_query(req: QueryRequest):
    """
    Accepts natural language query, runs deterministic pipeline.
    Returns Server-Sent Events (SSE) stream.
    """
    return StreamingResponse(
        run_pipeline(req.query, req.user_name, req.last_draft),
        media_type="text/event-stream"
    )
