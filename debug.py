import sys
import json
sys.path.append('.')
from backend.intent.compiler import IntentCompiler

queries = [
    "did i recieve any important mail today",
    "did i recieve any mail from boss last hour",
    "summarize all the mails from github today"
]

for q in queries:
    res = IntentCompiler.compile(q)
    print(f"\nQuery: {q}")
    print(json.dumps(vars(res), indent=2, default=str))
