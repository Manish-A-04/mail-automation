"""
backend/agent/react_loop.py — ReAct (Reason + Act) Loop.

Activated when a user query exceeds REACT_THRESHOLD words.
The LLM iterates through Thought → Action → Observation cycles (max 3)
to decide which retrieval tool best answers the query before generating
the final response.

Tool actions available to the LLM:
  - rule_based : SQL + BM25 keyword retrieval  (Tier 0/1)
  - semantic   : FAISS vector search            (Tier 2)
  - hybrid     : BM25 + Semantic merged results
  - answer     : Exit loop, produce final LLM response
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
from backend.retrieval.hybrid_retriever import retrieve_hybrid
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

MAX_ITERATIONS = 3
VALID_ACTIONS = {"rule_based", "semantic", "hybrid", "answer"}


# ─── Helpers ────────────────────────────────────────────────────────────────

def _parse_react_json(raw: str) -> dict:
    """Extract the first JSON object from raw LLM text (handles markdown fences)."""
    # Strip markdown code blocks if present
    raw = re.sub(r"```(?:json)?", "", raw).strip()
    # Find the first {...}
    match = re.search(r"\{.*?\}", raw, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return {"thought": "Could not parse", "action": "answer", "action_input": raw}


async def _llm_single_call(prompt: str) -> str:
    """Run LLM non-streaming and collect full output as a string."""
    tokens: List[str] = []
    async for tok in generate_stream(prompt):
        tokens.append(tok)
    return "".join(tokens)


async def _execute_tool(
    action: str,
    action_input: str,
    query: str,
    db: Session,
) -> tuple[list, str]:
    """
    Execute a retrieval tool and return (emails, observation_text).
    The observation text is fed back to the LLM on the next ReAct turn.
    """
    # Build a minimal plan from the action_input (refined query)
    plan: ExecutionPlan = Planner.create_plan(action_input or query)

    emails = []
    if action == "rule_based":
        if plan.tier == "TIER_0_SQL":
            emails = retrieve_sql(db, plan)
        else:
            emails = retrieve_bm25(db, plan)
        tool_label = "Rule-Based (SQL/BM25)"

    elif action == "semantic":
        # Force semantic regardless of what planner chose
        from backend.db.models import Email as EmailModel  # noqa: PLC0415
        plan.tier = "TIER_2_SEMANTIC"
        plan.query_string = action_input or query
        emails = retrieve_semantic(db, plan)
        tool_label = "Semantic (FAISS)"

    elif action == "hybrid":
        plan.query_string = action_input or query
        emails = retrieve_hybrid(db, plan)
        tool_label = "Hybrid (BM25 + Semantic)"

    else:
        return [], "No retrieval performed — proceeding to final answer."

    if not emails:
        observation = f"[{tool_label}] No emails found for: '{action_input}'"
    else:
        snippets = []
        for i, e in enumerate(emails[:5], 1):
            subject = getattr(e, "subject", "—")
            sender = getattr(e, "sender", "—")
            snippets.append(f"  {i}. From: {sender} | Subject: {subject}")
        observation = (
            f"[{tool_label}] Retrieved {len(emails)} email(s):\n"
            + "\n".join(snippets)
        )

    logger.info("ReAct observation: %s", observation)
    return emails, observation


# ─── Main ReAct Pipeline ─────────────────────────────────────────────────────

async def run_react_pipeline(
    query: str,
    db: Session,
    user_name: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Full ReAct pipeline for complex queries (> 30 words).
    Yields SSE-formatted chunks identical to the standard pipeline.
    """
    yield format_sse_chunk("status", "🧠 ReAct: Reasoning about complex query...")

    history: List[str] = []
    observation: str = "No retrieval performed yet."
    collected_emails: list = []
    final_action_input: str = query
    used_actions: set = set()

    for iteration in range(1, MAX_ITERATIONS + 1):
        yield format_sse_chunk(
            "status",
            f"🔄 ReAct iteration {iteration}/{MAX_ITERATIONS} — Deciding retrieval tool..."
        )

        # ── Thought + Action decision ──────────────────────────────────────
        decision_prompt = REACT_DECISION_PROMPT.format(
            history="\n".join(history) if history else "None",
            observation=observation,
            query=query,
        )

        raw_decision = await _llm_single_call(decision_prompt)
        parsed = _parse_react_json(raw_decision)

        thought = parsed.get("thought", "")
        action = parsed.get("action", "answer").lower().strip()
        action_input = parsed.get("action_input", query).strip() or query

        # Validate action
        if action not in VALID_ACTIONS:
            logger.warning("ReAct: Invalid action '%s', defaulting to answer", action)
            action = "answer"

        logger.info(
            "ReAct[%d] thought=%r action=%s input=%r",
            iteration, thought, action, action_input,
        )

        history.append(
            f"[Iter {iteration}] Thought: {thought} | Action: {action} | Input: {action_input}"
        )

        # ── Execute or Exit ────────────────────────────────────────────────
        if action == "answer" or action in used_actions:
            if action in used_actions:
                yield format_sse_chunk(
                    "status",
                    f"⚡ ReAct: Already tried '{action}', converging to final answer."
                )
            else:
                yield format_sse_chunk("status", "✅ ReAct: Converged — generating final answer...")
            final_action_input = action_input
            break

        used_actions.add(action)
        yield format_sse_chunk("status", f"🔍 ReAct: Executing tool '{action}'...")

        emails, observation = await _execute_tool(action, action_input, query, db)
        if emails:
            collected_emails = emails  # keep the best retrieval result
        final_action_input = action_input

    else:
        # Loop exhausted without 'answer' action
        yield format_sse_chunk("status", "⚡ ReAct: Max iterations reached — generating answer from best results...")

    # ── Final LLM Response ─────────────────────────────────────────────────
    yield format_sse_chunk("status", "Generating response...")

    if collected_emails:
        context_str = build_context(collected_emails, action="summarize")
        prompt = SUMMARIZE_EMAILS_PROMPT.format(
            count=len(collected_emails),
            query=query,
            context=context_str,
        )
    else:
        context_str = f"Observation history:\n" + "\n".join(history)
        prompt = REASON_PROMPT.format(query=query, context=context_str)

    collected_tokens: List[str] = []
    async for token in generate_stream(prompt):
        collected_tokens.append(token)
        yield format_sse_chunk("text", token)

    yield format_sse_chunk("done", "")
