"""«Дуэль» — перестрелка на двоих.

Каждый раунд один стреляет, другой защищается. Оба тайно выбирают часть тела
на «человечке» из кнопок: стрелок — куда целится, защитник — что прикрывает.
Угадал защитник — пуля в броню. Не угадал — бот смачно комментирует ранение.
Потом роли меняются. У каждого 100 HP, кто первым помер — проиграл.
"""

import html
import math
import random

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from common import edit, finished_keyboard, identify, locks, stake_text, storage

A, B = "a", "b"   # a — создатель, стреляет первым
HP_MAX = 100
MISS_CHANCE = 0.12
CRIT_CHANCE = 0.15
EMPTY_BTN = "⠀"

# индекс: (кнопка, именительный падеж, винительный падеж, урон от–до)
PARTS = [
    ("🙂 Голова", "голова", "голову", (35, 55)),
    ("💪 Л.рука", "левая рука", "левую руку", (10, 16)),
    ("👕 Грудь", "грудь", "грудь", (22, 32)),
    ("П.рука 💪", "правая рука", "правую руку", (10, 16)),
    ("🔘 Живот", "живот", "живот", (18, 28)),
    ("🍒 Пах", "пах", "пах", (20, 30)),
    ("🦵 Л.нога", "левая нога", "левую ногу", (12, 18)),
    ("П.нога 🦵", "правая нога", "правую ногу", (12, 18)),
]
# раскладка кнопок «человечком»; None — пустая кнопка
LAYOUT = [
    [None, 0, None],
    [1, 2, 3],
    [None, 4, None],
    [None, 5, None],
    [6, None, 7],
]

# {s} — стрелок, {v} — жертва
HIT = {
    0: ["Пуля входит {v} точно в лоб и выходит через затылок вместе с половиной мыслей. Мозги на стене складываются в слово «зря».",
        "{s} сносит {v} кусок черепа. Скальп улетает как парик на ветру, {v} пытается поймать его обратно.",
        "Выстрел в челюсть: зубы {v} разлетаются как попкорн, язык теперь болтается сам по себе.",
        "Пуля прошивает {v} щёку насквозь. Теперь {v} может свистеть, не открывая рта."],
    1: ["Левая рука {v} превращается в фарш по локоть. Пальцы ещё шевелятся, но уже где-то на полу.",
        "{s} отстреливает {v} пару пальцев. Показывать «окей» больше не получится.",
        "Пуля дробит {v} плечо, рука повисает как мокрая тряпка и брызгает на всех вокруг."],
    2: ["Грудь {v} принимает пулю, рёбра хрустят как чипсы. Из дырки со свистом выходит воздух.",
        "{s} попадает {v} в грудак. Кровь фонтаном, {v} кашляет красным прямо на зрителей.",
        "Пуля застревает у {v} между рёбер. Каждый вдох теперь звучит как старая гармошка."],
    3: ["Правая рука {v} разрывается в клочья — ни выстрелить, ни поковыряться в носу.",
        "{s} простреливает {v} ладонь насквозь. Через дырку теперь видно, как {s} ухмыляется.",
        "Кисть {v} висит на одной жилке и болтается при каждом движении."],
    4: ["Пуля дырявит {v} живот, кишки радостно выглядывают наружу посмотреть, кто стрелял.",
        "{s} попадает {v} прямо в пупок. Пупок теперь сквозной, через него дует.",
        "Живот {v} лопается как переспелый арбуз. Утренний завтрак снова на свежем воздухе."],
    5: ["Прямо в пах. {v} издаёт звук, который слышат только собаки, и складывается пополам.",
        "{s} бьёт ниже пояса во всех смыслах. Род {v} официально прерван.",
        "Пуля в пах. Зрители в первом ряду синхронно морщатся и скрещивают ноги."],
    6: ["Левое колено {v} разлетается в кашу, нога гнётся теперь в обе стороны.",
        "{s} простреливает {v} бедро. Кровь хлещет в сапог, {v} хлюпает при каждом шаге.",
        "Пуля отрывает {v} пару пальцев на ноге. Пинаться будет уже не так стильно."],
    7: ["Правая голень {v} хрустит, кость торчит наружу как зубочистка из бутерброда.",
        "{s} попадает {v} в пятку. {v} скачет на одной ноге и орёт на весь чат.",
        "Пуля выбивает {v} коленную чашечку, та улетает куда-то в кусты."],
}
BLOCK = [
    "{v} подставляет железку под {part} — пуля звонко рикошетит и улетает в закат. {s} матерится.",
    "{s} целится в {part}, но {v} будто читает мысли: пуля вязнет в броне. Ни царапины.",
    "Дзынь! Пуля в {part} отскакивает от щита {v}. {s} в шоке смотрит на свой револьвер.",
]
MISS = [
    "{s} жмёт на спуск... и пуля улетает в молоко. Где-то вдали падает голубь.",
    "{s} промахивается так сильно, что {v} даже не моргает. Позорище.",
    "Осечка! Револьвер {s} щёлкает вхолостую. {v} нагло улыбается.",
]
CRIT = [
    "💢 КРИТ! Пуля разрывная — ошмётки по всей округе.",
    "💢 КРИТ! Прямо в нерв — {v} визжит как сигнализация.",
]
DEATH = [
    "💀 {v} падает лицом в грязь и больше не встаёт. Земля пухом, ну или как получится.",
    "💀 {v} дёргается в последний раз и затихает. Гробовщик уже снимает мерку.",
    "💀 От {v} остаётся только лужа и неловкое молчание. {s} сдувает дым со ствола.",
]
RULES = ("Раунд: один стреляет, другой защищается. Оба тайно жмут часть тела: "
         "стрелок — куда целится, защитник — что прикрывает. Угадал — блок. "
         "Потом роли меняются. 100 HP, кто первым умер — проиграл.")

