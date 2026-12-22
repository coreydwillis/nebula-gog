"""Serialize short account-store updates across bridge processes and UI threads."""
from __future__ import annotations

import os
import threading
from functools import wraps

from .config import config_dir

_THREAD_LOCK = threading.RLock()


def serialized_account_update(function):
    @wraps(function)
    def locked(*args, **kwargs):
        with _THREAD_LOCK:
            path = config_dir() / "accounts.lock"
            descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
            with os.fdopen(descriptor, "r+b") as handle:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    return function(*args, **kwargs)
                finally:
                    if os.name == "nt":
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return locked
