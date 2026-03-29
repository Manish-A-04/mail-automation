"""
backend/agent/react_loop.py — ReAct (Reason + Act) Loop.

Activated ONLY for compound draft/send queries: "find X and draft reply".

Fast-path (always used for compound):
  1. Split query on "and" to get the retrieval sub-query
  2. Retrieve relevant emails via BM25/SQL/Semantic
  3. Build context and call LLM once for drafting
  4. Emit compose SSE payload

Full-loop (fallback for truly ambiguous non-compound):
  Thought → Action → Observation → Final Answer (max 2 iterations)
"""
from __future__ import annotations

import json
import logging
import re
from typing import AsyncGenerator, List, Optional

from sqlalchemy.orm import Session

from backend.planner.planner import Planner, ExecutionPlan
from backend.retrieval.sql_retriever import retrieve_sql
from backend.retrieval.bm25_retriever import retrieve_bm25
from backend.retrieval.semantic_retriever import retrieve_semantic
from backend.retrieval.context_builder import build_context
from backend.llm.ollama_client import generate_stream
from backend.llm.prompt_templates import (
    REACT_DECISION_PROMPT,
    SUMMARIZE_EMAILS_PROMPT,
    DRAFT_REPLY_PROMPT,
    REASON_PROMPT,
    INSIGHTS_PROMPT,
)
from backend.agent.response_formatter import format_sse_chunk

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 2
VALID_ACTIONS = {"rule_based", "semantic", "answer"}


# ─── Helpers ────────────────────────────────────────────────────────────────

def _parse_react_json(raw: str) -> dict:
    """Extract first JSON object from raw LLM text (handles markdown fences)."""
    raw = re.sub(r"```(?:json)?", "", raw).strip()
    match = re.search(r"\{.*?\}", raw, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return {"thought": "parse error", "action": "answer", "action_input": raw}


async def _llm_single_call(prompt: str) -> str:
    """Run LLM non-streaming and collect full output."""
    tokens: List[str] = []
    async for tok in generate_stream(prompt):
        tokens.append(tok)
    return "".join(tokens)


def _retrieve_for_plan(db: Session, plan: ExecutionPlan) -> list:
    if plan.tier == "TIER_0_SQL":
        return retrieve_sql(db, plan)
    elif plan.tier == "TIER_1_BM25":
        return retrieve_bm25(db, plan)
    else:
        return retrieve_semantic(db, plan)


def _build_final_prompt(action: str, query: str, emails: list,
                         history: List[str], user_name: Optional[str]) -> str:
    """Build the correct final LLM prompt based on the original action intent."""
    context_str = (
        build_context(emails, action=action)
        if emails
        else "Observation history:\n" + "\n".join(history)
    )

    if action == "summarize":
        return SUMMARIZE_EMAILS_PROMPT.format(count=len(emails), query=query, context=context_str)
    elif action == "insights":
        return INSIGHTS_PROMPT.format(query=query, context=context_str)
    elif action in ("draft", "send"):
        tone = "Match the tone of the provided emails." if emails else ""
        sign_off = f"Sign off as: {user_name}." if user_name else ""
        return DRAFT_REPLY_PROMPT.format(
            query=query, context=context_str,
            tone_instruction=tone, sign_off_instruction=sign_off,
        )
    else:
        return REASON_PROMPT.format(query=query, context=context_str)


# ─── Main ReAct Pipeline ────────────────────────────────────────────────────

async def run_react_pipeline(
    query: str,
    db: Session,
    user_name: Optional[str] = None,
    original_action: str = "draft",
) -> AsyncGenerator[str, None]:
    """
    ReAct pipeline — only called for compound draft/send queries.

    Always uses fast-path:
      1. Extract retrieval sub-query (first part of compound)
      2. Retrieve emails via normal planner pipeline
      3. Generate draft with DRAFT_REPLY_PROMPT
      4. Emit compose payload
    """
    yield format_sse_chunk("status", "🧠 ReAct: Compound query detected...")

    # ── Split compound query: "find X and draft Y" → retrieval_part = "find X"
    # Try "and" split first, fall back to the whole query
    parts = re.split(r"\band\b", query, maxsplit=1, flags=re.I)
    retrieval_query = parts[0].strip() if len(parts) >= 1 else query

    yield format_sse_chunk("status", f"⚡ Fetching context: '{retrieval_query}'...")

    fetch_plan = Planner.create_plan(retrieval_query)
    fetch_plan.k = min(fetch_plan.k, 5)

    collected_emails = _retrieve_for_plan(db, fetch_plan)

    if not collected_emails:
        # Widen the search: re-plan with original full query
        logger.info("ReAct: no results for retrieval sub-query, trying full query")
        yield format_sse_chunk("status", "🔍 Widening search...")
        wide_plan = Planner.create_plan(query)
        wide_plan.k = 5
        collected_emails = _retrieve_for_plan(db, wide_plan)

    if not collected_emails:
        yield format_sse_chunk("status", "Drafting without email context...")
        # Draft without context (generic draft)
        from backend.llm.prompt_templates import DRAFT_REPLY_PROMPT
        tone, sign_off = "", f"Sign off as: {user_name}." if user_name else ""
        prompt = DRAFT_REPLY_PROMPT.format(
            query=query, context="(No matching emails found — write a generic reply)",
            tone_instruction=tone, sign_off_instruction=sign_off,
        )
        tokens: List[str] = []
        async for tok in generate_stream(prompt):
            tokens.append(tok)
            yield format_sse_chunk("text", tok)
        if tokens:
            yield _compose_event("".join(tokens), "", "Drafted Message")
        yield format_sse_chunk("done", "")
        return

    logger.info("ReAct: retrieved %d emails for context", len(collected_emails))
    yield format_sse_chunk("status", f"✅ Found {len(collected_emails)} emails — drafting response...")

    # ── Build final LLM prompt & stream ──────────────────────────────────────
    prompt = _build_final_prompt(original_action, query, collected_emails, [], user_name)

    tokens = []
    async for tok in generate_stream(prompt):
        tokens.append(tok)
        yield format_sse_chunk("text", tok)

    if tokens:
        full_response = "".join(tokens)

        if original_action in ("draft", "send"):
            recipient = collected_emails[0].sender if collected_emails else ""
            subject = f"Re: {collected_emails[0].subject}" if collected_emails else "Re: Your Email"
            yield _compose_event(full_response, recipient, subject)

    yield format_sse_chunk("done", "")


def _compose_event(body: str, to: str, subject: str) -> str:
    payload = {"type": "compose", "to": to, "subject": subject, "body": body}
    return f"data: {json.dumps(payload)}\n\n"