router = Router()


def other(side: str) -> str:
    return B if side == A else A


def new_game(a: dict, b: dict | None = None, stake: str | None = None) -> dict:
    return {"type": "duel", A: a, B: b, "stake": stake, "hp": {A: HP_MAX, B: HP_MAX},
            "wounds": {A: [], B: []}, "shooter": A, "aim": None, "block": None,
            "round": 1, "log": "", "finished": False, "winner": None}


# ---------------------------------------------------------------- отрисовка
def name_of(game: dict, side: str) -> str:
    p = game[side]
    return html.escape(p["name"]) if p else "<i>ожидаем соперника…</i>"


def hp_bar(hp: int) -> str:
    full = math.ceil(hp / 10)
    color = "🟩" if hp > 50 else "🟨" if hp > 25 else "🟥"
    return color * full + "⬛" * (10 - full)


def fighter(game: dict, side: str) -> str:
    hp = game["hp"][side]
    icon = "💀" if hp <= 0 else "🤠"
    line = f"{icon} {name_of(game, side)}  ❤️ {hp}\n{hp_bar(hp)}"
    if game["wounds"][side]:
        wounds = ", ".join(dict.fromkeys(PARTS[i][1] for i in game["wounds"][side]))
        line += f"\n🩸 {wounds}"
    return line


def render_text(game: dict) -> str:
    title = "🔫 <b>Дуэль</b>" + ("" if game["finished"] else f" · раунд {game['round']}")
    parts = [title, f"{fighter(game, A)}\n\nvs.\n\n{fighter(game, B)}"]
    if game["log"]:
        parts.append(game["log"])
    if game["finished"]:
        w = game["winner"]
        parts.append(f"🏆 Победитель: <b>{name_of(game, w)}</b>")
        stake = stake_text(game, name_of(game, w), name_of(game, other(w)))
        if stake:
            parts.append(stake)
    else:
        stake = stake_text(game)
        if stake:
            parts.append(stake)
        s, d = game["shooter"], other(game["shooter"])
        aim = "✅ цель выбрана" if game["aim"] is not None else "⏳ выбирает, куда стрелять"
        block = "✅ защита выбрана" if game["block"] is not None else "⏳ выбирает, что прикрыть"
        parts.append(f"🔫 Стреляет {name_of(game, s)} — {aim}\n"
                     f"🛡 Защищается {name_of(game, d)} — {block}")
    return "\n\n".join(parts)


