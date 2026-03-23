import os
import sys
import asyncio

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from backend.agent.pipeline import run_pipeline
from backend.agent.cache import query_cache
from backend.indexing.pipeline import load_indexes

IGNORE_CATEGORIES = {
    "Simple", "Conversational", "Command style", "Direct", "Time + sender", 
    "Relative", "Specific", "Single email", "Sender specific", "Time specific", 
    "Bulk", "Basic", "With recipient"
}

def extract_queries(filepath):
    queries = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line: continue
            if any(emoji in line for emoji in ["📥", "📄", "🧠", "🧾", "✍️", "📎", "🔎", "⭐", "📅"]):
                continue
            if line in IGNORE_CATEGORIES:
                continue
            queries.append(line)
    return queries

async def test_all_queries():
    load_indexes()
    queries = extract_queries("testing_queries.txt")
    print(f"Testing {len(queries)} queries...\n")
    
    with open("query_test_results.txt", "w", encoding="utf-8") as out:
        for q in queries:
            print(f"Testing: {q}")
            out.write(f"Query: {q}\n")
            query_cache.clear() # clear cache to test actual execution
            
            try:
                chunks = []
                async for chunk in run_pipeline(q):
                    if chunk.startswith("data:"):
                        chunks.append(chunk.strip())
                out.write("\n".join(chunks) + "\n")
            except Exception as e:
                out.write(f"ERROR: {str(e)}\n")
            
            out.write("-" * 80 + "\n")
            
if __name__ == "__main__":
    asyncio.run(test_all_queries())
