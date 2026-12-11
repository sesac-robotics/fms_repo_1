"""Accounts and sessions in memory, for simulation without a database and tests."""

from __future__ import annotations

import itertools
import threading
from dataclasses import replace
from datetime import datetime

from amo_main_control.application.auth import Account, hash_password


class MemoryAccounts:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self._ids = itertools.count(1)
        self.accounts: dict[int, Account] = {}
        # session id -> (account id, expires at, revoked at)
        self.sessions: dict[str, tuple[int, datetime, datetime | None]] = {}

    def add(
        self,
        email: str,
        name: str,
        role: str,
        password: str,
        status: str = 'ACTIVE',
        *,
        profile_user_id: int | None = None,
    ) -> Account:
        """Add a synthetic identity and optionally link its passenger trip history."""
        with self.lock:
            account = Account(
                next(self._ids),
                email.lower(),
                name,
                role,
                status,
                hash_password(password),
                profile_user_id,
            )
            self.accounts[account.id] = account
            return account

    def passenger_name(self, user_id: int) -> str | None:
        """Look up a simulated passenger by profile ID, never by account ID."""
        with self.lock:
            for account in self.accounts.values():
                if account.role == 'PASSENGER' and account.profile_user_id == user_id:
                    return account.name
        return None

    def set_status(self, account_id: int, status: str) -> None:
        with self.lock:
            old = self.accounts[account_id]
            self.accounts[account_id] = replace(old, status=status)

    def find_by_email(self, email: str) -> Account | None:
        with self.lock:
            return next((a for a in self.accounts.values() if a.email == email), None)

    def open_session(
        self, session_id: str, account_id: int, expires_at: datetime
    ) -> None:
        with self.lock:
            self.sessions[session_id] = (account_id, expires_at, None)

    def session_account(self, session_id: str, now: datetime) -> Account | None:
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None:
                return None
            account_id, expires_at, revoked_at = session
            if revoked_at is not None or expires_at <= now:
                return None
            return self.accounts.get(account_id)

    def revoke(self, session_id: str, now: datetime) -> None:
        with self.lock:
            session = self.sessions.get(session_id)
            if session is not None and session[2] is None:
                self.sessions[session_id] = (session[0], session[1], now)
