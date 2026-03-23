"""
backend/agent/pipeline.py — Main Agent Pipeline Runner.
Orchestrates Intent -> Planner -> Retrieval -> LLM -> Formatter.
"""
from __future__ import annotations
import logging
import json
from typing import AsyncGenerator, Optional

from sqlalchemy.orm import Session

from backend.db.init_db import SessionLocal
from backend.intent.compiler import IntentCompiler
from backend.planner.planner import Planner
from backend.retrieval.sql_retriever import retrieve_sql
from backend.retrieval.bm25_retriever import retrieve_bm25
from backend.retrieval.semantic_retriever import retrieve_semantic
from backend.retrieval.hybrid_retriever import retrieve_hybrid
from backend.retrieval.context_builder import build_context
from backend.llm.ollama_client import generate_stream
from backend.llm.prompt_templates import SUMMARIZE_EMAILS_PROMPT, INSIGHTS_PROMPT, DRAFT_REPLY_PROMPT, REDRAFT_PROMPT, REASON_PROMPT, GREETING_PROMPT
from backend.agent.cache import query_cache
from backend.agent.response_formatter import format_email_list, format_sse_chunk
from backend.agent.react_loop import run_react_pipeline

# Queries longer than this word count are routed through the ReAct loop
REACT_THRESHOLD = 30

logger = logging.getLogger(__name__)


async def run_pipeline(query: str, user_name: Optional[str] = None, last_draft: Optional[str] = None) -> AsyncGenerator[str, None]:
    """
    Execute the full AI Email OS pipeline deterministically.
    Yields SSE chunks.
    """
    logger.info("Pipeline started for query: '%s'", query)

    # 1. Check Cache
    cached = query_cache.get(query)
    if cached:
        logger.info("Cache hit for query")
        yield format_sse_chunk("status", "Loaded from cache")
        yield format_sse_chunk("text", cached)
        yield format_sse_chunk("done", "")
        return

    # ── ReAct gate ──────────────────────────────────────────────────────────
    if len(query.split()) > REACT_THRESHOLD:
        logger.info("Query exceeds %d words — routing to ReAct loop", REACT_THRESHOLD)
        db: Session = SessionLocal()
        try:
            async for chunk in run_react_pipeline(query, db, user_name):
                yield chunk
        finally:
            db.close()
        return
    # ── Standard rule-based pipeline ───────────────────────────────────────

    db: Session = SessionLocal()
    collected_tokens = []
    
    try:
        # 2. Intent Parsing (Pure Rule-based)
        yield format_sse_chunk("status", "Parsing intent...")
        intent = IntentCompiler.compile(query)
        
        # 3. Execution Planning
        yield format_sse_chunk("status", "Planning retrieval strategy...")
        
        # Follow-up fast path
        if last_draft:
            yield format_sse_chunk("status", "Refining previous draft...")
            context_str = f"Previous Draft:\n{last_draft}"
            from backend.planner.planner import ExecutionPlan
            plan = ExecutionPlan(tier="TIER_2_SEMANTIC", action="draft", sql_filters={})
            emails = []
        else:
            plan = Planner.create_plan(query)
            
            # 4. Retrieval Execution
            if plan.action == "greeting":
                yield format_sse_chunk("status", "Generating greeting...")
                emails = [] # Skip retrieval
            else:
                tier_msg = f"Retrieving data ({plan.tier.replace('_', ' ')})"
                yield format_sse_chunk("status", tier_msg)
                
                emails = []
                if plan.tier == "TIER_0_SQL":
                    emails = retrieve_sql(db, plan)
                elif plan.tier == "TIER_1_BM25":
                    emails = retrieve_bm25(db, plan)
                else: # TIER_2_SEMANTIC or Hybrid
                    emails = retrieve_semantic(db, plan)
                    # Or use hybrid: emails = retrieve_hybrid(db, plan)

                if not emails:
                    msg = "No emails found matching your query."
                    yield format_sse_chunk("text", msg)
                    yield format_sse_chunk("done", "")
                    return

            # 5. Fast Path: If action is just fetch/list -> format directly, NO LLM
            if plan.action in ["fetch", "thread"] and plan.tier == "TIER_0_SQL":
                logger.info("Fast path: skipping LLM for structured fetch")
                yield format_sse_chunk("status", "Formatting results...")
                markdown_list = format_email_list(emails)
                yield format_sse_chunk("text", markdown_list)
                query_cache.set(query, markdown_list)
                yield format_sse_chunk("done", "")
                return

        # 6. Context Building (for LLM)
        if not last_draft:
            yield format_sse_chunk("status", "Building context...")
            context_str = build_context(emails, action=plan.action, is_thread=plan.is_thread_search)
        
        # 7. LLM Prompt Selection
        if last_draft:
            prompt = REDRAFT_PROMPT.format(query=query, last_draft=last_draft)
        elif plan.action == "summarize":
            prompt = SUMMARIZE_EMAILS_PROMPT.format(count=len(emails), query=query, context=context_str)
        elif plan.action == "insights":
            prompt = INSIGHTS_PROMPT.format(query=query, context=context_str)
        elif plan.action in ["draft", "send"]:
            tone_inst = "IMPORTANT: Match the tone of the provided context emails." if emails else ""
            sign_off_inst = f"Sign off the email using the name: {user_name}." if user_name else ""
            prompt = DRAFT_REPLY_PROMPT.format(query=query, context=context_str, tone_instruction=tone_inst, sign_off_instruction=sign_off_inst)
        elif plan.action == "greeting":
            prompt = GREETING_PROMPT.format(query=query)
        else:
            prompt = REASON_PROMPT.format(query=query, context=context_str)

        # 8. Generation Stream
        yield format_sse_chunk("status", "Generating response...")
        async for token in generate_stream(prompt):
            collected_tokens.append(token)
            yield format_sse_chunk("text", token)

        # 9. Save to cache
        if collected_tokens:
            full_response = "".join(collected_tokens)
            query_cache.set(query, full_response)
            
            # Emit compose payload if drafting or sending
            if plan.action in ["draft", "send"]:
                inferred_to = plan.recipient
                if not inferred_to and emails and plan.action == "draft":
                    inferred_to = emails[0].sender
                    
                payload = {
                    "type": "compose",
                    "to": inferred_to or "",
                    "subject": intent.topic or (f"Re: {emails[0].subject}" if emails else "Drafted Message"),
                    "body": full_response
                }
                yield f"data: {json.dumps(payload)}\n\n"

        yield format_sse_chunk("done", "")

    except Exception as e:
        logger.error("Pipeline failed: %s", e, exc_info=True)
        yield format_sse_chunk("text", f"\n\n**Error Processing Request:** {str(e)}")
        yield format_sse_chunk("done", "")
    finally:
        db.close()