def keyboard(game: dict, creator_id: int) -> InlineKeyboardMarkup:
    if game["finished"]:
        return finished_keyboard(f"d:{creator_id}:again")
    pre = f"d:{creator_id}:"
    rows = []
    for layout_row in LAYOUT:
        rows.append([
            InlineKeyboardButton(text=EMPTY_BTN, callback_data=pre + "n") if i is None
            else InlineKeyboardButton(text=PARTS[i][0], callback_data=pre + str(i))
            for i in layout_row
        ])
    rows.append([InlineKeyboardButton(text="📖 Правила", callback_data=pre + "help")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def redraw(bot: Bot, gid: str, game: dict, creator_id: int) -> None:
    await edit(bot, gid, render_text(game), keyboard(game, creator_id))


# ---------------------------------------------------------------- логика раунда
def resolve(game: dict) -> None:
    s, v = game["shooter"], other(game["shooter"])
    aim, block = game["aim"], game["block"]
    names = {"s": name_of(game, s), "v": name_of(game, v), "part": PARTS[aim][2]}
    header = (f"🎯 {names['s']} целится в {PARTS[aim][2]}\n"
              f"🛡 {names['v']} прикрывает {PARTS[block][2]}")

    if aim == block:
        text = random.choice(BLOCK).format(**names)
    elif random.random() < MISS_CHANCE:
        text = random.choice(MISS).format(**names)
    else:
        dmg = random.randint(*PARTS[aim][3])
        text = random.choice(HIT[aim]).format(**names)
        if random.random() < CRIT_CHANCE:
            dmg = int(dmg * 1.5)
            text += "\n" + random.choice(CRIT).format(**names)
        game["hp"][v] = max(0, game["hp"][v] - dmg)
        game["wounds"][v].append(aim)
        text += f"\n<b>−{dmg} HP</b>"
        if game["hp"][v] == 0:
            text += "\n\n" + random.choice(DEATH).format(**names)
            game["finished"], game["winner"] = True, s

    game["log"] = f"{header}\n\n{text}"
    game["aim"] = game["block"] = None
    if not game["finished"]:
        game["shooter"] = v
        game["round"] += 1


@router.callback_query(F.inline_message_id, F.data.startswith("d:"))
async def on_action(cb: CallbackQuery, bot: Bot):
    gid = cb.inline_message_id
    _, creator_raw, action = cb.data.split(":")
    creator_id = int(creator_raw)

    if action == "help":
        return await cb.answer(RULES, show_alert=True)
    if action == "n":
        return await cb.answer()

    async with locks[gid]:
        game = storage.get_game(gid)
        if game is None:
            game = new_game({"id": creator_id, "name": storage.get_name(creator_id) or "Игрок"})

        if action == "again":
            return await rematch(cb, bot, gid, game)
        if game["finished"]:
            return await cb.answer("Дуэль окончена, тут уже некого спасать")

        side, joined = identify(game, cb.from_user, A, B)
        if side is None:
            return await cb.answer("Это не твоя дуэль 🙂 Вызови кого-нибудь сам через @-упоминание бота",
                                   show_alert=True)

        part = int(action)
        if side == game["shooter"]:
            if game["aim"] is not None:
                return await cb.answer("Цель уже выбрана, ждём защиту соперника")
            game["aim"] = part
            answer = f"🎯 Цель: {PARTS[part][1]}"
        else:
            if game["block"] is not None:
                return await cb.answer("Защита уже выбрана, ждём выстрела")
            game["block"] = part
            answer = f"🛡 Прикрываешь: {PARTS[part][2]}"
        if joined:
            answer = "Вызов принят! " + answer

        if game["aim"] is not None and game["block"] is not None:
            resolve(game)
            answer += " — выстрел!"

        storage.save_game(gid, game)
        await redraw(bot, gid, game, creator_id)
    await cb.answer(answer)


async def rematch(cb: CallbackQuery, bot: Bot, gid: str, game: dict):
    if not game["finished"]:
        return await cb.answer("Реванш уже идёт!")
    if cb.from_user.id not in {game[A]["id"], game[B]["id"] if game[B] else None}:
        return await cb.answer("Реванш могут начать только дуэлянты", show_alert=True)
    # первым теперь стреляет тот, кто стрелял вторым
    new = new_game(game[B], game[A], game.get("stake"))
    storage.save_game(gid, new)
    await redraw(bot, gid, new, new[A]["id"])
    await cb.answer("Новая дуэль! Заряжай")
