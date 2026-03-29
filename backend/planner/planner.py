"""
backend/planner/planner.py — Execution Planner.
Maps IntentResult -> ExecutionPlan (Tier 0, 1, or 2).

Tier routing rules:
  TIER_0_SQL  — structured filters only (sender, date, count, unread, attachments)
  TIER_1_BM25 — keyword topic search (fast, no vector model)
  TIER_2_SEMANTIC — abstract / long-form queries with no clear keywords (last resort)
"""
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional, Dict, Literal

from backend.intent.compiler import IntentResult, IntentCompiler
from backend.intent.temporal import resolve_date

logger = logging.getLogger(__name__)

RetrievalTier = Literal["TIER_0_SQL", "TIER_1_BM25", "TIER_2_SEMANTIC"]

# Actions that produce LLM-generated text responses
GENERATIVE_ACTIONS = {"summarize", "draft", "send", "insights", "reason", "greeting"}


@dataclass
class ExecutionPlan:
    tier: RetrievalTier
    action: str
    sql_filters: Dict[str, any] = field(default_factory=dict)
    query_string: Optional[str] = None
    k: int = 10
    exclude_last_n: Optional[int] = None
    is_thread_search: bool = False
    is_unread: Optional[bool] = None
    has_attachments: Optional[bool] = None
    is_priority: Optional[bool] = None
    recipient: Optional[str] = None
    is_compound: bool = False   # True → route to ReAct drafting loop


class Planner:
    """Decision engine that routes intents to the optimal retrieval tier."""

    @classmethod
    def create_plan(cls, text: str) -> ExecutionPlan:
        intent = IntentCompiler.compile(text)
        logger.info("Compiled Intent: %s", intent)

        plan = ExecutionPlan(
            tier="TIER_0_SQL",  # Default to cheapest
            action=intent.action,
            is_thread_search=intent.is_thread_search,
            is_unread=intent.is_unread,
            has_attachments=intent.has_attachments,
            is_priority=intent.is_priority,
            k=intent.ordinal_k or 10,
            exclude_last_n=intent.exclude_last_n,
            recipient=intent.recipient,
            is_compound=intent.is_compound,
        )

        # ── Build SQL filters ──────────────────────────────────────────────
        if intent.sender:
            plan.sql_filters["sender"] = intent.sender
        # For drafting a reply "to" someone, we look for emails received "from" them for context.
        elif intent.recipient and intent.action in ("draft", "send"):
            plan.sql_filters["sender"] = intent.recipient

        if intent.date_filter:
            dt = resolve_date(intent.date_filter)
            if dt:
                df = intent.date_filter.lower()
                if any(kw in df for kw in ["hour", "minute", "now"]):
                    plan.sql_filters["date_from"] = dt
                    plan.sql_filters["date_to"] = datetime.utcnow()
                elif any(kw in df for kw in [
                    "year", "month", "week", "days", "hours",
                    "morning", "evening", "tonight"
                ]):
                    plan.sql_filters["date_from"] = dt.date()
                    plan.sql_filters["date_to"] = datetime.utcnow().date()
                elif df.isdigit() and len(df) == 4:
                    plan.sql_filters["date_from"] = date(int(df), 1, 1)
                    plan.sql_filters["date_to"] = date(int(df), 12, 31)
                else:
                    plan.sql_filters["date_from"] = dt.date()
                    plan.sql_filters["date_to"] = dt.date()

        if intent.is_unread:
            plan.sql_filters["is_read"] = False
        if intent.has_attachments:
            plan.sql_filters["has_attachments"] = True
        if intent.is_priority:
            plan.tier = "TIER_2_SEMANTIC"
            if not plan.query_string:
                plan.query_string = "important urgent job offers meetings deadlines project reviews"
            plan.sql_filters.pop("min_priority", None)

        # ── Tier Routing Decision ──────────────────────────────────────────

        # 0. Greeting → no retrieval needed
        if intent.action == "greeting":
            plan.tier = "TIER_0_SQL"
            plan.k = 0
            return plan

        # 1. Topic / keyword present → BM25 (always faster and better for keywords)
        if intent.topic:
            plan.query_string = intent.topic
            plan.tier = "TIER_1_BM25"

            # Cap k for summarization to keep context small
            if intent.action in ("summarize", "insights", "reason"):
                plan.k = min(plan.k, 5)
            elif intent.action in ("draft", "send"):
                plan.k = min(plan.k, 3)

        # 2. Draft/send with SQL filters → use SQL to fetch context emails
        elif intent.action in ("draft", "send") and plan.sql_filters:
            plan.tier = "TIER_0_SQL"
            plan.k = min(plan.k, 5)

        # 3. Reason/insights with no topic but has SQL filters → SQL then format
        elif intent.action in ("reason", "insights") and plan.sql_filters:
            plan.tier = "TIER_0_SQL"
            plan.k = min(plan.k, 10)

        # 5. Reason/insights with no topic and no SQL filters → FAISS for broad context
        elif intent.action in ("reason", "insights"):
            plan.tier = "TIER_2_SEMANTIC"
            plan.query_string = text
            plan.k = 10

        # 6. Summarize with no topic and no SQL filters → fetch latest emails (SQL)
        elif intent.action == "summarize" and not plan.sql_filters:
            plan.tier = "TIER_0_SQL"
            plan.k = plan.k or 5

        # 7. Draft/send with no filters and no topic → fetch latest emails (SQL)
        elif intent.action in ("draft", "send") and not plan.sql_filters:
            plan.tier = "TIER_0_SQL"
            plan.k = min(plan.k, 3)

        # 8. If priority was set, keep its tier
        elif intent.is_priority:
            pass

        # 9. Everything else → SQL (structured fetch by sender/date/count/flags)
        else:
            plan.tier = "TIER_0_SQL"

        logger.info(
            "Execution Plan: Tier=%s, Action=%s, filters=%s, k=%d, "
            "exclude=%s, compound=%s, topic=%r",
            plan.tier, plan.action, plan.sql_filters, plan.k,
            plan.exclude_last_n, plan.is_compound, intent.topic,
        )
        return plan
