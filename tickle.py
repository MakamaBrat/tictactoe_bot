"""«Щекотка пером».

Отправивший — щекотун 🪶, принявший вызов — жертва 🙈.
У жертвы 2 тайных слабых места (жертва может подсмотреть их кнопкой «🤫»).
Каждый ход оба тайно выбирают зону: щекотун — где щекотать, жертва — что прикрыть.
Бот описывает реакцию жертвы — по ней щекотун ищет слабые места.
Покерфейс жертвы кончился за MAX_TICKLES попыток — победил щекотун, иначе — жертва.
"""

import html
import random

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from common import edit, finished_keyboard, identify, locks, stake_text, storage

T, V = "a", "b"   # T — щекотун (создатель), V — жертва
POKER_MAX = 100
MAX_TICKLES = 8
WEAK_SPOTS = 2
MEDIUM_SPOTS = 2

# (кнопка, название, винительный падеж)
ZONES = [
    ("👂 Уши", "уши", "уши"),
    ("🧣 Шея", "шея", "шею"),
    ("💪 Подмышки", "подмышки", "подмышки"),
    ("🦴 Рёбра", "рёбра", "рёбра"),
    ("🔘 Пупок", "пупок", "пупок"),
    ("🤏 Бока", "бока", "бока"),
    ("🦵 Коленки", "коленки", "коленки"),
    ("🦶 Пятки", "пятки", "пятки"),
]
# урон покерфейсу по уровню чувствительности: 0 — пофиг, 1 — средне, 2 — слабое место
EFFECT = {0: (3, 8), 1: (14, 20), 2: (30, 40)}
TIER_ICON = {0: "😐", 1: "😬", 2: "🤭", "block": "🛡"}

REACT = {
    0: ["{v} смотрит в потолок со скучающим лицом. Ноль эмоций. 😐",
        "{t} старательно щекочет {z}, а {v} зевает. Мимо. 😐",
        "{v} даже бровью не ведёт. {z_cap} — явно не то место. 😐"],
    1: ["{v} поджимает губы, уголки рта предательски дёргаются... 😬",
        "{v} ёрзает и отводит глаза. {z_cap} — что-то тут есть. 😬",
        "Плечи {v} мелко трясутся, но лицо пока каменное. 😬"],
    2: ["{v} фыркает, краснеет как помидор и еле сдерживает хохот! Слабое место найдено 🤭",
        "{v} взвизгивает и дёргается всем телом! {t} злорадно потирает перо 🤭",
        "Из {v} вырывается предательский смешок, глаза слезятся. Попадание в яблочко 🤭"],
}
BLOCK = [
    "{v} заранее прижимает руки и прикрывает {z} — перо скользит мимо. Хитро! 🛡",
    "{t} целится пером в {z}, но {v} уже всё прикрыл(а). Ни смешка. 🛡",
]
LAUGH = [
    "😂😂😂 {v} не выдерживает и заливается диким хохотом, катаясь по полу и умоляя о пощаде! "
    "{t} торжественно сдувает с пера пылинку.",
    "😂😂😂 Плотину прорвало! {v} хрюкает, рыдает от смеха и сдаётся. "
    "Покерфейс разбит вдребезги — {t} победил(а).",
]
HOLD = [
    "🗿 {v} выдерживает все {n} попыток с каменным лицом. Железная выдержка! "
    "{t} в отчаянии ломает перо.",
]
RULES = ("Щекотун ищет слабые места жертвы. Оба тайно жмут зону: щекотун — где щекотать, "
         f"жертва — что прикрыть. По реакции ищи слабые места. Сломал покерфейс за {MAX_TICKLES} "
         "попыток — победа щекотуна, иначе — жертвы. Жертва видит свои слабые места кнопкой 🤫")

router = Router()


def other(side: str) -> str:
    return V if side == T else T


def new_game(a: dict, b: dict | None = None, stake: str | None = None) -> dict:
    zones = random.sample(range(len(ZONES)), WEAK_SPOTS + MEDIUM_SPOTS)
    sens = [0] * len(ZONES)
    for z in zones[:WEAK_SPOTS]:
        sens[z] = 2
    for z in zones[WEAK_SPOTS:]:
        sens[z] = 1
    return {"type": "tickle", T: a, V: b, "stake": stake, "sens": sens,
            "poker": POKER_MAX, "tries": 0, "history": [], "aim": None, "cover": None,
            "log": "", "finished": False, "winner": None}


def name_of(game: dict, side: str) -> str:
    p = game[side]
    return html.escape(p["name"]) if p else "<i>ожидаем жертву…</i>"


