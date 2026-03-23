from backend.intent.compiler import IntentCompiler
from backend.planner.planner import Planner

def test_compiler():
    queries = [
        "Fetch my inbox", "Show unread emails", 
        "Show emails from GitHub", "Emails from today", 
        "Show last 5 emails", "Show last 5 emails excluding latest",
        "Open the latest email", "Summarize the last email",
        "Extract action items from email", "Draft mail to John",
        "Reply to last email", "Write a formal email",
        "Download attachments", "Find emails with invoice",
        "Any critical emails?", "Any meetings scheduled?"
    ]

    with open("safe_output.txt", "w", encoding="utf-8") as f:
        for q in queries:
            res = IntentCompiler.compile(q)
            plan = Planner.create_plan(q)
            f.write(f"Q: {q}\n")
            f.write(f"   -> action: {res.action}, tier: {plan.tier}\n")
            f.write(f"   -> sender: {res.sender}, recip: {res.recipient}, topic: {res.topic}\n")
            f.write(f"   -> unread: {res.is_unread}, attach: {res.has_attachments}, priority: {res.is_priority}\n")
            f.write(f"   -> sql_filters: { {k: str(v) for k,v in plan.sql_filters.items()} }\n")
            f.write("-" * 60 + "\n")

if __name__ == "__main__":
    test_compiler()
