"""🧪 Тест-режим: в личке с ботом /test — любая игра против бота, бот сам делает ходы.

Как устроено: игра создаётся с соперником-ботом (id 0) — по нему тестовая игра и узнаётся.
После каждого нажатия игрока middleware вызывает run(): если по игре должен ходить бот,
он «нажимает кнопку» тем же обработчиком, что и живой игрок, — логика игр не дублируется.
"""

import asyncio
import html
import random
from types import SimpleNamespace

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
)

import air_battle
import bomb
import duel
import fatality
import flirt_duel
import roulette
import rps
import tictactoe
from common import game_id, locks, short_name, storage

BOT_UID = 0
BOT_PLAYER = {"id": BOT_UID, "name": "🤖 Бот"}
BOT_USER = SimpleNamespace(id=BOT_UID, full_name="🤖 Бот", username=None)
MOVE_DELAY = 0.7  # пауза перед ходом бота, чтобы было видно, что он «думает»

# ключ -> (модуль, название)
TEST_GAMES = {
    "t": (tictactoe, "❌⭕ Крестики-нолики"),
    "d": (duel, "🔫 Дуэль"),
    "l": (flirt_duel, "💦 Флирт-дуэль 18+"),
    "u": (roulette, "🎰 Русская рулетка"),
    "k": (rps, "✊ Камень-ножницы-бумага"),
    "w": (bomb, "💣 Бомба"),
    "a": (air_battle, "⚔️ Воздушный бой"),
}
# тип игры -> (обработчик кнопок, префикс callback_data, ключ первого игрока)
HANDLERS = {
    "ttt": (tictactoe.on_cell, "t", "x"),
    "air": (air_battle.on_action, "a", air_battle.B),
    "duel": (duel.on_action, "d", "a"),
    "roulette": (roulette.on_action, "u", "a"),
    "rps": (rps.on_action, "k", "a"),
    "bomb": (bomb.on_action, "w", "a"),
}

router = Router()


# ---------------------------------------------------------------- меню /test
def test_menu() -> tuple[str, InlineKeyboardMarkup]:
    buttons = [InlineKeyboardButton(text=title, callback_data=f"test:{key}")
               for key, (_, title) in TEST_GAMES.items()]
    text = "🧪 <b>Тест-режим</b>: сыграй в любую игру против бота — он ходит сам.\nВыбери игру 👇"
    return text, InlineKeyboardMarkup(inline_keyboard=[buttons[i:i + 2] for i in range(0, len(buttons), 2)])


@router.message(Command("test"))
async def cmd_test(message: Message):
    text, kb = test_menu()
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data == "testmenu")
async def on_test_menu(cb: CallbackQuery):
    text, kb = test_menu()
    await cb.message.answer(text, reply_markup=kb)
    await cb.answer()


async def start_test_game(cb: CallbackQuery, bot: Bot, key: str) -> None:
    module, title = TEST_GAMES[key]
    gid = game_id(cb)
    me = {"id": cb.from_user.id, "name": short_name(cb.from_user)}
    storage.save_name(me["id"], me["name"])
    game = module.new_game(me, dict(BOT_PLAYER))
    storage.save_game(gid, game)
    await module.redraw(bot, gid, game, me["id"])
    await cb.answer(f"{title} против бота 🤖")


@router.callback_query(F.data.startswith("test:"))
async def on_test_pick(cb: CallbackQuery, bot: Bot):
    """Выбор игры в меню /test (личка или чат, где бот состоит)."""
    await start_test_game(cb, bot, cb.data.split(":")[1])


def test_inline_result(me: dict) -> InlineQueryResultArticle:
    """Пункт в меню @бота: тест против бота прямо в любом чате."""
    buttons = [InlineKeyboardButton(text=title, callback_data=f"tp:{me['id']}:{key}")
               for key, (_, title) in TEST_GAMES.items()]
    text = (f"🧪 <b>Тест-режим</b>\n\n{html.escape(me['name'])} играет против бота 🤖 — "
            "он ходит сам. Выбери игру 👇")
    return InlineQueryResultArticle(
        id="test-vs-bot",
        title="🧪 Тест: игра против бота",
        description="Потренироваться одному — бот сам делает ходы",
        input_message_content=InputTextMessageContent(message_text=text, parse_mode=ParseMode.HTML),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[buttons[i:i + 2] for i in range(0, len(buttons), 2)]),
    )


