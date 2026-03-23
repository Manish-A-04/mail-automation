"""
backend/intent/compiler.py — Rule+Regex based Intent Extractor (No LLM).
Extracts action, sender, date filters, ordinals, and explicit topics.
"""
from __future__ import annotations
import re
from dataclasses import dataclass
from typing import Optional, List, Literal

from backend.intent.temporal import resolve_date


@dataclass
class IntentResult:
    action: Literal["fetch", "summarize", "draft", "send", "insights", "thread", "greeting"]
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
    raw_query: str = ""


class IntentCompiler:
    """Deterministic natural language to intent parser."""

    # Action keywords
    SUMMARIZE_KW = re.compile(r"\b(summarize|summary|tldr|brief|extract)\b", re.I)
    DRAFT_KW = re.compile(r"\b(draft|reply|write|respond)\b", re.I)
    SEND_KW = re.compile(r"\b(send|forward|dispatch)\b|\b(email|mail)\s+(it\s+)?to\b", re.I)
    INSIGHTS_KW = re.compile(r"\b(insights|analytics|stats|patterns)\b", re.I)
    THREAD_KW = re.compile(r"\b(thread|conversation)\b", re.I)

    # State filters
    UNREAD_KW = re.compile(r"\b(unread|new|haven['’]?t read|unseen|pending)\b", re.I)
    ATTACHMENT_KW = re.compile(r"\b(attachment|attachments|attached|file|files|document|documents)\b", re.I)
    PRIORITY_KW = re.compile(r"\b(important|urgent|critical|priority)\b", re.I)

    GREETING_KW = re.compile(r"^(hi|hello|hey|greetings|who are you|what can you do)[\s?!.]*$", re.I)

    # Entity extractors
    SENDER_REGEX = re.compile(r"\bfrom\s+([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}|[a-zA-Z0-9_]+(?:\s+[a-zA-Z0-9_]+){0,2})", re.I)
    RECIPIENT_REGEX = re.compile(r"\bto\s+([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}|\w+)", re.I)
    
    # Ordinals
    LAST_K_REGEX = re.compile(r"\blast\s+(\d+)\b", re.I)
    EXCEPT_LAST_REGEX = re.compile(r"\b(apart from|except)\s+(the\s+)?last(\s+one|\s+mail|\s+(\d+))?\b", re.I)

    # Topics (very basic noun phrase after 'about')
    TOPIC_REGEX = re.compile(r"\b(?:about|regarding|on|concerning|with|mentioning)\s+([a-zA-Z0-9_ ]+?)(?=\s+(from|today|yesterday|last|received)|$)", re.I)

    # Common temporal keywords (to extract before dateparser)
    TEMPORAL_KW = re.compile(r"\b(today|yesterday|last week|last month|(\d+)\s+days\s+(ago|back)|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|\b(?:20\d{2})\b)\b", re.I)

    @classmethod
    def compile(cls, query: str) -> IntentResult:
        normalized = query.lower().strip()
        result = IntentResult(action="fetch", raw_query=query)

        # 0. Greeting detection (Check first for exact match or very short)
        if cls.GREETING_KW.match(normalized) or normalized in ["hi", "hello", "hey"]:
            result.action = "greeting"
            return result

        # 1. Action intent
        if cls.SEND_KW.search(normalized):
            result.action = "send"
        elif cls.DRAFT_KW.search(normalized):
            result.action = "draft"
        elif cls.SUMMARIZE_KW.search(normalized):
            result.action = "summarize"
        elif cls.INSIGHTS_KW.search(normalized):
            result.action = "insights"
            
        if cls.THREAD_KW.search(normalized):
            result.action = "thread" if result.action == "fetch" else result.action
            result.is_thread_search = True

        # 2. Sender and Recipient
        sender_match = cls.SENDER_REGEX.search(normalized)
        if sender_match:
            snd = sender_match.group(1).strip()
            ignore_senders = ["email", "mail", "message", "today", "yesterday", "last"]
            is_date = any(snd.startswith(m) for m in ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec", "this", "last", "10", "20", "1", "2"])
            if snd not in ignore_senders and not is_date:
                result.sender = snd
            
        recipient_match = cls.RECIPIENT_REGEX.search(normalized)
        if recipient_match:
            recip = recipient_match.group(1).strip()
            if recip.lower() not in ["the", "a", "an", "my", "mail", "email"]:
                result.recipient = recip

        # 3. Temporal
        time_match = cls.TEMPORAL_KW.search(normalized)
        if time_match:
            result.date_filter = time_match.group(1).strip()

        # Exception handling (e.g. "apart from the last mail")
        except_match = cls.EXCEPT_LAST_REGEX.search(normalized)
        if except_match:
            # group 4 contains the digit if "except last N", otherwise it's just 1
            n_str = except_match.group(4)
            result.exclude_last_n = int(n_str) if n_str else 1
            # remove exception clause so it doesn't accidentally trigger the ordinal_k matching below
            normalized = normalized[:except_match.start()] + normalized[except_match.end():]

        # 4. Ordinals
        k_match = cls.LAST_K_REGEX.search(normalized)
        if k_match:
            result.ordinal_k = int(k_match.group(1))
        else:
            last_one_match = re.search(r"\b(last|latest)\s+(mail|email|message|one)\b", normalized, re.I)
            if last_one_match:
                result.ordinal_k = 1

        # Default k to something reasonable if "last X" wasn't specified but exception was
        if not result.ordinal_k and result.action == "fetch" and result.exclude_last_n:
            result.ordinal_k = 10  

        # 5. Topic extraction
        topic_match = cls.TOPIC_REGEX.search(normalized)
        if topic_match:
            result.topic = topic_match.group(1).strip()

        # 6. Filters
        if cls.UNREAD_KW.search(normalized):
            result.is_unread = True
        if cls.PRIORITY_KW.search(normalized):
            result.is_priority = True
        if cls.ATTACHMENT_KW.search(normalized):
            result.has_attachments = True

        # Clean sender if it accidentally grabbed time keywords
        if isinstance(result.sender, str) and time_match:
            tm_str = time_match.group(1)
            if tm_str and isinstance(tm_str, str) and tm_str in result.sender:
                result.sender = result.sender.replace(tm_str, "").strip()

        # Clean topic if it accidentally grabbed time keywords
        if isinstance(result.topic, str) and time_match:
            tm_str = time_match.group(1)
            if tm_str and isinstance(tm_str, str) and tm_str in result.topic:
                result.topic = result.topic.replace(tm_str, "").strip()
                
        if result.topic and result.sender and result.topic == result.sender:
             result.topic = None
            
        return result
