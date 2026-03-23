"""
backend/llm/prompt_templates.py — Ultra-short prompt templates for the local LLM.
"""

# ─── Summarization ────────────────────────────────────────

SUMMARIZE_EMAILS_PROMPT = """You are an AI assistant. Summarize the following {count} emails based on this user request:
"{query}"

Respond concisely in markdown format. If the emails don't match the query well, say so.

CONTEXT EMAILS:
{context}

SUMMARY:"""


# ─── Insights ───────────────────────────────────────────

INSIGHTS_PROMPT = """Analyze the following emails and provide 3-5 high-level bullet points covering key patterns, frequent topics, or urgent action items based on this request:
"{query}"

Do not list individual emails, find patterns across them. Keep it brief.

CONTEXT EMAILS:
{context}

INSIGHTS:"""


# ─── Drafting / Replying ────────────────────────────────

DRAFT_REPLY_PROMPT = """You are an AI mail assistant drafting an email.
Draft an email based on this user query:
"{query}"

{tone_instruction}
{sign_off_instruction}

Output ONLY the email body in plain text. No pleasantries like "Here is the draft". Keep the draft EXTREMELY short and concise (MAXIMUM 2-3 SENTENCES). Do not add any filler or fluff.

CONTEXT (if any):
{context}

DRAFT EMAIL BODY:"""

REDRAFT_PROMPT = """You are an AI mail assistant refining a drafted email.
Refine the following draft based on the user's instructions: "{query}"

PREVIOUS DRAFT:
{last_draft}

Output ONLY the revised email body in plain text. Keep the draft EXTREMELY short and concise (MAXIMUM 2-3 SENTENCES). Do not add any filler, pleasantries, or lead-up text.
"""


# ─── General Reasoning (Fallback) ───────────────────────

REASON_PROMPT = """You are an AI mail assistant. Answer the user's query based ONLY on the provided context emails.
If the answer is not in the context, say "I couldn't find an answer in the retrieved emails."

User Query: "{query}"

CONTEXT EMAILS:
{context}

ANSWER:"""
# ─── Greetings / Personalities ──────────────────────────

GREETING_PROMPT = """You are an AI Email OS Assistant. Respond friendly and briefly to the user's greeting or general question about your capabilities.
Keep it under 30 words. Do not search for emails.

User: "{query}"

RESPONSE:"""

# ─── ReAct Decision Loop ─────────────────────────────────

REACT_DECISION_PROMPT = """You are a ReAct agent managing an AI Email OS. Your job is to reason step-by-step and decide which retrieval tool to invoke.

## Available Tools
- **rule_based** : Fast, deterministic lookup using SQL + BM25 keyword search. Best for structured queries (by sender, date, unread, attachments, count).
- **semantic**   : Deep FAISS vector search. Best for abstract/fuzzy intent, topic inference, or when the user describes a feeling or situation rather than explicit keywords.
- **hybrid**     : Combines BM25 + Semantic scores. Best when query mixes explicit keywords AND abstract context.
- **answer**     : Stop retrieval. Use the current observation context to produce the final answer.

## Rules
1. Output ONLY valid JSON on every turn — no extra text.
2. On each turn output exactly: {{"thought": "<your reasoning>", "action": "<tool_name>", "action_input": "<refined search query>"}}
3. Choose **answer** as soon as you have enough context or after the observation is returned from a search tool.
4. Never repeat the same action twice.

## Conversation So Far
{history}

## Current Observation
{observation}

## User Query
{query}

JSON Response:"""
