import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from backend.intent.compiler import IntentCompiler
from backend.planner.planner import Planner

queries = [
    "Emails from GitHub today",
    "Emails from John yesterday",
    "Emails from last month",
    "Emails from 2024",
    "Get recent emails apart from last one"
]

from backend.agent.pipeline import run_pipeline
import asyncio

async def main():
    with open("out.txt", "w", encoding="utf-8") as f:
        for q in queries:
            f.write(f"Q: {q}\n")
            async for chunk in run_pipeline(q):
                f.write(f"  {chunk.strip()}\n")
            f.write("-" * 50 + "\n")

if __name__ == "__main__":
    asyncio.run(main())
