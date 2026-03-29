"""
backend/agent/pipeline.py — Main Agent Pipeline Runner.
Orchestrates Intent -> Planner -> Retrieval -> (LLM) -> Formatter.

LLM is called ONLY for generative actions: draft, send, summarize, insights, reason, greeting.
fetch / thread always return formatted list — no LLM.

ReAct gate: ONLY when action is draft/send AND query is compound (find + draft).
"""
from __future__ import annotations
import logging
import json
from typing import AsyncGenerator, Optional

from sqlalchemy.orm import Session

from backend.db.init_db import SessionLocal
from backend.intent.compiler import IntentCompiler
from backend.planner.planner import Planner, GENERATIVE_ACTIONS
from backend.retrieval.sql_retriever import retrieve_sql
from backend.retrieval.bm25_retriever import retrieve_bm25
from backend.retrieval.semantic_retriever import retrieve_semantic
from backend.retrieval.context_builder import build_context
from backend.llm.ollama_client import generate_stream
from backend.llm.prompt_templates import (
    SUMMARIZE_EMAILS_PROMPT,
    INSIGHTS_PROMPT,
    DRAFT_REPLY_PROMPT,
    REDRAFT_PROMPT,
    REASON_PROMPT,
    GREETING_PROMPT,
)
from backend.agent.cache import query_cache
from backend.agent.response_formatter import format_email_list, format_sse_chunk
from backend.agent.react_loop import run_react_pipeline

logger = logging.getLogger(__name__)


