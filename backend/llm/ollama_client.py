"""
backend/llm/ollama_client.py — Async HTTP streaming client for Ollama.
"""
from __future__ import annotations
import json
import logging
from typing import AsyncGenerator

import aiohttp

from config.settings import settings

logger = logging.getLogger(__name__)


async def generate_stream(prompt: str) -> AsyncGenerator[str, None]:
    """
    Stream tokens from Ollama.
    Yields plain text chunks.
    """
    url = f"{settings.ollama_url}/api/generate"
    payload = {
        "model": settings.ollama_model,
        "prompt": prompt,
        "stream": True,
        # Keep temperature low for deterministic factual extraction
        "options": {"temperature": 0.1, "top_k": 20, "num_ctx": 4096}
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=60) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    logger.error("Ollama API error: %s - %s", resp.status, text)
                    yield f"**Error: LLM backend responded with {resp.status}**\n\n{text}"
                    return

                async for line in resp.content:
                    if not line:
                        continue
                    try:
                        data = json.loads(line.decode("utf-8"))
                        if "response" in data:
                            yield data["response"]
                    except json.JSONDecodeError:
                        pass
    except Exception as e:
        logger.error("Failed to connect to Ollama at %s: %s", settings.ollama_url, e)
        yield f"**Error: Could not connect to local LLM at {settings.ollama_url}**\n"
        yield "Ensure Ollama is running and the model is pulled."
