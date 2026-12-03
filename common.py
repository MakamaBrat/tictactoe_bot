"""Общие вещи для всех игр: хранилище, блокировки, отрисовка сообщений."""

import asyncio
import hashlib
import html
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "games.db"


class Storage:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS games (id TEXT PRIMARY KEY, data TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS names (uid INTEGER PRIMARY KEY, name TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS stakes (code TEXT PRIMARY KEY, text TEXT)")
        self.db.commit()

    def save_stake(self, text: str) -> str:
        """Сохранить текст ставки и вернуть короткий код (в callback_data влезает только 64 байта)."""
        code = hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
        self.db.execute("INSERT OR REPLACE INTO stakes (code, text) VALUES (?, ?)", (code, text))
        self.db.commit()
        return code

    def get_stake(self, code: str) -> str | None:
        row = self.db.execute("SELECT text FROM stakes WHERE code = ?", (code,)).fetchone()
        return row[0] if row else None

    def get_game(self, gid: str) -> dict | None:
        row = self.db.execute("SELECT data FROM games WHERE id = ?", (gid,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_game(self, gid: str, game: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO games (id, data) VALUES (?, ?)",
                        (gid, json.dumps(game, ensure_ascii=False)))
        self.db.commit()

    def get_name(self, uid: int) -> str | None:
        row = self.db.execute("SELECT name FROM names WHERE uid = ?", (uid,)).fetchone()
        return row[0] if row else None

    def save_name(self, uid: int, name: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO names (uid, name) VALUES (?, ?)", (uid, name))
        self.db.commit()


storage = Storage(DB_PATH)
locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


# ---------------------------------------------------------------- ставки (для всех игр)
STAKE_PRESETS = [
    "🔘 пупок", "✋ рука", "☝️ палец", "🦵 нога", "🦶 пятка",
    # желания на победу: проигравший выполняет для победителя
    "🤸 встать в мостик", "💋 поцелуй", "🤗 обнимашки",
    "👉 подставить пупок под тыки", "🤭 рёбра для щекотки", "😂 пресс для щекотки",
    "🍑 подсрачник", "🪢 дать связать себя верёвками",
    "📸 фото пресса", "💃 совместный танец",
]
STAKE_MAX_LEN = 40


def stake_text(game: dict, winner_name: str | None = None, loser_name: str | None = None) -> str:
    """Строка про ставку под игрой. Пустая, если ставки нет. Имена — уже экранированные."""
    stake = game.get("stake")
    if not stake:
        return ""
    stake = html.escape(stake)
    if not game["finished"]:
        return f"🎯 На кону: <b>{stake}</b>"
    if not winner_name:
        return f"🤝 Ставка не разыграна, все при своих: <b>{stake}</b>"
    return f"😈 Ставка проиграна! Должок: {loser_name} ➜ {winner_name}\n<b>{stake}</b>"


def short_name(user) -> str:
    return (user.full_name or user.username or "Игрок")[:32]


def identify(game: dict, user, first: str, second: str) -> tuple[str | None, bool]:
    """Определить сторону нажавшего. Первый «чужой» нажавший становится вторым игроком.
    Возвращает (ключ стороны или None, только_что_присоединился)."""
    if user.id == game[first]["id"]:
        game[first]["name"] = short_name(user)
        return first, False
    if game[second] and user.id == game[second]["id"]:
        return second, False
    if game[second] is None:
        game[second] = {"id": user.id, "name": short_name(user)}
        return second, True
    return None, False


def finished_keyboard(rematch_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Реванш", callback_data=rematch_data)],
        [InlineKeyboardButton(text="👫 Играть с другом", switch_inline_query="")],
    ])


async def edit(bot: Bot, gid: str, text: str, markup: InlineKeyboardMarkup) -> None:
    try:
        await bot.edit_message_text(inline_message_id=gid, text=text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            raise
