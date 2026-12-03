"""Общие вещи для всех игр: настройки из окружения, хранилище, блокировки, отрисовка.

Хранилище выбирается по переменным окружения:
- есть UPSTASH_REDIS_REST_URL/TOKEN (или KV_REST_API_URL/TOKEN от Vercel) — Upstash Redis
  (нужно на Vercel: там нет постоянного диска);
- иначе — локальный файл games.db (SQLite).
"""

import asyncio
import hashlib
import html
import json
import os
import sqlite3
import urllib.request
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "games.db"
TTL_SECONDS = 60 * 60 * 24 * 30  # в Redis партии, имена и ставки живут 30 дней


def load_env_file() -> None:
    """Подхватить переменные из .env (для локального запуска). Окружение важнее файла."""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()


def stake_code(text: str) -> str:
    """Короткий код ставки (в callback_data влезает только 64 байта)."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


class SqliteStorage:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS games (id TEXT PRIMARY KEY, data TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS names (uid INTEGER PRIMARY KEY, name TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS stakes (code TEXT PRIMARY KEY, text TEXT)")
        self.db.commit()

    def save_stake(self, text: str) -> str:
        code = stake_code(text)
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


# старое имя класса — чтобы не ломать скрипты, которые его используют
Storage = SqliteStorage


class RedisStorage:
    """Upstash Redis через REST API: POST на URL с JSON-массивом команды."""

    def __init__(self, url: str, token: str):
        self.url = url.rstrip("/")
        self.token = token

    def command(self, *args):
        req = urllib.request.Request(
            self.url,
            data=json.dumps([str(a) for a in args]).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if "error" in body:
            raise RuntimeError(f"Upstash Redis: {body['error']}")
        return body.get("result")

    def _set(self, key: str, value: str) -> None:
        self.command("SET", key, value, "EX", TTL_SECONDS)

    def save_stake(self, text: str) -> str:
        code = stake_code(text)
        self._set(f"stake:{code}", text)
        return code

    def get_stake(self, code: str) -> str | None:
        return self.command("GET", f"stake:{code}")

    def get_game(self, gid: str) -> dict | None:
        raw = self.command("GET", f"game:{gid}")
        return json.loads(raw) if raw else None

    def save_game(self, gid: str, game: dict) -> None:
        self._set(f"game:{gid}", json.dumps(game, ensure_ascii=False))

    def get_name(self, uid: int) -> str | None:
        return self.command("GET", f"name:{uid}")

    def save_name(self, uid: int, name: str) -> None:
        self._set(f"name:{uid}", name)

    def try_lock(self, key: str, ttl_ms: int) -> bool:
        res = self.command("SET", key, "1", "NX", "PX", ttl_ms)
        return res is True or res == "OK"  # REST отвечает "OK", библиотека redis — True

    def unlock(self, key: str) -> None:
        self.command("DEL", key)


class RedisUrlStorage(RedisStorage):
    """Обычный Redis по адресу redis://… или rediss://… (переменная REDIS_URL или KV_URL)."""

    def __init__(self, url: str):
        import redis  # нужен только в этом режиме

        self.client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=10)

    def command(self, *args):
        return self.client.execute_command(*args)


REST_PAIRS = [("UPSTASH_REDIS_REST_URL", "UPSTASH_REDIS_REST_TOKEN"),
              ("KV_REST_API_URL", "KV_REST_API_TOKEN")]
URL_NAMES = ["REDIS_URL", "KV_URL"]


def _matches(name: str, base: str) -> bool:
    """REDIS_URL подходит и как есть, и с приставкой от Vercel (STORAGE_REDIS_URL и т.п.)."""
    return name == base or name.endswith("_" + base)


def find_redis_config() -> tuple[str, ...] | None:
    """('rest', url, token) или ('url', redis_url) — ищет переменные с любой приставкой."""
    env = sorted(os.environ.items(), key=lambda kv: len(kv[0]))  # без приставки — первыми
    for url_name, token_name in REST_PAIRS:
        for name, value in env:
            if value and _matches(name, url_name):
                token = os.getenv(name[: -len(url_name)] + token_name)
                if token:
                    return "rest", value, token
    for base in URL_NAMES:
        for name, value in env:
            if _matches(name, base) and value.startswith(("redis://", "rediss://")):
                return "url", value
    return None


def make_storage():
    config = find_redis_config()
    if config and config[0] == "rest":
        return RedisStorage(config[1], config[2])
    if config:
        return RedisUrlStorage(config[1])
    if os.getenv("VERCEL"):
        raise RuntimeError("Не подключена база Redis. В Vercel: Storage → Create Database → "
                           "Upstash (Redis) → Connect to project, потом Redeploy")
    return SqliteStorage(DB_PATH)


storage = make_storage()


class GameLocks:
    """`async with locks[gid]:` — одна партия обрабатывается одним нажатием за раз.
    Локально — asyncio.Lock, на Vercel (несколько копий бота) — блокировка в Redis."""

    def __init__(self):
        self._local: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def __getitem__(self, gid: str):
        if isinstance(storage, RedisStorage):
            return self._redis_lock(gid)
        return self._local[gid]

    @asynccontextmanager
    async def _redis_lock(self, gid: str):
        key = f"lock:{gid}"
        locked = False
        for _ in range(50):  # ждём до ~5 секунд, потом всё равно обрабатываем
            if storage.try_lock(key, 5000):
                locked = True
                break
            await asyncio.sleep(0.1)
        try:
            yield
        finally:
            if locked:
                storage.unlock(key)


locks = GameLocks()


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


def spoiler(text: str) -> str:
    """Текст под спойлером Telegram (видно, только если нажать), жирным."""
    return f"<tg-spoiler><b>{html.escape(text)}</b></tg-spoiler>"


def stake_text(game: dict, winner_name: str | None = None, loser_name: str | None = None) -> str:
    """Строка про ставку под игрой. Пустая, если ставки нет. Имена — уже экранированные."""
    stake = game.get("stake")
    if not stake:
        return ""
    stake = spoiler(stake)
    if not game["finished"]:
        return f"🎯 На кону: {stake}"
    if not winner_name:
        return f"🤝 Ставка не разыграна, все при своих: {stake}"
    return f"😈 Ставка проиграна! Должок: {loser_name} ➜ {winner_name}\n{stake}"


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


def game_id(cb) -> str:
    """ID партии: inline-сообщение (игра через @бота) или обычное сообщение в чате (тест-режим)."""
    if cb.inline_message_id:
        return cb.inline_message_id
    return f"m{cb.message.chat.id}_{cb.message.message_id}"


async def edit(bot: Bot, gid: str, text: str, markup: InlineKeyboardMarkup) -> None:
    if gid.startswith("m") and "_" in gid:  # обычное сообщение: m<chat_id>_<message_id>
        chat_id, message_id = gid[1:].split("_", 1)
        target = {"chat_id": int(chat_id), "message_id": int(message_id)}
    else:
        target = {"inline_message_id": gid}
    try:
        await bot.edit_message_text(text=text, reply_markup=markup, **target)
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            raise
