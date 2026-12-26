"""Tiny local database: each user's language and which orders we are watching for changes."""
from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from dataclasses import dataclass


@dataclass(frozen=True)
class Watched:
    order_number: str
    chat_id: int
    last_state: str


class Store:
    def __init__(self, path: str):
        self._path = path
        self._exec(
            "CREATE TABLE IF NOT EXISTS users (chat_id INTEGER PRIMARY KEY, lang TEXT NOT NULL)"
        )
        self._exec("CREATE TABLE IF NOT EXISTS seen_keys (key TEXT PRIMARY KEY)")
        self._exec(
            "CREATE TABLE IF NOT EXISTS pending_referrals ("
            "chat_id INTEGER PRIMARY KEY, referral_code TEXT NOT NULL)"
        )
        self._exec(
            "CREATE TABLE IF NOT EXISTS watched ("
            "order_number TEXT PRIMARY KEY, chat_id INTEGER NOT NULL, last_state TEXT NOT NULL)"
        )
        self._exec(
            "CREATE TABLE IF NOT EXISTS membership_verified ("
            "chat_id INTEGER PRIMARY KEY, verified_at REAL NOT NULL)"
        )

    def _exec(self, sql: str, params: tuple = ()) -> list[tuple]:
        with closing(sqlite3.connect(self._path)) as conn:
            rows = conn.execute(sql, params).fetchall()
            conn.commit()
            return rows

    async def _run(self, sql: str, params: tuple = ()) -> list[tuple]:
        return await asyncio.to_thread(self._exec, sql, params)

    async def get_lang(self, chat_id: int) -> str | None:
        rows = await self._run("SELECT lang FROM users WHERE chat_id = ?", (chat_id,))
        return rows[0][0] if rows else None

    async def set_lang(self, chat_id: int, lang: str) -> None:
        await self._run(
            "INSERT INTO users (chat_id, lang) VALUES (?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET lang = excluded.lang",
            (chat_id, lang),
        )

    async def watch(self, order_number: str, chat_id: int, state: str) -> None:
        await self._run(
            "INSERT INTO watched (order_number, chat_id, last_state) VALUES (?, ?, ?) "
            "ON CONFLICT(order_number) DO UPDATE SET last_state = excluded.last_state",
            (order_number, chat_id, state),
        )

    async def set_state(self, order_number: str, state: str) -> None:
        await self._run("UPDATE watched SET last_state = ? WHERE order_number = ?", (state, order_number))

    async def forget(self, order_number: str) -> None:
        await self._run("DELETE FROM watched WHERE order_number = ?", (order_number,))

    async def watched(self) -> dict[str, Watched]:
        rows = await self._run("SELECT order_number, chat_id, last_state FROM watched")
        return {r[0]: Watched(r[0], r[1], r[2]) for r in rows}

    async def seen(self, key: str) -> bool:
        return bool(await self._run("SELECT 1 FROM seen_keys WHERE key = ?", (key,)))

    async def mark(self, key: str) -> None:
        await self._run("INSERT OR IGNORE INTO seen_keys (key) VALUES (?)", (key,))

    async def save_pending_referral(self, chat_id: int, referral_code: str) -> None:
        await self._run(
            "INSERT INTO pending_referrals (chat_id, referral_code) VALUES (?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET referral_code = excluded.referral_code",
            (chat_id, referral_code),
        )

    async def get_pending_referral(self, chat_id: int) -> str | None:
        rows = await self._run(
            "SELECT referral_code FROM pending_referrals WHERE chat_id = ?",
            (chat_id,),
        )
        return rows[0][0] if rows else None

    async def clear_pending_referral(self, chat_id: int) -> None:
        await self._run(
            "DELETE FROM pending_referrals WHERE chat_id = ?",
            (chat_id,),
        )


    async def membership_verified_at(self, chat_id: int) -> float | None:
        rows = await self._run(
            "SELECT verified_at FROM membership_verified WHERE chat_id = ?",
            (chat_id,),
        )
        return float(rows[0][0]) if rows else None

    async def mark_membership_verified(self, chat_id: int, verified_at: float) -> None:
        await self._run(
            "INSERT INTO membership_verified (chat_id, verified_at) VALUES (?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET verified_at = excluded.verified_at",
            (chat_id, verified_at),
        )

    async def clear_membership_verified(self, chat_id: int) -> None:
        await self._run(
            "DELETE FROM membership_verified WHERE chat_id = ?",
            (chat_id,),
        )