@router.callback_query(F.data.startswith("tp:"))
async def on_inline_test_pick(cb: CallbackQuery, bot: Bot):
    """Выбор игры в тест-сообщении, отправленном через @бота."""
    _, creator_raw, key = cb.data.split(":")
    if cb.from_user.id != int(creator_raw):
        return await cb.answer("Это тест для того, кто его отправил 🙂 Запусти свой через @-упоминание бота")
    async with locks[game_id(cb)]:
        if storage.get_game(game_id(cb)) is not None:
            return await cb.answer("Игра уже выбрана")
        await start_test_game(cb, bot, key)


# ---------------------------------------------------------------- ходы бота
def bot_side(game: dict) -> str | None:
    for key, value in game.items():
        if isinstance(value, dict) and value.get("id") == BOT_UID and "name" in value:
            return key
    return None


def ttt_move(game: dict, side: str) -> str | None:
    me = tictactoe.X if side == "x" else tictactoe.O
    if game["finished"] or game["turn"] != me:
        return None
    board = game["board"]
    opp = tictactoe.O if me == tictactoe.X else tictactoe.X
    for mark in (me, opp):  # выиграть, иначе помешать выиграть
        for line in tictactoe.LINES:
            cells = [board[i] for i in line]
            if cells.count(mark) == 2 and cells.count("") == 1:
                return str(line[cells.index("")])
    if board[4] == "":
        return "4"
    free = [i for i in range(9) if board[i] == ""]
    corners = [i for i in (0, 2, 6, 8) if i in free]
    return str(random.choice(corners or free))


def air_move(game: dict, side: str) -> str | None:
    if game["finished"] or game["turn"] != side:
        return None
    if game["roll"] is None:
        return "roll"
    lanes = [i for i in range(air_battle.LANES) if air_battle.lane_open(game, i)]
    return str(max(lanes, key=lambda i: game["laser"][side][i] + random.random()))


def duel_move(game: dict, side: str) -> str | None:
    if game["finished"]:
        fatal = game.get("fatal")
        if not (game.get("flirt") and game.get("winner") == side):
            return None
        if not fatal:
            return "fx"
        if fatal["part"] is None:
            return f"fp{random.randrange(len(fatality.PARTS))}"
        if fatal["action"] is None:
            choices = list(range(len(fatality.ACTIONS)))
            choices += [fatality.TOOL_ACTION_BASE + t for t in game.get("taken", {}).get(side, [])]
            return f"fa{random.choice(choices)}"
        return None
    if game["shooter"] == side:
        return None if game["aim"] is not None else str(random.randrange(8))
    if game["block"] is not None:
        return None
    if game.get("loot") is not None and random.random() < 0.4:
        return "g"
    return str(random.randrange(8))


def roulette_move(game: dict, side: str) -> str | None:
    if game["finished"] or game["turn"] != side:
        return None
    return "spin" if game["spins"][side] > 0 and random.random() < 0.3 else "pull"


def rps_move(game: dict, side: str) -> str | None:
    if game["finished"] or game["pick"][side] is not None:
        return None
    return str(random.randrange(3))


def bomb_move(game: dict, side: str) -> str | None:
    if game["finished"] or game["turn"] != side:
        return None
    return str(random.choice([i for i in range(len(bomb.WIRES)) if i not in game["cut"]]))


MOVES = {"ttt": ttt_move, "air": air_move, "duel": duel_move, "roulette": roulette_move,
         "rps": rps_move, "bomb": bomb_move}


async def _noop(*args, **kwargs):
    return None


async def run(bot: Bot, gid: str, max_moves: int = 20) -> None:
    """Пока по тестовой игре должен ходить бот — ходит (тем же обработчиком, что и игрок)."""
    for _ in range(max_moves):
        game = storage.get_game(gid)
        if not game:
            return
        side = bot_side(game)  # бот-игрок есть только в тестовых играх (и после реванша тоже)
        move = MOVES[game["type"]](game, side) if side else None
        if move is None:
            return
        handler, prefix, first = HANDLERS[game["type"]]
        if game["type"] == "duel" and game.get("flirt"):
            prefix = "dl"
        await asyncio.sleep(MOVE_DELAY)
        fake_cb = SimpleNamespace(inline_message_id=gid, message=None, from_user=BOT_USER,
                                  data=f"{prefix}:{game[first]['id']}:{move}", answer=_noop)
        await handler(fake_cb, bot)


class AutoplayMiddleware(BaseMiddleware):
    """После каждого нажатия кнопки — дать боту сходить, если это тестовая игра."""

    async def __call__(self, handler, event, data):
        result = await handler(event, data)
        if isinstance(event, CallbackQuery) and (event.inline_message_id or event.message):
            await run(data["bot"], game_id(event))
        return result