async def run_pipeline(
    query: str,
    user_name: Optional[str] = None,
    last_draft: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Execute the full AI Email OS pipeline deterministically.
    Yields SSE chunks.

    Routing (strict priority order):
      1. Cache hit → return immediately
      2. Redraft (last_draft present) → LLM redraft, no retrieval
      3. Greeting → LLM greeting, no retrieval
      4. Compound draft/send query → ReAct loop (find emails → draft)
      5. fetch / thread → SQL → format_email_list (NO LLM)
      6. summarize / insights / reason → retrieve → LLM
      7. draft / send (non-compound) → retrieve context → LLM draft
    """
    logger.info("Pipeline started for query: %r", query)

    # ── 1. Cache ─────────────────────────────────────────────────────────────
    cached = query_cache.get(query)
    if cached:
        logger.info("Cache hit")
        yield format_sse_chunk("status", "Loaded from cache")
        yield format_sse_chunk("text", cached)
        yield format_sse_chunk("done", "")
        return

    db: Session = SessionLocal()
    try:
        # ── 2. Redraft shortcut ───────────────────────────────────────────────
        if last_draft:
            yield format_sse_chunk("status", "Refining previous draft...")
            prompt = REDRAFT_PROMPT.format(query=query, last_draft=last_draft)
            collected: list[str] = []
            async for token in generate_stream(prompt):
                collected.append(token)
                yield format_sse_chunk("text", token)
            if collected:
                full = "".join(collected)
                query_cache.set(query, full)
                yield _compose_payload(full, "", "", user_name)
            yield format_sse_chunk("done", "")
            return

        # ── Intent + Plan ─────────────────────────────────────────────────────
        yield format_sse_chunk("status", "Parsing intent...")
        intent = IntentCompiler.compile(query)

        yield format_sse_chunk("status", "Planning retrieval strategy...")
        plan = Planner.create_plan(query)

        # ── 3. Greeting ───────────────────────────────────────────────────────
        if plan.action == "greeting":
            yield format_sse_chunk("status", "Generating greeting...")
            prompt = GREETING_PROMPT.format(query=query)
            collected = []
            async for token in generate_stream(prompt):
                collected.append(token)
                yield format_sse_chunk("text", token)
            if collected:
                query_cache.set(query, "".join(collected))
            yield format_sse_chunk("done", "")
            return

        # ── 4. Compound draft/send → ReAct loop ──────────────────────────────
        if plan.is_compound and intent.action in ("draft", "send"):
            logger.info("Routing to ReAct loop — compound draft query")
            async for chunk in run_react_pipeline(
                query, db, user_name, original_action=intent.action
            ):
                yield chunk
            return

        # ── 5. Fetch / Thread fast path — NO LLM ─────────────────────────────
        if plan.action in ("fetch", "thread"):
            yield format_sse_chunk("status", "Retrieving emails...")
            emails = _retrieve(db, plan)
            if not emails:
                yield format_sse_chunk("text", "No emails found matching your query.")
            else:
                yield format_sse_chunk("status", "Formatting results...")
                markdown = format_email_list(emails)
                query_cache.set(query, markdown)
                yield format_sse_chunk("text", markdown)
            yield format_sse_chunk("done", "")
            return

        # ── 6 & 7. Generative actions — retrieval then LLM ───────────────────
        tier_label = plan.tier.replace("_", " ").title()
        yield format_sse_chunk("status", f"Retrieving context ({tier_label})...")
        emails = _retrieve(db, plan)

        if not emails and plan.action not in ("draft", "send"):
            yield format_sse_chunk("text", "No emails found matching your query.")
            yield format_sse_chunk("done", "")
            return

        yield format_sse_chunk("status", "Building context...")
        context_str = build_context(emails, action=plan.action, is_thread=plan.is_thread_search)

        # Select prompt
        prompt = _select_prompt(plan.action, query, context_str, emails, user_name, intent)

        yield format_sse_chunk("status", "Generating response...")
        collected = []
        async for token in generate_stream(prompt):
            collected.append(token)
            yield format_sse_chunk("text", token)

        if collected:
            full_response = "".join(collected)
            query_cache.set(query, full_response)

            if plan.action in ("draft", "send"):
                inferred_to = plan.recipient
                if not inferred_to and emails:
                    inferred_to = emails[0].sender
                subject = intent.topic or (f"Re: {emails[0].subject}" if emails else "Drafted Message")
                yield _compose_payload(full_response, inferred_to or "", subject, user_name)

        yield format_sse_chunk("done", "")

    except Exception as e:
        logger.error("Pipeline failed: %s", e, exc_info=True)
        yield format_sse_chunk("text", f"\n\n**Error Processing Request:** {str(e)}")
        yield format_sse_chunk("done", "")
    finally:
        db.close()


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _retrieve(db: Session, plan) -> list:
    """Dispatch to the correct retrieval tier."""
    if plan.tier == "TIER_0_SQL":
        return retrieve_sql(db, plan)
    elif plan.tier == "TIER_1_BM25":
        return retrieve_bm25(db, plan)
    else:
        return retrieve_semantic(db, plan)


def _select_prompt(action: str, query: str, context_str: str, emails: list,
                   user_name: Optional[str], intent) -> str:
    """Choose the correct LLM prompt for the action."""
    if action == "summarize":
        return SUMMARIZE_EMAILS_PROMPT.format(
            count=len(emails), query=query, context=context_str
        )
    elif action == "insights":
        return INSIGHTS_PROMPT.format(query=query, context=context_str)
    elif action == "reason":
        return REASON_PROMPT.format(query=query, context=context_str)
    elif action in ("draft", "send"):
        tone_inst = "Match the professional tone of the provided emails." if emails else ""
        sign_off = f"Sign off as: {user_name}." if user_name else ""
        return DRAFT_REPLY_PROMPT.format(
            query=query, context=context_str,
            tone_instruction=tone_inst, sign_off_instruction=sign_off,
        )
    else:
        return REASON_PROMPT.format(query=query, context=context_str)


def _compose_payload(body: str, to: str, subject: str, user_name: Optional[str]) -> str:
    """Emit a compose SSE event for the frontend draft composer."""
    payload = {
        "type": "compose",
        "to": to,
        "subject": subject,
        "body": body,
    }
    return f"data: {json.dumps(payload)}\n\n"
