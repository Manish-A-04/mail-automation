"""
backend/api/routes/health.py — Basic status endpoint.
"""
from fastapi import APIRouter
import httpx
from config.settings import settings
from backend.indexing.bm25_indexer import bm25_index
from backend.indexing.embedding_indexer import embedding_index

router = APIRouter()


@router.get("/")
@router.get("")
async def health_check():
    """Returns system readiness state."""
    
    # Check Ollama
    ollama_ok = False
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{settings.ollama_url}/api/tags", timeout=2.0)
            if resp.status_code == 200:
                ollama_ok = True
    except Exception:
        pass

    return {
        "status": "online",
        "indexes": {
            "bm25_ready": bm25_index.is_ready,
            "faiss_ready": embedding_index.is_ready,
        },
        "llm": {
            "ollama_ready": ollama_ok,
            "model": settings.ollama_model
        }
    }
