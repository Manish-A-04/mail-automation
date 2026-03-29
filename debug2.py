import sys
import asyncio
sys.path.append('.')
from backend.agent.pipeline import run_pipeline

async def main():
    print("Testing pipeline...")
    async for c in run_pipeline('summarize all the mails from github today', 'Demo User'):
        print(c, end='')
    print("\nDone.")

asyncio.run(main())
