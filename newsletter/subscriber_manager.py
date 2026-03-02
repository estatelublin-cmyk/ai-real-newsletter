"""
subscriber_manager.py — Supabase subscriber access for 3AI Real.

Uses the Supabase REST API directly via requests (no supabase-py SDK needed).
The SERVICE ROLE key bypasses RLS and allows SELECT on the subscribers table.
The ANON key (in docs/index.html only) allows INSERT only.
"""

import logging
import os

import requests

logger = logging.getLogger(__name__)


def _headers() -> dict:
    service_key = os.environ["SUPABASE_SERVICE_KEY"]
    return {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def _base_url() -> str:
    return os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/subscribers"


def get_active_subscribers() -> list[dict]:
    """
    Return all confirmed subscribers as a list of dicts:
    [{"email": "...", "unsubscribe_token": "..."}, ...]
    """
    resp = requests.get(
        _base_url(),
        headers=_headers(),
        params={
            "select": "email,unsubscribe_token",
            "confirmed": "eq.true",
        },
        timeout=15,
    )
    resp.raise_for_status()
    subscribers = resp.json()
    logger.info(f"Active subscribers: {len(subscribers)}")
    return subscribers


def get_subscriber_count() -> int:
    """Return count of confirmed subscribers."""
    return len(get_active_subscribers())


def add_subscriber(email: str) -> dict:
    """
    Insert a new subscriber. Returns the inserted row.
    Raises requests.HTTPError on duplicate (409) or other errors.
    """
    resp = requests.post(
        _base_url(),
        headers=_headers(),
        json={"email": email, "confirmed": True},
        timeout=15,
    )
    resp.raise_for_status()
    logger.info(f"Added subscriber: {email}")
    rows = resp.json()
    return rows[0] if rows else {}


def unsubscribe_by_token(token: str) -> bool:
    """
    Set confirmed=False for the subscriber matching the given unsubscribe_token.
    Returns True if updated, False if token not found.
    """
    resp = requests.patch(
        _base_url(),
        headers={**_headers(), "Prefer": "return=representation"},
        params={"unsubscribe_token": f"eq.{token}"},
        json={"confirmed": False},
        timeout=15,
    )
    resp.raise_for_status()
    updated = len(resp.json() or []) > 0
    if updated:
        logger.info(f"Unsubscribed token: {token[:8]}...")
    else:
        logger.warning(f"Unsubscribe token not found: {token[:8]}...")
    return updated
