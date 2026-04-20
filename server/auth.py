"""
auth.py — User Authentication
==============================
Stores users in a local JSON file (users.json).
Passwords are hashed with bcrypt (cost factor 12).
A threading.Lock guards all file I/O to prevent race conditions.
"""

import json
import os
import threading
import bcrypt

USER_DB = os.path.join(os.path.dirname(__file__), "users.json")
_lock   = threading.Lock()          # protects the user database file


# ── Internal helpers ──────────────────────────────────────────────────────────

def _load() -> dict:
    """Load user database from disk.  Returns {} if file missing."""
    if not os.path.exists(USER_DB):
        return {}
    with open(USER_DB, "r") as fh:
        return json.load(fh)


def _save(users: dict) -> None:
    """Persist user database atomically via a temp-file rename."""
    tmp = USER_DB + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(users, fh, indent=2)
    os.replace(tmp, USER_DB)        # atomic on POSIX / best-effort on Windows


# ── Public API ────────────────────────────────────────────────────────────────

def register(username: str, password: str) -> tuple[bool, str]:
    """
    Register a new user.
    Returns (True, success_msg) or (False, error_msg).
    """
    if not username or not password:
        return False, "Username and password cannot be empty"
    if len(username) < 3:
        return False, "Username must be at least 3 characters"
    if len(password) < 4:
        return False, "Password must be at least 4 characters"

    with _lock:
        users = _load()
        if username in users:
            return False, "Username already taken"
        hashed = bcrypt.hashpw(password.encode("utf-8"),
                               bcrypt.gensalt(rounds=12))
        users[username] = {"password": hashed.decode("utf-8")}
        _save(users)

    return True, f"User '{username}' registered successfully"


def login(username: str, password: str) -> tuple[bool, str]:
    """
    Verify credentials.
    Returns (True, success_msg) or (False, error_msg).
    """
    with _lock:
        users = _load()

    if username not in users:
        return False, "Invalid username or password"

    stored_hash = users[username]["password"].encode("utf-8")
    if bcrypt.checkpw(password.encode("utf-8"), stored_hash):
        return True, "Login successful"

    return False, "Invalid username or password"
