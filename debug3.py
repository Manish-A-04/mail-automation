import sys
import asyncio
sys.path.append('.')
from backend.agent.pipeline import run_pipeline

queries = [
    "did i recieve any important mail today",
    "did i recieve any mail from boss last hour",
    "summarize all the mails from github today"
]

async def main():
    for q in queries:
        print(f"\nEvaluating: {q}")
        async for c in run_pipeline(q, 'Demo User'):
            print(c, end='')
        print("\n-------------------------")

asyncio.run(main())
