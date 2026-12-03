"""«Бомба» — по очереди режете провода.

6 проводов: один взрывает бомбу (перерезавший проиграл), один обезвреживает
(перерезавший победил), остальные пустые — после них ход переходит сопернику.
"""

import html
import random

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from common import edit, finished_keyboard, identify, locks, stake_text, storage

A, B = "a", "b"
WIRES = ["🔴", "🟠", "🟡", "🟢", "🔵", "🟣"]
COLOR_NAME = ["красный", "оранжевый", "жёлтый", "зелёный", "синий", "фиолетовый"]

BLANK = [
    "{p} режет {c} провод... тишина. Таймер начинает тикать быстрее. ⏱",
    "Чик! {c} провод перерезан. {p} вытирает пот со лба — пронесло.",
    "{p} зажмуривается и режет {c}. Бомба недовольно пищит, но молчит.",
    "{c} провод — пустышка. {p} нервно смеётся и передаёт кусачки.",
]
BOOM = [
    "💥 БА-БАХ! {p} режет {c} провод и разлетается по комнате ровным слоем. {o} находит палец {p} у себя в чае.",
    "💥 {c} провод был не тот. От {p} остались только кусачки и обгоревшие тапки.",
    "💥 ВЗРЫВ! {p} теперь можно собирать пылесосом. {o} отряхивает с плеч то, что было соседом.",
]
DEFUSE = [
    "✅ {p} режет {c} провод — бомба пищит и гаснет. Герой! А {o} всё это время дрожит в углу.",
    "✅ Таймер замирает на 0:01. {p} спасает обоих и самодовольно сдувает чёлку. {o} в долгу.",
]
RULES = ("6 проводов: один взрывает (перерезавший проиграл), один обезвреживает "
         "(перерезавший победил), остальные пустые. Режете по очереди.")

router = Router()


def other(side: str) -> str:
    return B if side == A else A


def new_game(a: dict, b: dict | None = None, stake: str | None = None) -> dict:
    boom, defuse = random.sample(range(len(WIRES)), 2)
    return {"type": "bomb", A: a, B: b, "stake": stake, "boom": boom, "defuse": defuse,
            "cut": [], "turn": A, "log": "", "finished": False, "winner": None}


def name_of(game: dict, side: str) -> str:
    p = game[side]
    return html.escape(p["name"]) if p else "<i>ожидаем соперника…</i>"


def render_wires(game: dict) -> str:
    rows = []
    for i, color in enumerate(WIRES):
        if i not in game["cut"]:
            rows.append(f"{color}━━━━━━💣")
        elif game["finished"] and i == game["boom"]:
            rows.append(f"{color}━━💥 ━━💣")
        elif game["finished"] and i == game["defuse"]:
            rows.append(f"{color}━━✅ ━━💣")
        else:
            rows.append(f"{color}━━✂️ ━━💣")
    return "\n".join(rows)


def render_text(game: dict) -> str:
    players = []
    for side in (A, B):
        marker = "" if game["finished"] else ("▶️" if game["turn"] == side else "⬜")
        players.append(f"{marker}✂️ {name_of(game, side)}")
    parts = ["💣 <b>Бомба</b>", "\nvs.\n".join(players), render_wires(game)]
    if game["log"]:
        parts.append(game["log"])
    if game["finished"]:
        w = game["winner"]
        parts.append(f"🏆 Победитель: <b>{name_of(game, w)}</b>")
        stake = stake_text(game, name_of(game, w), name_of(game, other(w)))
    else:
        left = len(WIRES) - len(game["cut"])
        parts.append(f"✂️ Кусачки у {name_of(game, game['turn'])} · проводов осталось: {left}")
        stake = stake_text(game)
    if stake:
        parts.append(stake)
    return "\n\n".join(parts)


def keyboard(game: dict, creator_id: int) -> InlineKeyboardMarkup:
    if game["finished"]:
        return finished_keyboard(f"w:{creator_id}:again")
    pre = f"w:{creator_id}:"
    buttons = [
        InlineKeyboardButton(text="〰️" if i in game["cut"] else f"✂️{color}",
                             callback_data=pre + ("x" if i in game["cut"] else str(i)))
        for i, color in enumerate(WIRES)
    ]
    return InlineKeyboardMarkup(inline_keyboard=[
        buttons[:3], buttons[3:],
        [InlineKeyboardButton(text="📖 Правила", callback_data=pre + "help")],
    ])


async def redraw(bot: Bot, gid: str, game: dict, creator_id: int) -> None:
    await edit(bot, gid, render_text(game), keyboard(game, creator_id))


def cut(game: dict, side: str, wire: int) -> str:
    fmt = {"p": name_of(game, side), "o": name_of(game, other(side)),
           "c": f"{WIRES[wire]} {COLOR_NAME[wire]}"}
    game["cut"].append(wire)
    if wire == game["boom"]:
        game["log"] = random.choice(BOOM).format(**fmt)
        game["finished"], game["winner"] = True, other(side)
        return "💥 БУМ!"
    if wire == game["defuse"]:
        game["log"] = random.choice(DEFUSE).format(**fmt)
        game["finished"], game["winner"] = True, side
        return "✅ Обезврежено!"
    game["log"] = random.choice(BLANK).format(**fmt)
    game["turn"] = other(side)
    return "Пусто... пронесло"


@router.callback_query(F.inline_message_id, F.data.startswith("w:"))
async def on_action(cb: CallbackQuery, bot: Bot):
    gid = cb.inline_message_id
    _, creator_raw, action = cb.data.split(":")
    creator_id = int(creator_raw)
    if action == "help":
        return await cb.answer(RULES, show_alert=True)
    if action == "x":
        return await cb.answer("Этот провод уже перерезан")

    async with locks[gid]:
        game = storage.get_game(gid)
        if game is None:
            game = new_game({"id": creator_id, "name": storage.get_name(creator_id) or "Игрок"})
        if action == "again":
            return await rematch(cb, bot, gid, game)
        if game["finished"]:
            return await cb.answer("Бомба уже всё")

        side, joined = identify(game, cb.from_user, A, B)
        if side is None:
            return await cb.answer("Это не твоя бомба 🙂 Начни свою через @-упоминание бота",
                                   show_alert=True)
        if joined:
            storage.save_game(gid, game)
            await redraw(bot, gid, game, creator_id)
        if game[B] is None:
            return await cb.answer("Сначала дождись соперника — пусть кто-нибудь нажмёт на провод 👀")
        if game["turn"] != side:
            return await cb.answer("Вызов принят! Ждём, пока соперник режет" if joined
                                   else "Кусачки сейчас не у тебя ⏳")
        wire = int(action)
        if wire in game["cut"]:
            return await cb.answer("Этот провод уже перерезан")

        answer = cut(game, side, wire)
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
    await cb.answer("Новая бомба заложена 💣")
