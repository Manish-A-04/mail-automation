"""
backend/planner/planner.py — Execution Planner.
Maps IntentResult -> ExecutionPlan (Tier 0, 1, or 2).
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
        )

        # Build SQL filters
        if intent.sender:
            plan.sql_filters["sender"] = intent.sender

        if intent.date_filter:
            dt = resolve_date(intent.date_filter)
            if dt:
                df = intent.date_filter.lower()
                if "year" in df or "month" in df or "week" in df or "days" in df:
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
            plan.sql_filters["min_priority"] = 1

        # Decision Logic for Tiers
        
        # 0. Greeting -> Special Tier
        if intent.action == "greeting":
            plan.tier = "TIER_0_SQL" # Dummy tier, agent will handle skip
            plan.k = 0
            return plan

        # 1. Topic search -> Needs Text Retrieval (BM25 or Semantic)
        if intent.topic:
            plan.query_string = intent.topic
            # If short/exact keyword looking -> Tier 1
            if len(intent.topic.split()) <= 2:
                plan.tier = "TIER_1_BM25"
            else:
                # Abstract/Long/Semantic -> Tier 2
                plan.tier = "TIER_2_SEMANTIC"
                
            # Limit matches for summarize to keep context window small
            if intent.action == "summarize":
                plan.k = 3

        # 2. Open summarization / context without topic -> pure FAISS search using raw query
        elif intent.action in ["summarize", "draft", "send"] and not plan.sql_filters:
            plan.tier = "TIER_2_SEMANTIC"
            plan.query_string = text
            if plan.k == 10: plan.k = 3


        # 3. Explicit SQL bounds found -> force Tier 0
        else:
            plan.tier = "TIER_0_SQL"

        logger.info("Execution Plan: Tier=%s, Action=%s, filters=%s, k=%d, exclude=%s", 
                    plan.tier, plan.action, plan.sql_filters, plan.k, plan.exclude_last_n)
        return plan
