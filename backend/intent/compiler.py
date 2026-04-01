"""
backend/intent/compiler.py — Rule+Regex based Intent Extractor (No LLM).
Extracts action, sender, date filters, ordinals, and explicit topics.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Optional, List, Literal

from backend.intent.temporal import resolve_date


@dataclass
class IntentResult:
    action: Literal["fetch", "summarize", "draft", "send", "insights", "thread", "greeting", "reason"]
    sender: Optional[str] = None
    recipient: Optional[str] = None      # The person we want to send/draft to
    date_filter: Optional[str] = None    # The raw string like 'today'
    ordinal_k: Optional[int] = None      # e.g., 'last 5' -> 5
    exclude_last_n: Optional[int] = None # e.g., 'apart from the last mail' -> 1
    topic: Optional[str] = None          # 'about meeting' -> 'meeting'
    is_thread_search: bool = False
    is_unread: Optional[bool] = None
    has_attachments: Optional[bool] = None
    is_priority: Optional[bool] = None
    is_compound: bool = False            # True when query has two distinct action steps
    raw_query: str = ""


# --- Stopwords to ignore when extracting senders/topics ---
_STOPWORDS = {
    "email", "mail", "message", "messages", "mails", "emails",
    "today", "yesterday", "last", "me", "you", "my", "the", "a",
    "an", "is", "are", "was", "were", "this", "that", "these",
    "those", "from", "to", "by", "on", "in", "at", "it", "its",
    "there", "their", "they", "them", "some", "any", "all",
    "recent", "latest", "old", "new", "morning", "evening", "week",
    "month", "year", "hour", "hours",
}


class IntentCompiler:
    """Deterministic natural language to intent parser."""

    # ── Action keywords ────────────────────────────────────────────────────────
    FETCH_KW = re.compile(
        r"\b(show|fetch|get|open|display|list|read|retrieve|check|find|pull|load|"
        r"bring|view|look|see|give me|what(?:'s| is| are| were| was| did)|"
        r"any mail|any email|inbox)\b",
        re.I,
    )
    SUMMARIZE_KW = re.compile(
        r"\b(summarize|summary|tldr|brief|extract|recap|overview|outline|"
        r"give.*summar|brief me|highlights?|explain)\b",
        re.I,
    )
    DRAFT_KW = re.compile(
        r"\b(draft|reply|write|respond|compose|prepare|craft|pen|frame|"
        r"respond to|write(?:\s+a)?\s+(?:reply|response|email|mail))\b",
        re.I,
    )
    # Only match ACTIVE send intents — not passive 'send me something'
    SEND_KW = re.compile(
        r"\b(send|forward|dispatch)\s+(?!me\b|us\b|him\b|her\b|them\b)|"
        r"\b(email|mail)\s+(it\s+)?to\b",
        re.I,
    )
    INSIGHTS_KW = re.compile(
        r"\b(insights?|analytics?|stats?|patterns?|analysis|analyse|analyze)\b",
        re.I,
    )
    THREAD_KW = re.compile(r"\b(thread|conversation)\b", re.I)

    # Hard-reasoning queries: need LLM reasoning over email set
    REASON_KW = re.compile(
        r"\b(follow.?up|follow up|reminder|reminders?|"
        r"spam|scam|junk|promotional|opportunit|"
        r"require.{0,10}response|require.{0,10}action|need.{0,10}respond|"
        r"deadline.{0,15}mention|look like|seem like|appear to be|did anyone|"
        r"did i receive|did i recieve|have i received|have i recieve|have i|do i have|"
        r"which (mails?|emails?) (need|require|look|seem|are|have|mention|discuss)|"
        r"identify (mails?|emails?)|what important|what did i miss|what.*miss|"
        r"mails? that (need|require|have|look|seem|are)|"
        r"emails? that (need|require|have|look|seem|are)|"
        r"mails? requiring|emails? requiring|"
        r"where deadline|where (deadlines?|meetings?|reminders?) are)\b",
        re.I,
    )

    # State filters
    UNREAD_KW = re.compile(r"\b(unread|new|haven[''t]?t?|haven't read|unseen|pending)\b", re.I)
    ATTACHMENT_KW = re.compile(r"\b(attachment|attachments|attached|file|files|document|documents)\b", re.I)
    PRIORITY_KW = re.compile(r"\b(important|urgent|critical|priority|high.priority)\b", re.I)
    SPAM_KW = re.compile(r"\b(spam|scam|junk|promotional|advertisement|promo)\b", re.I)

    GREETING_KW = re.compile(r"^(hi|hello|hey|greetings|who are you|what can you do)[\s?!.]*$", re.I)

    # Compound intent: two distinct action verbs joined by "and"/"then"/"and then"
    COMPOUND_KW = re.compile(
        r"\b(summarize|fetch|find|show|get|search|retrieve|identify|look for|pull|open)\b"
        r".{0,60}"
        r"\b(draft|write|reply|respond|compose|send|summarize|confirm|prepare|craft)\b",
        re.I | re.DOTALL,
    )

    # Sender extraction — also captures 'sent by X', 'by X' patterns
    SENDER_REGEX = re.compile(
        r"\b(?:from|by|sent by)\s+"
        r"([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
        r"|[a-zA-Z][a-zA-Z0-9_]*(?:\s+[a-zA-Z][a-zA-Z0-9_]*){0,2})",
        re.I,
    )
    RECIPIENT_REGEX = re.compile(
        r"\bto\s+([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}|\w+)",
        re.I,
    )

    # Ordinals
    LAST_K_REGEX = re.compile(r"\blast\s+(\d+)\b", re.I)
    EXCEPT_LAST_REGEX = re.compile(
        r"\b(apart from|except)\s+(the\s+)?last(\s+one|\s+mail|(\s+\d+))?\.?\b",
        re.I,
    )
    PREV_EMAIL_REGEX = re.compile(
        r"\b(previous|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+(email|mail|message|one)\b",
        re.I,
    )
    ORDINAL_MAP = {
        "previous": 2, "second": 2, "2nd": 2,
        "third": 3, "3rd": 3,
        "fourth": 4, "4th": 4,
        "fifth": 5, "5th": 5,
    }

    # Topics — noun phrase after topic-trigger prepositions
    TOPIC_REGEX = re.compile(
        r"\b(?:about|regarding|reagrding|on|concerning|mentioning|related to|containing|"
        r"discussing|with subject|subject(?:ed)? to)\s+"
        r"([a-zA-Z][a-zA-Z0-9 ]{1,40}?)"
        r"(?=\s*(?:\bfrom\b|\btoday\b|\byesterday\b|\blast\b|\bthis\b|\breceived\b|\bsent\b|\bin\b|\bat\b|\bby\b|$|\?))",
        re.I,
    )
    # Prefix pattern: "find interview emails", "show ML emails"
    # Deliberately exclude pure ordinal/filler words from being captured as topic
    _ORDINAL_PREFIX = re.compile(
        r"^(?:latest?|newest?|last|previous|recent|older?|all|unread|"
        r"my|the|\d+|first|second|third)$",
        re.I,
    )
    TOPIC_PREFIX_REGEX = re.compile(
        r"^(?:find|show|get|list|fetch|search|summarize|look for|identify|display|open)\s+"
        r"(?:(?:my|all|the|recent|latest|unread|important|any)\s+)*"
        r"([a-zA-Z][a-zA-Z0-9 ]{2,30}?)\s+"
        r"(?:email|mail|message|mails|emails|messages)\b",
        re.I,
    )

    # Temporal keywords — extended
    TEMPORAL_KW = re.compile(
        r"\b("
        r"today|yesterday|this morning|this evening|tonight"
        r"|this week|this month|this year"
        r"|last week|last month|last year"
        r"|(\d+)\s+days?\s+(ago|back)"
        r"|(\d+)\s+hours?\s+ago"
        r"|in the last (\d+)\s+hours?"
        r"|this hour|last hour"
        r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?"
        r"|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
        r"|\b(?:20\d{2})\b"
        r")\b",
        re.I,
    )

    @classmethod
    def compile(cls, query: str) -> IntentResult:
        normalized = query.lower().strip()
        result = IntentResult(action="fetch", raw_query=query)

        # 0. Greeting detection
        if cls.GREETING_KW.match(normalized) or normalized in {"hi", "hello", "hey"}:
            result.action = "greeting"
            return result

        # 1. Compound intent detection (before action so primary action parsed correctly)
        if cls.COMPOUND_KW.search(normalized):
            result.is_compound = True

        # 2. Action priority: send > draft > summarize > reason > insights > thread > fetch
        if cls.SEND_KW.search(normalized):
            result.action = "send"
        elif cls.DRAFT_KW.search(normalized):
            result.action = "draft"
        elif cls.SUMMARIZE_KW.search(normalized):
            result.action = "summarize"
        elif cls.REASON_KW.search(normalized):
            result.action = "reason"
        elif cls.INSIGHTS_KW.search(normalized):
            result.action = "insights"

        if cls.THREAD_KW.search(normalized):
            if result.action == "fetch":
                result.action = "thread"
            result.is_thread_search = True

        # 3. Temporal extraction (do this early so sender/topic don't absorb it)
        time_match = cls.TEMPORAL_KW.search(normalized)
        if time_match:
            result.date_filter = time_match.group(1).strip()

        # 4. Sender extraction
        sender_match = cls.SENDER_REGEX.search(normalized)
        if sender_match:
            snd = sender_match.group(1).strip()
            # Reject if it's purely numeric
            temporal_str = result.date_filter or ""
            if not snd[0].isdigit():
                if temporal_str and temporal_str.lower() in snd.lower():
                    # Strip out temporal words so we keep the actual sender
                    snd = snd.lower().replace(temporal_str.lower(), "").strip()
                if len(snd) >= 2 and snd.lower() not in _STOPWORDS:
                    result.sender = snd

        # 5. Recipient extraction
        recipient_match = cls.RECIPIENT_REGEX.search(normalized)
        if recipient_match:
            recip = recipient_match.group(1).strip()
            temporal_str = result.date_filter or ""
            if not recip[0].isdigit():
                if temporal_str and temporal_str.lower() in recip.lower():
                    recip = recip.lower().replace(temporal_str.lower(), "").strip()
                if len(recip) >= 2 and recip.lower() not in _STOPWORDS:
                    result.recipient = recip

        # 6. Exception handling (e.g. "apart from the last mail")
        except_match = cls.EXCEPT_LAST_REGEX.search(normalized)
        if except_match:
            n_str = except_match.group(4)
            result.exclude_last_n = int(n_str.strip()) if n_str else 1
            normalized = normalized[: except_match.start()] + normalized[except_match.end():]

        # 7. Ordinals — "last N"
        k_match = cls.LAST_K_REGEX.search(normalized)
        if k_match:
            result.ordinal_k = int(k_match.group(1))
        else:
            last_one_match = re.search(
                r"\b(last|latest|newest|most recent)\s+(mail|email|message|one)?\b",
                normalized, re.I,
            )
            if last_one_match:
                result.ordinal_k = 1
            else:
                prev_match = cls.PREV_EMAIL_REGEX.search(normalized)
                if prev_match:
                    key = prev_match.group(1).lower()
                    result.ordinal_k = cls.ORDINAL_MAP.get(key, 2)

        # Default k for exclude-last queries
        if not result.ordinal_k and result.action == "fetch" and result.exclude_last_n:
            result.ordinal_k = 10

        # 8. Topic extraction (two strategies)
        topic_match = cls.TOPIC_REGEX.search(normalized)
        if topic_match:
            raw_topic = topic_match.group(1).strip()
            # Reject if same as temporal
            df_str = result.date_filter or ""
            if df_str and df_str.lower() in raw_topic.lower():
                raw_topic = raw_topic.lower().replace(df_str.lower(), "").strip()
            if raw_topic and raw_topic.lower() not in _STOPWORDS:
                result.topic = raw_topic

        if not result.topic:
            # Try prefix pattern: "find interview emails", "show ML emails"
            prefix_match = cls.TOPIC_PREFIX_REGEX.match(normalized)
            if prefix_match:
                candidate = prefix_match.group(1).strip()
                # Reject pure ordinal/filler words, date words, stopwords
                is_ordinal = cls._ORDINAL_PREFIX.match(candidate)
                if (
                    not is_ordinal
                    and candidate.lower() not in _STOPWORDS
                    and len(candidate) >= 3
                ):
                    result.topic = candidate

        # 9. State filters
        if cls.UNREAD_KW.search(normalized):
            result.is_unread = True
        # 9. Priority ("important", "urgent")
        if cls.PRIORITY_KW.search(normalized):
            result.is_priority = True
        if cls.ATTACHMENT_KW.search(normalized):
            result.has_attachments = True
        if cls.SPAM_KW.search(normalized) and not result.topic:
            result.topic = "spam promotional junk"

        # 10. Clean up: if topic accidentally captured temporal keyword, strip it
        if isinstance(result.topic, str) and time_match:
            tm_str = time_match.group(1) or ""
            if tm_str and tm_str.lower() in result.topic.lower():
                cleaned = result.topic.lower().replace(tm_str.lower(), "").strip()
                result.topic = cleaned if len(cleaned) >= 3 and cleaned not in _STOPWORDS else None

        # 11. Dedup: if topic == sender, drop topic
        if result.topic and result.sender and result.topic.lower() == result.sender.lower():
            result.topic = None

        return result
