"""Крестики-нолики."""

import html

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from common import edit, finished_keyboard, identify, locks, stake_text, storage

X, O = "X", "O"
EMOJI = {X: "❌", O: "⭕", "": "⬜"}
EMPTY_BTN = "⠀"  # «невидимый» символ: у кнопки не может быть пустой текст
LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8),
         (0, 3, 6), (1, 4, 7), (2, 5, 8),
         (0, 4, 8), (2, 4, 6)]

router = Router()


def new_game(x_player: dict, o_player: dict | None = None, stake: str | None = None) -> dict:
    return {"type": "ttt", "x": x_player, "o": o_player, "board": [""] * 9,
            "turn": X, "finished": False, "winner": None, "stake": stake}


def stake_outcome(game: dict) -> str:
    if not game.get("winner"):
        return stake_text(game)
    winner = game["x"] if game["winner"] == X else game["o"]
    loser = game["o"] if game["winner"] == X else game["x"]
    return stake_text(game, html.escape(winner["name"]), html.escape(loser["name"]))


def check_winner(board: list[str]) -> str | None:
    for a, b, c in LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]
    return None


def player_line(game: dict, side: str) -> str:
    player = game["x"] if side == X else game["o"]
    name = html.escape(player["name"]) if player else "<i>ожидаем соперника…</i>"
    if game["finished"]:
        return f"{EMOJI[side]} {name}"
    marker = "▶️" if game["turn"] == side else "⬜"
    return f"{marker}{EMOJI[side]} {name}"


def render_text(game: dict) -> str:
    vs = f"{player_line(game, X)}\nvs.\n{player_line(game, O)}"
    stake = f"\n\n{stake_outcome(game)}" if game.get("stake") else ""
    if not game["finished"]:
        return f"Ход игрока:\n\n{vs}{stake}"

    board = game["board"]
    grid = "\n".join("".join(EMOJI[board[r * 3 + c]] for c in range(3)) for r in range(3))
    if game["winner"]:
        winner = game["x"] if game["winner"] == X else game["o"]
        result = f"🏆 Победа {EMOJI[game['winner']]} {html.escape(winner['name'])}:"
    else:
        result = "🤝 Ничья:"
    return f"{vs}\n\n{result}\n{grid}{stake}"


def board_keyboard(game: dict | None, creator_id: int) -> InlineKeyboardMarkup:
    board = game["board"] if game else [""] * 9
    rows = []
    for r in range(3):
        row = []
        for c in range(3):
            i = r * 3 + c
            text = EMOJI[board[i]] if board[i] else EMPTY_BTN
            row.append(InlineKeyboardButton(text=text, callback_data=f"t:{creator_id}:{i}"))
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def redraw(bot: Bot, gid: str, game: dict, creator_id: int) -> None:
    markup = finished_keyboard("r") if game["finished"] else board_keyboard(game, creator_id)
    await edit(bot, gid, render_text(game), markup)


@router.callback_query(F.inline_message_id, F.data.startswith("t:"))
async def on_cell(cb: CallbackQuery, bot: Bot):
    gid = cb.inline_message_id
    parts = cb.data.split(":")
    creator_id, cell = int(parts[1]), int(parts[2])
    stake_code = parts[3] if len(parts) > 3 else ""  # у сообщений, отправленных старой версией бота

    async with locks[gid]:
        game = storage.get_game(gid)
        if game is None:
            stake = storage.get_stake(stake_code) if stake_code else None
            game = new_game({"id": creator_id, "name": storage.get_name(creator_id) or "Игрок"},
                            stake=stake)

        if game["finished"]:
            return await cb.answer("Игра уже окончена")

        key, joined = identify(game, cb.from_user, "x", "o")
        if key is None:
            return await cb.answer("Это не ваша игра 🙂 Начните свою через @-упоминание бота",
                                   show_alert=True)
        side = X if key == "x" else O

        if game["turn"] != side or game["board"][cell]:
            storage.save_game(gid, game)
            if joined:
                await redraw(bot, gid, game, creator_id)
            if game["turn"] != side:
                return await cb.answer("Вы играете за ⭕. Ждём ход ❌" if joined else "Сейчас не ваш ход ⏳")
            return await cb.answer("Клетка уже занята")

        game["board"][cell] = side
        winner = check_winner(game["board"])
        if winner:
            game["finished"], game["winner"] = True, winner
        elif all(game["board"]):
            game["finished"] = True
        else:
            game["turn"] = O if side == X else X

        storage.save_game(gid, game)
        await redraw(bot, gid, game, creator_id)

    if game["finished"]:
        await cb.answer("Победа! 🎉" if game["winner"] else "Ничья 🤝")
    else:
        await cb.answer()


@router.callback_query(F.inline_message_id, F.data == "r")
async def on_rematch(cb: CallbackQuery, bot: Bot):
    gid = cb.inline_message_id
    async with locks[gid]:
        game = storage.get_game(gid)
        if game is None:
            return await cb.answer("Игра не найдена, начните новую", show_alert=True)
        if not game["finished"]:
            return await cb.answer("Реванш уже начался!")
        if cb.from_user.id not in {game["x"]["id"], game["o"]["id"] if game["o"] else None}:
            return await cb.answer("Реванш могут начать только игроки этой партии", show_alert=True)

        # меняемся сторонами: кто был ⭕, теперь ходит первым за ❌
        stake = game.get("stake")
        new = (new_game(game["o"], game["x"], stake) if game["o"]
               else new_game(game["x"], stake=stake))
        storage.save_game(gid, new)
        await redraw(bot, gid, new, new["x"]["id"])
    await cb.answer("Новая партия! ❌ ходит первым")
