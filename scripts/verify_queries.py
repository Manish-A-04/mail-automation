import sys
import os
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.db.init_db import SessionLocal
from backend.intent.compiler import IntentCompiler
from backend.planner.planner import Planner
from backend.retrieval.sql_retriever import retrieve_sql
from backend.retrieval.bm25_retriever import retrieve_bm25
from backend.retrieval.semantic_retriever import retrieve_semantic

def test_pipeline():
    queries = [
        "Fetch my inbox", 
        "Show unread emails", 
        "Show emails from GitHub", 
        "Emails from today", 
        "Download attachments", 
        "Find emails with invoice",
        "Any critical emails?", 
        "Any meetings scheduled?",
        "Important emails from boss"
    ]

    db = SessionLocal()

    with open("pipeline_test_output.txt", "w", encoding="utf-8") as f:
        for q in queries:
            intent = IntentCompiler.compile(q)
            plan = Planner.create_plan(q)
            
            f.write(f"Q: {q}\n")
            f.write(f"PLAN: action={plan.action}, tier={plan.tier}, sql_filters={plan.sql_filters}, query={plan.query_string}\n")
            
            emails = []
            if plan.tier == "TIER_0_SQL":
                emails = retrieve_sql(db, plan)
            elif plan.tier == "TIER_1_BM25":
                emails = retrieve_bm25(db, plan)
            else:
                emails = retrieve_semantic(db, plan)
            
            f.write(f"RETRIEVED ({len(emails)} emails):\n")
            for e in emails[:3]: # Cap output at 3
                f.write(f"  - [{e.priority}] {e.subject} (From: {e.sender}) [Read: {e.is_read}, Attach: {e.has_attachments}]\n")
            f.write("-" * 80 + "\n")
            
    db.close()
    print("Verification complete! Check pipeline_test_output.txt")

if __name__ == "__main__":
    test_pipeline()
