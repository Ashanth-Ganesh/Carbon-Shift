"""Workspace accounts with salted password hashes and per-process throttling."""
import hashlib
import hmac
import json
import re
import secrets
from collections import OrderedDict
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from time import monotonic

from carbonshift.storage import Conflict, Storage, json_bytes

ACCOUNT_ROOT = "dashboard-data/accounts/"
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}", re.ASCII)
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
DUMMY_SALT = bytes(16)
DUMMY_HASH = bytes(32)
HASH_WORKERS = BoundedSemaphore(2)


@dataclass(frozen=True)
class Account:
    key: str
    username: str
    email: str


def identity(username: str, email: str) -> Account:
    """Normalize the two identifiers used at sign-in."""
    name, address = username.strip().lower(), email.strip().casefold()
    if not USERNAME.fullmatch(name):
        raise ValueError("Use 3–32 letters, numbers, periods, underscores, or hyphens for the username.")
    if len(address) > 254 or not EMAIL.fullmatch(address):
        raise ValueError("Enter a valid email address.")
    return Account(hashlib.sha256(name.encode()).hexdigest(), name, address)


def _hash(password: str, salt: bytes) -> bytes:
    with HASH_WORKERS:
        return hashlib.scrypt(
            password.encode(), salt=salt, n=2**15, r=8, p=3, dklen=32, maxmem=64 * 1024**2,
        )


def register(storage: Storage, username: str, email: str, password: str) -> Account:
    """Create an account once, storing only a salted hash of its password."""
    account = identity(username, email)
    if not 12 <= len(password) <= 128:
        raise ValueError("Use a password with 12–128 characters.")
    salt = secrets.token_bytes(16)
    record = {
        "username": account.username, "email": account.email, "salt": salt.hex(),
        "password_hash": _hash(password, salt).hex(),
    }
    try:
        storage.write(ACCOUNT_ROOT + account.key + ".json", json_bytes(record), expected=None)
    except Conflict as error:
        raise ValueError("This username is already registered.") from error
    return account


def authenticate(storage: Storage, username: str, email: str, password: str) -> Account | None:
    """Require all three credentials and keep failed sign-in responses uniform."""
    try:
        account = identity(username, email)
    except ValueError:
        return None
    if not 12 <= len(password) <= 128:
        return None
    payload, _ = storage.read(ACCOUNT_ROOT + account.key + ".json")
    record = json.loads(payload) if payload else None
    salt = bytes.fromhex(record["salt"]) if record else DUMMY_SALT
    expected = bytes.fromhex(record["password_hash"]) if record else DUMMY_HASH
    matches = hmac.compare_digest(_hash(password, salt), expected)
    if matches and record and account.email == record["email"]:
        return account
    return None


class AttemptLimit:
    """Bound credential attempts per username and browser session on this worker."""

    def __init__(self):
        self._entries: OrderedDict[str, tuple[float, int]] = OrderedDict()
        self._lock = Lock()

    def allow(self, *keys: str) -> bool:
        now = monotonic()
        with self._lock:
            counts = {}
            for key in keys:
                until, count = self._entries.get(key, (now + 60, 0))
                counts[key] = (now + 60, 0) if until <= now else (until, count)
            if any(count >= 5 for _, count in counts.values()):
                return False
            for key, (until, count) in counts.items():
                self._entries[key] = (until, count + 1)
                self._entries.move_to_end(key)
            while len(self._entries) > 4096:
                self._entries.popitem(last=False)
            return True
