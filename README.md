# 📬 Mail Automation — AI Email OS

An intelligent, local-first email management system powered by **ReAct (Reason + Act)** agentic loops, a deterministic 3-tier retrieval pipeline, and an Ollama-backed LLM. No cloud dependencies — everything runs on your machine.

---

## ✨ Key Features

| Feature | Description |
|---|---|
| 🧠 **ReAct Loop** | LLM-driven Thought → Action → Observe cycles for complex queries |
| ⚡ **Rule-Based Pipeline** | Zero-LLM fast path for simple, structured queries |
| 🔍 **3-Tier Retrieval** | SQL → BM25 → Semantic, each layer progressively deeper |
| 🗣️ **Natural Language** | Plain-English email commands, no syntax to learn |
| 🔒 **Local-First** | SQLite + FAISS + Ollama — fully offline capable |
| 📡 **SSE Streaming** | Real-time token streaming via Server-Sent Events |

---

## 🏗️ System Architecture

```
User Query (natural language)
         │
         ▼
  ┌─────────────────────┐
  │    Cache Layer       │  ← Skip entire pipeline on cache hit
  └──────────┬──────────┘
             │
     word_count > 30?
      ┌──────┴──────┐
     YES            NO
      │              │
      ▼              ▼
 ┌─────────┐   ┌──────────────────────────────────┐
 │  ReAct  │   │   Rule-Based Pipeline             │
 │  Loop   │   │                                  │
 └────┬────┘   │  IntentCompiler (regex/rules)     │
      │        │       ↓                           │
      │        │  Planner (tier decision)           │
      │        │       ↓                           │
      │        │  Tier 0: SQL Retriever             │
      │        │  Tier 1: BM25 Retriever            │
      │        │  Tier 2: Semantic (FAISS) Retriever│
      │        └──────────────┬───────────────────-┘
      │                       │
      └───────────────────────┘
                    │
              Context Builder
                    │
              LLM (Ollama)
                    │
             SSE Response Stream
```

---

## 🧠 ReAct Loop — The Core Intelligence

> **Activated automatically when query length exceeds 30 words.**

The **ReAct pattern** (Reasoning + Acting) enables the system to decompose ambiguous or multi-step email queries by alternating between *thinking* and *doing*, just like an expert human assistant would.

### How It Works

```
┌─────────────────────────────────────────────────────────────┐
│                      ReAct Loop                             │
│                   (max 3 iterations)                        │
│                                                             │
│  ┌──────────┐    ┌──────────┐    ┌──────────────────────┐  │
│  │ THOUGHT  │───►│  ACTION  │───►│     OBSERVATION      │  │
│  │          │    │          │    │                      │  │
│  │ LLM asks │    │ Choose   │    │ Execute retrieval    │  │
│  │ itself:  │    │ a tool:  │    │ tool, collect emails,│  │
│  │ "What    │    │          │    │ summarize results,   │  │
│  │ kind of  │    │ rule_based│   │ feed back to LLM.   │  │
│  │ retrieval│    │ semantic  │   │                      │  │
│  │ fits?"   │    │ hybrid    │   │                      │  │
│  │          │    │ answer ◄──┼───┼── Exit when ready   │  │
│  └──────────┘    └──────────┘    └──────────────────────┘  │
│       ▲                │                    │               │
│       └────────────────┴────────────────────┘               │
│                   Next iteration                            │
└─────────────────────────────────────────────────────────────┘
                          │
                    Final LLM Response
```

### Tool Descriptions

| Tool | Retrieval Layer | Best For |
|---|---|---|
| `rule_based` | Tier 0 (SQL) + Tier 1 (BM25) | Sender, date, unread, attachments, explicit keywords |
| `semantic` | Tier 2 (FAISS vectors) | Abstract intent, topic inference, fuzzy/situational queries |
| `hybrid` | BM25 + Semantic merged | Mixed queries with both explicit and conceptual elements |
| `answer` | — (exit signal) | Enough context gathered; proceed to final answer generation |

### Why ReAct?

| Naive Approach | ReAct Approach |
|---|---|
| Picks one retrieval method upfront | Reasons about the *best* method first |
| No ability to recover from poor results | Observes results and can pivot tool choice |
| Black-box — no audit trail | Emits `thought` for each decision (inspectable) |
| Single-shot — can't iterate | Up to 3 grounded iterations before answering |

### Example Trace

**Query:** *"I need all emails from my manager mentioning the Q4 budget review, check if any have attachments, and list action items I need to finish before month end"*  
*(word count = 35, triggers ReAct)*

```
Iter 1 | Thought: "Query mentions a specific sender + topic + attachments — structured lookup first."
        | Action:  rule_based
        | Input:   "emails from manager Q4 budget attachments"
        | Observe: 2 emails found (From: manager@..., Subject: Q4 Budget Review)

Iter 2 | Thought: "Have enough context. Action items need semantic understanding of email body."
        | Action:  answer
        → Exit loop → LLM summarises action items from observed emails
```

---

## ⚡ Rule-Based Pipeline — Tier Details

For short queries (≤ 30 words), the system skips the LLM entirely for intent parsing, using a deterministic rule/regex engine.

### Tier 0 — SQL Retriever
- **When:** Sender, date, read status, attachments, `last N` requests
- **How:** Direct SQLite queries — sub-millisecond, zero LLM cost
- **Fast path:** `fetch`/`thread` actions skip LLM entirely and format results directly

