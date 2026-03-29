"""
backend/retrieval/sql_retriever.py — Tier 0 structured metadata retrieval.
"""
import logging
from typing import List

from sqlalchemy.orm import Session

from backend.db.crud import get_emails_filtered
from backend.db.models import Email
from backend.planner.planner import ExecutionPlan

logger = logging.getLogger(__name__)


def retrieve_sql(db: Session, plan: ExecutionPlan) -> List[Email]:
    """Retrieve exactly using parsed filters."""
    logger.info("Running SQL Retrieval with filters: %s, k=%d", plan.sql_filters, plan.k)
    return get_emails_filtered(
        db,
        sender=plan.sql_filters.get("sender"),
        date_from=plan.sql_filters.get("date_from"),
        date_to=plan.sql_filters.get("date_to"),
        is_read=plan.sql_filters.get("is_read"),
        has_attachments=plan.sql_filters.get("has_attachments"),
        min_priority=plan.sql_filters.get("min_priority"),
        limit=plan.k,
        exclude_last_n=plan.exclude_last_n,
    )