def poker_bar(value: int) -> str:
    full = -(-value // 10)
    return "🟦" * full + "⬜" * (10 - full)


def render_text(game: dict) -> str:
    t, v = name_of(game, T), name_of(game, V)
    parts = [
        "🪶 <b>Щекотка пером</b>" + ("" if game["finished"] else
                                     f" · попытка {game['tries'] + 1}/{MAX_TICKLES}"),
        f"🪶 Щекочет: {t}\n🙈 Терпит: {v}\n\n😐 Покерфейс {game['poker']}/{POKER_MAX}\n{poker_bar(game['poker'])}",
    ]
    if game["history"]:
        parts.append("Проверено: " + ", ".join(f"{ZONES[z][1]} {TIER_ICON[r]}" for z, r in game["history"]))
    if game["log"]:
        parts.append(game["log"])

    if game["finished"]:
        w = game["winner"]
        weak = ", ".join(ZONES[i][1] for i, s in enumerate(game["sens"]) if s == 2)
        parts.append(f"🔍 Слабые места были: <b>{weak}</b>")
        parts.append(f"🏆 Победитель: <b>{name_of(game, w)}</b>")
        stake = stake_text(game, name_of(game, w), name_of(game, other(w)))
    else:
        aim = "✅ место выбрано" if game["aim"] is not None else "⏳ выбирает, где щекотать"
        cover = "✅ защита выбрана" if game["cover"] is not None else "⏳ выбирает, что прикрыть"
        parts.append(f"🪶 {t} — {aim}\n🙈 {v} — {cover}")
        stake = stake_text(game)
    if stake:
        parts.append(stake)
    return "\n\n".join(parts)


def keyboard(game: dict, creator_id: int) -> InlineKeyboardMarkup:
    if game["finished"]:
        return finished_keyboard(f"f:{creator_id}:again")
    pre = f"f:{creator_id}:"
    buttons = [InlineKeyboardButton(text=z[0], callback_data=pre + str(i)) for i, z in enumerate(ZONES)]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([
        InlineKeyboardButton(text="🤫 Мои слабые места", callback_data=pre + "spots"),
        InlineKeyboardButton(text="📖 Правила", callback_data=pre + "help"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def redraw(bot: Bot, gid: str, game: dict, creator_id: int) -> None:
    await edit(bot, gid, render_text(game), keyboard(game, creator_id))


def resolve(game: dict) -> None:
    aim, cover = game["aim"], game["cover"]
    game["aim"] = game["cover"] = None
    game["tries"] += 1
    fmt = {"t": name_of(game, T), "v": name_of(game, V), "z": ZONES[aim][2],
           "z_cap": ZONES[aim][1].capitalize(), "n": MAX_TICKLES}
    head = f"🪶 {fmt['t']} щекочет {ZONES[aim][2]}"

    if aim == cover:
        game["history"].append((aim, "block"))
        text = random.choice(BLOCK).format(**fmt)
    else:
        tier = game["sens"][aim]
        game["history"].append((aim, tier))
        game["poker"] = max(0, game["poker"] - random.randint(*EFFECT[tier]))
        text = random.choice(REACT[tier]).format(**fmt)

    if game["poker"] == 0:
        text += "\n\n" + random.choice(LAUGH).format(**fmt)
        game["finished"], game["winner"] = True, T
    elif game["tries"] >= MAX_TICKLES:
        text += "\n\n" + random.choice(HOLD).format(**fmt)
        game["finished"], game["winner"] = True, V
    game["log"] = f"{head}\n{text}"


@router.callback_query(F.inline_message_id, F.data.startswith("f:"))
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
            return await cb.answer("Пытка окончена 🪶")

        side, joined = identify(game, cb.from_user, T, V)
        if side is None:
            return await cb.answer("Это не твоя щекотка 🙂 Начни свою через @-упоминание бота",
                                   show_alert=True)

        if action == "spots":
            if side != V:
                return await cb.answer("Это секрет жертвы 🤫 Ищи сам(а)!", show_alert=True)
            if joined:
                storage.save_game(gid, game)
                await redraw(bot, gid, game, creator_id)
            weak = ", ".join(ZONES[i][1] for i, s in enumerate(game["sens"]) if s == 2)
            mid = ", ".join(ZONES[i][1] for i, s in enumerate(game["sens"]) if s == 1)
            return await cb.answer(f"🤫 Твои слабые места: {weak}\n😬 Чуть щекотно: {mid}\n"
                                   "Остальное — пофиг. Прикрывай с умом!", show_alert=True)

        zone = int(action)
        if side == T:
            if game["aim"] is not None:
                return await cb.answer("Место уже выбрано, ждём жертву")
            game["aim"] = zone
            answer = f"🪶 Щекочешь: {ZONES[zone][2]}"
        else:
            if game["cover"] is not None:
                return await cb.answer("Защита уже выбрана, ждём щекотуна")
            game["cover"] = zone
            answer = f"🛡 Прикрываешь: {ZONES[zone][2]}"
            if joined:
                answer = "Ты — жертва 🙈 Глянь свои слабые места кнопкой 🤫\n" + answer

        if game["aim"] is not None and game["cover"] is not None:
            resolve(game)
            answer += " — щекочем!"
        storage.save_game(gid, game)
        await redraw(bot, gid, game, creator_id)
    await cb.answer(answer, show_alert=joined)


async def rematch(cb: CallbackQuery, bot: Bot, gid: str, game: dict):
    if not game["finished"]:
        return await cb.answer("Реванш уже идёт!")
    if cb.from_user.id not in {game[T]["id"], game[V]["id"] if game[V] else None}:
        return await cb.answer("Реванш могут начать только игроки", show_alert=True)
    # меняемся ролями: жертва теперь щекочет
    new = new_game(game[V], game[T], game.get("stake"))
    storage.save_game(gid, new)
    await redraw(bot, gid, new, new[T]["id"])
    await cb.answer("Роли поменялись! Теперь мстим 🪶")
