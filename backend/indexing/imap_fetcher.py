"""
backend/indexing/imap_fetcher.py — IMAP fetcher with initial-K and incremental-UID modes.
Uses standard library imaplib (no extra dependencies).
"""
from __future__ import annotations
import imaplib
import logging
import socket
from typing import List, Optional, Callable

from backend.indexing.email_parser import parse_raw_email

logger = logging.getLogger(__name__)


class IMAPFetcher:
    def __init__(self, host: str, port: int, email_addr: str, password: str):
        self.host = host
        self.port = port
        self.email_addr = email_addr
        self.password = password
        self._conn: Optional[imaplib.IMAP4_SSL] = None

    # ─── Connection lifecycle ───────────────────────────────

    def connect(self) -> None:
        try:
            self._conn = imaplib.IMAP4_SSL(self.host, self.port)
            self._conn.login(self.email_addr, self.password)
            logger.info("IMAP connected to %s as %s", self.host, self.email_addr)
        except (imaplib.IMAP4.error, socket.error) as e:
            self._conn = None
            raise ConnectionError(f"IMAP connection failed: {e}") from e

    def disconnect(self) -> None:
        if self._conn:
            try:
                self._conn.logout()
            except Exception:
                pass
            self._conn = None

    def test_connection(self) -> bool:
        """Validates credentials without side effects."""
        try:
            self.connect()
            self.disconnect()
            return True
        except ConnectionError:
            return False

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *_):
        self.disconnect()

    # ─── Internal helpers ───────────────────────────────────

    def _select_inbox(self) -> int:
        """Select INBOX and return total message count."""
        status, data = self._conn.select("INBOX")
        if status != "OK":
            raise RuntimeError(f"Cannot select INBOX: {data}")
        return int(data[0])

    def _fetch_raw(self, uid: str) -> Optional[bytes]:
        status, data = self._conn.uid("fetch", uid, "(RFC822)")  # type: ignore[arg-type]
        if status != "OK" or not data or data[0] is None:
            return None
        # data[0] is a tuple: (header_bytes, body_bytes)
        item = data[0]
        if isinstance(item, tuple) and len(item) >= 2:
            return item[1]
        return None

    def _search_uids(self, criteria: str = "ALL") -> List[int]:
        status, data = self._conn.uid("search", None, criteria)  # type: ignore[arg-type]
        if status != "OK" or not data or not data[0]:
            return []
        return [int(u) for u in data[0].decode().split() if u.strip()]

    # ─── Public fetch methods ───────────────────────────────

    def initial_fetch(
        self,
        k: int = 100,
        progress_cb: Optional[Callable[[int, int], None]] = None,
    ) -> List[dict]:
        """
        Fetch the K most recent emails from INBOX.
        Returns list of parsed email dicts; also returns max UID found.
        """
        self._select_inbox()
        all_uids = self._search_uids("ALL")

        # Take last k UIDs (most recent)
        target_uids = all_uids[-k:] if len(all_uids) > k else all_uids
        target_uids = list(reversed(target_uids))  # newest first

        results = []
        total = len(target_uids)
        logger.info("Fetching %d emails (initial fetch k=%d)", total, k)

        for idx, uid in enumerate(target_uids):
            raw = self._fetch_raw(str(uid))
            if raw is None:
                continue
            parsed = parse_raw_email(raw, uid=uid)
            if parsed:
                results.append(parsed)
            if progress_cb:
                progress_cb(idx + 1, total)

        logger.info("Fetched %d emails", len(results))
        return results

    def incremental_fetch(
        self,
        since_uid: int,
        progress_cb: Optional[Callable[[int, int], None]] = None,
    ) -> List[dict]:
        """
        Fetch only emails with UID > since_uid.
        Returns list of parsed email dicts.
        """
        self._select_inbox()
        # IMAP UID SEARCH UID <since+1>:*
        since_next = since_uid + 1
        all_uids = self._search_uids(f"UID {since_next}:*")

        # Filter: IMAP may return UIDs <= since_uid when range is empty
        new_uids = [u for u in all_uids if u > since_uid]
        total = len(new_uids)

        if total == 0:
            logger.info("No new emails since UID %d", since_uid)
            return []

        logger.info("Found %d new emails since UID %d", total, since_uid)
        results = []
        for idx, uid in enumerate(new_uids):
            raw = self._fetch_raw(str(uid))
            if raw is None:
                continue
            parsed = parse_raw_email(raw, uid=uid)
            if parsed:
                results.append(parsed)
            if progress_cb:
                progress_cb(idx + 1, total)

        return results
