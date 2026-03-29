"""
run_all_tests.py — Test harness for all 100 queries in testing_queries.txt.
Runs each query through the full pipeline and logs tier, timing, and truncated output.
"""
import os
import sys
import asyncio
import time

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from backend.agent.pipeline import run_pipeline
from backend.agent.cache import query_cache
from backend.indexing.pipeline import load_indexes

# ── query extractor ──────────────────────────────────────────────────────────
SKIP_PREFIXES = ("🟢", "📧", "#", "")

def extract_queries(filepath: str):
    queries = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            # Skip emoji section headers and blank lines
            if any(line.startswith(p) for p in ("🟢", "📧")) or len(line) < 4:
                continue
            queries.append(line)
    return queries


# ── runner ───────────────────────────────────────────────────────────────────
async def test_all_queries(queries):
    load_indexes()
    print(f"Testing {len(queries)} queries…\n")

    results = []
    with open("query_test_results.txt", "w", encoding="utf-8") as out:
        for idx, q in enumerate(queries, 1):
            print(f"[{idx:03d}] {q}")
            query_cache.clear()

            start = time.perf_counter()
            chunks = []
            error = None
            try:
                async for chunk in run_pipeline(q, user_name="Demo User"):
                    chunks.append(chunk.strip())
            except Exception as e:
                error = str(e)
            elapsed = time.perf_counter() - start

            # Collect only data chunks
            text_chunks = [c for c in chunks if c.startswith("data:") and '"text"' in c and '"type"' in c]
            status_chunks = [c for c in chunks if c.startswith("data:") and '"status"' in c and '"type"' in c]

            # Determine tier / path from status messages
            tier_hint = "?"
            for s in status_chunks:
                s_upper = s.upper()
                if "TIER 0 SQL" in s_upper or "SQL" in s_upper:
                    tier_hint = "TIER_0_SQL"
                elif "TIER 1 BM25" in s_upper or "KEYWORD" in s_upper:
                    tier_hint = "TIER_1_BM25"
                elif "TIER 2 SEMANTIC" in s_upper or "SEMANTIC" in s_upper:
                    tier_hint = "TIER_2_SEMANTIC"
                elif "REACT" in s_upper or "FAST-PATH" in s_upper:
                    tier_hint = "REACT"
                    break

            # Write to file
            out.write(f"[{idx:03d}] Query : {q}\n")
            out.write(f"       Tier  : {tier_hint} | Time: {elapsed:.2f}s\n")
            if error:
                out.write(f"       ERROR : {error}\n")
            elif text_chunks:
                # Extract raw text value from JSON
                import json as _json
                texts = []
                for c in text_chunks:
                    try:
                        obj = _json.loads(c[len("data:"):].strip())
                        texts.append(obj.get("content", ""))
                    except Exception:
                        pass
                preview = "".join(texts)[:300].replace("\n", " ")
                out.write(f"       Output: {preview}…\n" if len("".join(texts)) > 300 else f"       Output: {''.join(texts)}\n")
            else:
                out.write(f"       Output: (no text — likely fast-path list or empty result)\n")
            out.write("-" * 80 + "\n")

            results.append({
                "idx": idx, "query": q, "tier": tier_hint,
                "elapsed": elapsed, "ok": not error,
            })

    # Summary
    ok = sum(1 for r in results if r["ok"])
    slow = [r for r in results if r["elapsed"] > 15]
    print(f"\n{'='*60}")
    print(f"  RESULTS: {ok}/{len(results)} passed")
    if slow:
        print(f"  SLOW (>15s): {len(slow)} queries")
        for r in slow[:5]:
            print(f"    [{r['idx']:03d}] {r['query'][:60]}  ({r['elapsed']:.1f}s)")
    print(f"  Full output → query_test_results.txt")
    print(f"{'='*60}")


if __name__ == "__main__":
    queries = extract_queries("testing_queries.txt")
    asyncio.run(test_all_queries(queries))
