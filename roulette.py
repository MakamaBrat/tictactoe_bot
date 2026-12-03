"""«Русская рулетка» на двоих.

Револьвер на 6 патронов, один заряжен. Игроки по очереди жмут на курок.
Один раз за игру можно крутануть барабан перед выстрелом (шансы снова 1/6).
Кому достался патрон — проиграл.
"""

import html
import random

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from common import edit, finished_keyboard, identify, locks, stake_text, storage

A, B = "a", "b"
CHAMBERS = 6

SURVIVE = [
    "Щёлк! {p} медленно открывает глаза. Жив. Штаны, правда, уже не такие сухие.",
    "Щёлк. По виску {p} стекает капля пота размером с виноградину.",
    "Щёлк! {p} нервно хихикает и передаёт ствол дрожащей рукой.",
    "Щёлк. У {p} на глазах появляется седая прядь.",
    "Пусто! {p} целует револьвер и шепчет «спасибо, мамочка».",
]
DEATH = [
    "💥 БАХ! Мозги {p} красиво ложатся на обои. Ремонт теперь делать {o}.",
    "💥 БАХ! Голова {p} открывается как консервная банка. {o} брезгливо вытирает лицо.",
    "💥 БАХ! {p} падает со стула с дыркой во лбу и удивлённым лицом.",
    "💥 БАХ! От {p} остаются ботинки и лёгкий запах пороха.",
]
SPIN = [
    "{p} лихо крутит барабан — трррррр... Шансы снова 1 к 6.",
    "{p} раскручивает барабан как рулетку в казино и прижимает ствол к виску.",
]
RULES = ("Один патрон из 6. По очереди жмёте на курок. Раз за игру можно крутануть барабан "
         "перед выстрелом — шанс снова 1/6. Кому достался патрон — проиграл.")

router = Router()


def other(side: str) -> str:
    return B if side == A else A


def new_game(a: dict, b: dict | None = None, stake: str | None = None) -> dict:
    return {"type": "roulette", A: a, B: b, "stake": stake,
            "bullet": random.randrange(CHAMBERS), "pos": 0, "spent": 0,
            "spins": {A: 1, B: 1}, "turn": A, "log": "", "finished": False, "winner": None}


def name_of(game: dict, side: str) -> str:
    p = game[side]
    return html.escape(p["name"]) if p else "<i>ожидаем соперника…</i>"


def render_text(game: dict) -> str:
    lines = []
    for side in (A, B):
        icon = "💀" if game["finished"] and game["winner"] != side else "😰"
        if game["finished"] and game["winner"] == side:
            icon = "😎"
        marker = "" if game["finished"] else ("▶️" if game["turn"] == side else "⬜")
        spins = "" if game["finished"] else f"  🔄×{game['spins'][side]}"
        lines.append(f"{marker}{icon} {name_of(game, side)}{spins}")
    parts = ["🔫 <b>Русская рулетка</b>", "\nvs.\n".join(lines)]

    left = CHAMBERS - game["spent"]
    if game["finished"]:  # последний выстрел был боевым
        drum = "💨" * (game["spent"] - 1) + "💥" + "⚫" * left
    else:
        drum = "💨" * game["spent"] + "⚫" * left + f"\nШанс умереть сейчас: <b>1 из {left}</b>"
    parts.append(f"Барабан: {drum}")

    if game["log"]:
        parts.append(game["log"])
    if game["finished"]:
        w = game["winner"]
        parts.append(f"🏆 Выжил: <b>{name_of(game, w)}</b>")
        stake = stake_text(game, name_of(game, w), name_of(game, other(w)))
    else:
        parts.append(f"🔫 Ствол у {name_of(game, game['turn'])}")
        stake = stake_text(game)
    if stake:
        parts.append(stake)
    return "\n\n".join(parts)


def keyboard(game: dict, creator_id: int) -> InlineKeyboardMarkup:
    if game["finished"]:
        return finished_keyboard(f"u:{creator_id}:again")
    pre = f"u:{creator_id}:"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔫 Нажать на курок", callback_data=pre + "pull")],
        [InlineKeyboardButton(text="🔄 Крутануть барабан и выстрелить", callback_data=pre + "spin")],
        [InlineKeyboardButton(text="📖 Правила", callback_data=pre + "help")],
    ])


async def redraw(bot: Bot, gid: str, game: dict, creator_id: int) -> None:
    await edit(bot, gid, render_text(game), keyboard(game, creator_id))


def shoot(game: dict, side: str, spin: bool) -> str:
    p, o = name_of(game, side), name_of(game, other(side))
    log = ""
    if spin:
        game["spins"][side] -= 1
        game["bullet"] = random.randrange(CHAMBERS)
        game["pos"] = game["spent"] = 0
        log = random.choice(SPIN).format(p=p, o=o) + "\n"
    if game["pos"] == game["bullet"]:
        game["log"] = log + random.choice(DEATH).format(p=p, o=o)
        game["finished"], game["winner"] = True, other(side)
        game["spent"] += 1
        return "💥 БАХ!"
    game["pos"] += 1
    game["spent"] += 1
    game["log"] = log + random.choice(SURVIVE).format(p=p, o=o)
    game["turn"] = other(side)
    return "Щёлк... жив!"


@router.callback_query(F.inline_message_id, F.data.startswith("u:"))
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
            return await cb.answer("Всё, уже отстрелялись")

        side, joined = identify(game, cb.from_user, A, B)
        if side is None:
            return await cb.answer("Это не твоя рулетка 🙂 Начни свою через @-упоминание бота",
                                   show_alert=True)
        if joined:
            storage.save_game(gid, game)
            await redraw(bot, gid, game, creator_id)
        if game[B] is None:
            return await cb.answer("Сначала дождись соперника — пусть кто-нибудь нажмёт кнопку 👀")
        if game["turn"] != side:
            return await cb.answer("Вызов принят! Ждём, пока соперник выстрелит" if joined
                                   else "Ствол сейчас не у тебя ⏳")
        if action == "spin" and game["spins"][side] <= 0:
            return await cb.answer("Барабан ты уже крутил(а) — только курок", show_alert=True)

        answer = shoot(game, side, action == "spin")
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
    await cb.answer("Новый патрон заряжен 🔫")
