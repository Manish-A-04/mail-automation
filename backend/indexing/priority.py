"""
backend/indexing/priority.py — Rule-based priority scoring system.
Scores emails based on sender, subject, and body content to determine priority levels matching user intent queries like "important emails" or "urgent emails".
"""

import re

def calculate_priority(email_dict: dict) -> int:
    """
    Calculates a priority score from 0 (lowest) to 5 (highest) based on simple rules.
    """
    score = 0
    sender = email_dict.get("sender", "").lower()
    subject = email_dict.get("subject", "").lower()
    body = email_dict.get("body", "").lower()

    # 1. High Priority Senders (Boss, HR, Recruiter, alerts, security)
    if any(keyword in sender for keyword in ["boss", "hr", "manager", "ceo", "director", "security", "alert", "recruiter", "urgent"]):
        score += 2
        
    # Standard Priority Senders (Github, team, admin)
    elif any(keyword in sender for keyword in ["github.com", "admin", "team"]):
        score += 1

    # Low Priority Senders (noreply, info, marketing, newsletter)
    elif any(keyword in sender for keyword in ["noreply", "no-reply", "info", "marketing", "newsletter", "offers"]):
        score -= 1 # Might end up below 0 temporarily

    # SCAM / SPAM rule -> kill score
    if any(keyword in subject for keyword in ["lottery", "winner", "viagra", "prince", "crypto", "bitcoin", "claim your prize", "suspended"]):
        return 0

    # 2. Subject Keywords
    urgent_keywords = ["urgent", "action required", "important", "critical", "deadline", "asap", "immediate"]
    if any(keyword in subject for keyword in urgent_keywords):
        score += 3
        
    medium_keywords = ["request", "update", "review", "meeting", "invoice", "payment", "issue", "bug", "alert"]
    if any(keyword in subject for keyword in medium_keywords):
        score += 1

    # Low Priority Subjects
    if any(keyword in subject for keyword in ["newsletter", "digest", "daily", "weekly", "promo", "discount"]):
        score -= 2

    # 3. Body Keywords (A bit riskier, so lower weight)
    if any(keyword in body for keyword in ["attention required", "please complete", "urgent", "needs your review"]):
        score += 1

    # Clamp the score between 0 and 5
    return max(0, min(5, score))
