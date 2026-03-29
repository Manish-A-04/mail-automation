"""
test_selected_queries.py — Routing correctness test for all 100 queries.
Reads queries from testing_queries.txt, runs Intent + Planner for each,
and writes a compact routing report to out_selected.txt.
"""
from backend.intent.compiler import IntentCompiler
from backend.planner.planner import Planner


def run_routing_test():
    with open("testing_queries.txt", encoding="utf-8") as f:
        raw_lines = f.readlines()

    # Extract only query lines (non-empty, not emoji headers)
    queries = []
    for line in raw_lines:
        line = line.strip()
        if not line:
            continue
        # Skip section header lines (start with emoji or digit+dot)
        if line[0] in "📧🟢" or (len(line) > 2 and line[0].isdigit() and line[1] == "."):
            continue
        queries.append(line)

    print(f"Testing {len(queries)} queries...")

    with open("out_selected.txt", "w", encoding="utf-8") as out:
        for i, q in enumerate(queries, 1):
            try:
                intent = IntentCompiler.compile(q)
                plan = Planner.create_plan(q)
                line = (
                    f"[{i:03d}] Q: {q}\n"
                    f"       action={intent.action} | tier={plan.tier} | compound={plan.is_compound}\n"
                    f"       sender={intent.sender!r} | topic={intent.topic!r} | "
                    f"date={intent.date_filter!r} | k={plan.k}\n"
                    f"       filters={plan.sql_filters}\n"
                    f"       {'─'*60}\n"
                )
            except Exception as e:
                line = f"[{i:03d}] ERROR: {q!r} → {e}\n"
            out.write(line)

    print("Done! Results written to out_selected.txt")


if __name__ == "__main__":
    run_routing_test()
