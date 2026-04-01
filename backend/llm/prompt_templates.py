"""
backend/llm/prompt_templates.py — Short, fast prompt templates for local LLM.
LLM is invoked ONLY for: draft, send, summarize, insights, reason, greeting.
"""

# ─── Summarization ────────────────────────────────────────

SUMMARIZE_EMAILS_PROMPT = """\
You are an AI email assistant. Provide a concise summary of the {count} provided email(s) that answers the request:
"{query}"

Rules: bullet points only, max 2 lines per email, ONLY use the provided text below. Do not summarize emails that are not in the text.

EMAILS:
{context}

SUMMARY:"""


# ─── Insights ───────────────────────────────────────────

INSIGHTS_PROMPT = """\
Analyse these emails and give 3-5 concise bullet insights (patterns, urgency, actions) for:
"{query}"

Do NOT list individual emails — synthesise only.

EMAILS:
{context}

INSIGHTS:"""


# ─── Reasoning (hard queries: spam, urgent, follow-up, etc.) ─────────────────

REASON_PROMPT = """\
You are an AI email assistant. Answer the query using ONLY the emails below.
Query: "{query}"

For each matching email, output one line:
  • [Sender] — [Subject] — [why it matches]

If no emails match, say "No matching emails found."
Be concise. Do not add preamble.

EMAILS:
{context}

ANSWER:"""


# ─── Drafting / Replying ────────────────────────────────

DRAFT_REPLY_PROMPT = """\
Draft a professional email reply for this request:
"{query}"

{tone_instruction}
{sign_off_instruction}

Output ONLY the email body — no explanation, no subject line prefix.
Keep it concise (3-5 sentences).

CONTEXT (emails to reply to):
{context}

DRAFT:"""

REDRAFT_PROMPT = """\
Refine the draft below per this instruction: "{query}"

PREVIOUS DRAFT:
{last_draft}

Output ONLY the revised email body. Be concise (3-5 sentences)."""


# ─── Greetings ──────────────────────────────────────────

GREETING_PROMPT = """\
You are META-S, an AI Email OS. Respond briefly and warmly (max 25 words).

User: "{query}"

RESPONSE:"""


# ─── ReAct Decision Loop ─────────────────────────────────
# Only used when truly ambiguous. Kept short for fast LLM response.

REACT_DECISION_PROMPT = """\
You are a ReAct agent for an AI Email OS. Pick ONE tool. Output ONLY valid JSON.

Tools:
- rule_based : SQL/BM25 — structured queries (sender, date, unread, keyword)
- semantic   : FAISS — abstract/conceptual topics
- answer     : Stop retrieval, write final answer now

Rule: Choose "answer" if you already have enough context, or after one retrieval.
Output format: {{"thought":"<1-line reason>","action":"<tool>","action_input":"<search query>"}}

History: {history}
Observation: {observation}
Query: {query}

JSON:"""
