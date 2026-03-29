from backend.intent.compiler import IntentCompiler
from backend.planner.planner import Planner

queries = [
    "Did i get any mail reagrding meeting",
    "important mails recieved this week"
]

with open("verify_output.txt", "w", encoding="utf-8") as f:
    for q in queries:
        res = IntentCompiler.compile(q)
        plan = Planner.create_plan(q)
        f.write(f"Q: {q}\n")
        f.write(f"   -> action: {res.action}, tier: {plan.tier}\n")
        f.write(f"   -> sender: {res.sender}, date_filter: {res.date_filter}, topic: {res.topic}\n")
        f.write(f"   -> unread: {res.is_unread}, attach: {res.has_attachments}, priority: {res.is_priority}\n")
        f.write(f"   -> sql_filters: { {k: str(v) for k,v in plan.sql_filters.items()} }\n")
        f.write(f"   -> query_string: {plan.query_string}\n")
        f.write("-" * 60 + "\n")