### Tier 1 — BM25 Retriever
- **When:** Topic present, ≤ 2 keywords (exact keyword match needed)
- **How:** Sparse keyword scoring over email subject + body index

### Tier 2 — Semantic (FAISS) Retriever
- **When:** Topic > 2 words, abstract/long descriptions, `summarize`/`draft`/`send` actions
- **How:** Dense vector similarity search via FAISS embeddings

### Hybrid Retriever
- **When:** Available as a ReAct tool for mixed queries
- **How:** Score-level fusion of BM25 + FAISS results

---

## 📁 Project Structure

```
mail-automation/
├── backend/
│   ├── agent/
│   │   ├── pipeline.py          # Main orchestrator (30-word gate here)
│   │   ├── react_loop.py        # ← ReAct engine (NEW)
│   │   ├── cache.py             # LRU query cache
│   │   └── response_formatter.py
│   ├── intent/
│   │   ├── compiler.py          # Rule+Regex intent parser (no LLM)
│   │   └── temporal.py          # Date parsing
│   ├── planner/
│   │   └── planner.py           # Tier routing decision engine
│   ├── retrieval/
│   │   ├── sql_retriever.py     # Tier 0
│   │   ├── bm25_retriever.py    # Tier 1
│   │   ├── semantic_retriever.py# Tier 2
│   │   ├── hybrid_retriever.py  # BM25 + Semantic
│   │   └── context_builder.py   # Format emails for LLM context
│   ├── llm/
│   │   ├── ollama_client.py     # Streaming LLM client
│   │   └── prompt_templates.py  # All prompts incl. REACT_DECISION_PROMPT
│   ├── db/
│   │   ├── models.py            # SQLAlchemy Email model
│   │   └── init_db.py
│   ├── indexing/
│   │   ├── imap_fetcher.py      # Fetch emails via IMAP
│   │   ├── email_parser.py      # Parse raw emails
│   │   ├── embedding_indexer.py # Build FAISS index
│   │   ├── priority.py          # Priority scoring
│   │   ├── summarizer.py        # Per-email summarization
│   │   └── smtp_sender.py       # Send email via SMTP
│   └── api/                     # FastAPI SSE endpoint
├── frontend/                    # Web UI
├── config/
│   └── settings.py
├── scripts/
│   └── seed_demo.py             # Inject demo emails
├── testing_queries.txt          # 340+ test queries
├── run_all_tests.py
└── requirements.txt
```

---

## 🚀 Quick Start

### 1. Prerequisites

- Python 3.10+
- [Ollama](https://ollama.ai) running locally (`ollama serve`)
- A model pulled: `ollama pull llama3` (or any model in `config/settings.py`)

### 2. Install Dependencies

```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure Environment

```powershell
copy .env.example .env
# Edit .env with your IMAP/SMTP credentials
```

### 4. Seed Demo Data

```powershell
python scripts/seed_demo.py
```

### 5. Run the Backend

```powershell
uvicorn backend.api.main:app --reload --port 8000
```

### 6. Open the Frontend

Open `frontend/index.html` in your browser or navigate to `http://localhost:8000`.

---

## 💬 Query Examples

### Short Queries → Rule-Based Pipeline (≤ 30 words)

```
Show my unread emails
Emails from GitHub today
Summarize last 5 emails
Show emails with attachments
Draft a reply to HR
Show urgent emails
```

### Long Queries → ReAct Loop (> 30 words)

```
"I need you to find all emails from my manager that mention the Q4 budget
review deadline, check if any have attachments, and summarize the action
items I need to complete before the end of this month"

"Can you look through all the emails I received last week and identify any
that mention a meeting or interview, then tell me who sent them and what
the key details were so I can plan my schedule"
```

---

## ⚙️ Configuration

| Setting | Location | Default |
|---|---|---|
| `REACT_THRESHOLD` | `backend/agent/pipeline.py` | `30` words |
| `MAX_ITERATIONS` | `backend/agent/react_loop.py` | `3` |
| LLM model name | `config/settings.py` | `llama3` |
| Cache TTL | `backend/agent/cache.py` | `100` entries (LRU) |

---

## 🛠️ Technology Stack

| Layer | Technology |
|---|---|
| **LLM** | Ollama (local) — any GGUF model |
| **Vector Search** | FAISS |
| **Keyword Search** | BM25 (rank_bm25) |
| **Structured DB** | SQLite + SQLAlchemy |
| **API** | FastAPI + Server-Sent Events |
| **Email** | IMAP (fetch) + SMTP (send) |
| **ReAct Pattern** | Custom (no LangChain dependency) |

---

## 🔄 Pipeline Decision Logic Summary

```
Query received
    ├── Cache hit?          → return cached response immediately
    ├── word_count > 30?    → ReAct Loop (LLM decides tools dynamically)
    └── word_count ≤ 30?    → Rule-Based:
            ├── greeting?           → TIER_0 (skip retrieval, LLM greets)
            ├── topic (1-2 words)?  → TIER_1 BM25
            ├── topic (3+ words)?   → TIER_2 Semantic
            ├── summarize/draft
            │   with no filters?   → TIER_2 Semantic
            └── sender/date/unread? → TIER_0 SQL
                    └── fetch only? → Fast path (no LLM at all)
```

---

## 📄 License

MIT — use freely for personal or commercial projects.
