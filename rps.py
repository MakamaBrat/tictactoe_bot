"""«Камень-ножницы-бумага на наказания».

Оба игрока тайно выбирают ✊ ✌️ ✋. Проигравший раунд получает наказание от бота
(щелбан, тык в пупок, щекотка…). Кто первым выиграет WIN_ROUNDS раундов — победил.
"""

import html
import random

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from common import edit, finished_keyboard, identify, locks, stake_text, storage

A, B = "a", "b"
WIN_ROUNDS = 3
MOVES = [("✊", "Камень"), ("✌️", "Ножницы"), ("✋", "Бумага")]
BEATS = {0: 1, 1: 2, 2: 0}  # камень бьёт ножницы, ножницы — бумагу, бумага — камень
HOW = {0: "разбивает", 1: "режет", 2: "накрывает"}

# наказание проигравшему раунд; {w} — победитель раунда, {l} — проигравший
PUNISH = [
    "👆 {w} отвешивает {l} звонкий щелбан по лбу",
    "👉 {w} тыкает {l} пальцем прямо в пупок",
    "🤭 {w} щекочет {l} рёбра 10 секунд без остановки",
    "😂 {w} щекочет {l} пресс, пока {l} не завизжит",
    "🔥 {w} делает {l} крапивку на руке",
    "🍑 {w} отвешивает {l} смачный подсрачник",
    "👂 {w} крутит {l} ухо до красноты",
    "🦶 {w} щекочет {l} пятки пёрышком",
    "💦 {w} делает {l} мокрый палец в ухо",
    "🤏 {w} щиплет {l} за бок",
    "🫵 {w} оттягивает и отпускает {l} резинку от трусов",
    "🤜 {w} даёт {l} фофан по затылку",
]
RULES = (f"Оба тайно жмёте ✊ ✌️ ✋. Проигравший раунд получает наказание. "
         f"Ничья — переигрываем. Кто первым выиграет {WIN_ROUNDS} раунда — победил.")

router = Router()


def other(side: str) -> str:
    return B if side == A else A


def new_game(a: dict, b: dict | None = None, stake: str | None = None) -> dict:
    return {"type": "rps", A: a, B: b, "stake": stake, "score": {A: 0, B: 0},
            "pick": {A: None, B: None}, "pain": {A: 0, B: 0}, "round": 1,
            "log": "", "finished": False, "winner": None}


def name_of(game: dict, side: str) -> str:
    p = game[side]
    return html.escape(p["name"]) if p else "<i>ожидаем соперника…</i>"


def render_text(game: dict) -> str:
    title = "✊ <b>Камень-ножницы-бумага на наказания</b>"
    if not game["finished"]:
        title += f" · раунд {game['round']}"
    rows = []
    for side in (A, B):
        stars = "⭐" * game["score"][side] + "▫️" * (WIN_ROUNDS - game["score"][side])
        row = f"{name_of(game, side)}  {stars}  🩹×{game['pain'][side]}"
        if not game["finished"]:
            row += "\n" + ("✅ выбор сделан" if game["pick"][side] is not None else "⏳ думает")
        rows.append(row)
    parts = [title, "\n\nvs.\n\n".join(rows)]
    if game["log"]:
        parts.append(game["log"])
    if game["finished"]:
        w = game["winner"]
        parts.append(f"🏆 Победитель: <b>{name_of(game, w)}</b>")
        stake = stake_text(game, name_of(game, w), name_of(game, other(w)))
    else:
        stake = stake_text(game)
    if stake:
        parts.append(stake)
    return "\n\n".join(parts)


def keyboard(game: dict, creator_id: int) -> InlineKeyboardMarkup:
    if game["finished"]:
        return finished_keyboard(f"k:{creator_id}:again")
    pre = f"k:{creator_id}:"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{e} {n}", callback_data=pre + str(i))
         for i, (e, n) in enumerate(MOVES)],
        [InlineKeyboardButton(text="📖 Правила", callback_data=pre + "help")],
    ])


async def redraw(bot: Bot, gid: str, game: dict, creator_id: int) -> None:
    await edit(bot, gid, render_text(game), keyboard(game, creator_id))


def resolve(game: dict) -> None:
    pa, pb = game["pick"][A], game["pick"][B]
    shown = f"{name_of(game, A)} {MOVES[pa][0]}  vs  {MOVES[pb][0]} {name_of(game, B)}"
    game["pick"] = {A: None, B: None}
    if pa == pb:
        game["log"] = f"{shown}\n\n🤝 Ничья! Никому не больно... пока. Переигрываем."
        return
    w = A if BEATS[pa] == pb else B
    l = other(w)
    win_move, lose_move = (pa, pb) if w == A else (pb, pa)
    punishment = random.choice(PUNISH).format(w=name_of(game, w), l=name_of(game, l))
    game["score"][w] += 1
    game["pain"][l] += 1
    game["log"] = (f"{shown}\n\n{MOVES[win_move][0]} {HOW[win_move]} {MOVES[lose_move][0]} — "
                   f"раунд за {name_of(game, w)}!\n{punishment}")
    if game["score"][w] >= WIN_ROUNDS:
        game["finished"], game["winner"] = True, w
    else:
        game["round"] += 1


@router.callback_query(F.inline_message_id, F.data.startswith("k:"))
async def on_action(cb: CallbackQuery, bot: Bot):
    gid = cb.inline_message_id
    _, creator_raw, action = cb.data.split(":")
    creator_id = int(creator_raw)
    if action == "help":
        return await cb.answer(RULES, show_alert=True)

    async with locks[gid]:
        game = storage.get_game(gid)
        if game is None:
            game = new_game({"id": creator_id, "name": storage.get_name(creator_id) or "Игрок"})
        if action == "again":
            return await rematch(cb, bot, gid, game)
        if game["finished"]:
            return await cb.answer("Игра окончена, наказания розданы")

        side, joined = identify(game, cb.from_user, A, B)
        if side is None:
            return await cb.answer("Это не твоя игра 🙂 Начни свою через @-упоминание бота",
                                   show_alert=True)
        if game["pick"][side] is not None:
            return await cb.answer("Ты уже выбрал(а), ждём соперника")

        move = int(action)
        game["pick"][side] = move
        answer = ("Вызов принят! " if joined else "") + f"Твой выбор: {MOVES[move][0]} {MOVES[move][1]}"
        if game[B] is not None and None not in game["pick"].values():
            resolve(game)
            answer += " — раскрываемся!"
        storage.save_game(gid, game)
        await redraw(bot, gid, game, creator_id)
    await cb.answer(answer)


async def rematch(cb: CallbackQuery, bot: Bot, gid: str, game: dict):
    if not game["finished"]:
        return await cb.answer("Реванш уже идёт!")
    if cb.from_user.id not in {game[A]["id"], game[B]["id"] if game[B] else None}:
        return await cb.answer("Реванш могут начать только игроки", show_alert=True)
    new = new_game(game[B], game[A], game.get("stake"))
    storage.save_game(gid, new)
    await redraw(bot, gid, new, new[A]["id"])
    await cb.answer("Новая серия! ✊✌️✋")
