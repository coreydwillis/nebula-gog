"""Short-lived account-scoped UI results; late responses cannot refill another session."""
from __future__ import annotations

import time
from typing import Any, Callable

from .gog_auth import load_tokens


def active_account_id() -> str:
    tokens = load_tokens()
    if tokens is None:
        return "signed-out"
    if tokens.user_id:
        return f"id:{tokens.user_id}"
    return f"name:{tokens.username}" if tokens.username else "unidentified"


class AccountCache:
    def __init__(self, *, ttl: float = 300, owner: Callable[[], str] = active_account_id):
        self._owner = owner
        self._ttl = ttl
        self._entries: dict[tuple[str, str, int], tuple[float, Any]] = {}

    def get(self, kind: str, product_id: int) -> tuple[bool, Any]:
        owner = self._owner()
        if owner == "unidentified":
            return False, None
        hit = self._entries.get((owner, kind, product_id))
        if hit and time.monotonic() - hit[0] < self._ttl:
            return True, hit[1]
        return False, None

    def set(self, kind: str, product_id: int, value: Any, *, owner: str) -> bool:
        if owner == "unidentified" or owner != self._owner():
            return False
        self._entries[(owner, kind, product_id)] = time.monotonic(), value
        return True

    def forget(self, kind: str, product_id: int) -> None:
        self._entries.pop((self._owner(), kind, product_id), None)
