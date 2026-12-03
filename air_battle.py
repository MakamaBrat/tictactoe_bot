"""«Воздушный бой» — кубиковая игра на двоих.

У каждого игрока 3 самолёта, стоящие напротив самолётов соперника (3 ряда).
В свой ход игрок бросает кубик и продлевает лазер одного из своих самолётов
на выпавшее число клеток. Лазер, прошедший всё поле (FIELD клеток), сбивает
самолёт соперника в этом ряду — ряд считается разыгранным.
Кто первым собьёт 2 самолёта из 3, тот победил. Выпала 6 — бросаешь ещё раз.
"""

import html
import random

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from common import edit, finished_keyboard, identify, locks, stake_text, storage

FIELD = 10   # длина поля в клетках
LANES = 3
B, R = "b", "r"  # 🔵 сверху (ходит первым), 🔴 снизу
COLOR = {B: "🔵", R: "🔴"}
PLANE = {B: "🛩", R: "✈️"}
DICE = "⚀⚁⚂⚃⚄⚅"
KEYCAP = ["1️⃣", "2️⃣", "3️⃣"]
RULES = ("Брось кубик и выбери самолёт: его лазер вырастет на столько клеток. "
         f"Лазер прошёл все {FIELD} клеток — самолёт соперника в этом ряду сбит. "
         "Сбей 2 из 3 — победа! Шестёрка — бросаешь ещё раз.")

router = Router()


def other(side: str) -> str:
    return R if side == B else B


def new_game(blue: dict, red: dict | None = None, stake: str | None = None) -> dict:
    return {"type": "air", B: blue, R: red, "stake": stake,
            "laser": {B: [0] * LANES, R: [0] * LANES},
            "alive": {B: [True] * LANES, R: [True] * LANES},
            "turn": B, "roll": None, "finished": False, "winner": None, "log": ""}


def lane_open(game: dict, lane: int) -> bool:
    return game["alive"][B][lane] and game["alive"][R][lane]


# ---------------------------------------------------------------- отрисовка
def name_of(game: dict, side: str) -> str:
    p = game[side]
    return html.escape(p["name"]) if p else "<i>ожидаем соперника…</i>"


def player_line(game: dict, side: str) -> str:
    planes = PLANE[side] * sum(game["alive"][side]) or "💥"
    line = f"{COLOR[side]} {name_of(game, side)}  {planes}"
    if game["finished"]:
        return line
    return ("▶️" if game["turn"] == side else "⬜") + line


def render_field(game: dict) -> str:
    rows = [" ".join(PLANE[B] if game["alive"][B][i] else "💥" for i in range(LANES))]
    for k in range(FIELD):
        cells = []
        for i in range(LANES):
            # в разыгранном ряду рисуем только лазер того, кто сбил
            blue = k < game["laser"][B][i] and game["alive"][B][i]
            red = k >= FIELD - game["laser"][R][i] and game["alive"][R][i]
            cells.append("🟪" if blue and red else "🟦" if blue else "🟥" if red else "⬜")
        rows.append(" ".join(cells))
    rows.append(" ".join(PLANE[R] if game["alive"][R][i] else "💥" for i in range(LANES)))
    return "\n".join(rows)


def render_text(game: dict) -> str:
    parts = [
        "⚔️ <b>Воздушный бой</b>",
        f"{player_line(game, B)}\nvs.\n{player_line(game, R)}",
        render_field(game),
    ]
    if game["log"]:
        parts.append(game["log"])

    side = game["turn"]
    if game["finished"]:
        w = game["winner"]
        parts.append(f"🏆 Победа {COLOR[w]} {name_of(game, w)}!")
    elif game["roll"] is None:
        parts.append(f"🎲 {COLOR[side]} {name_of(game, side)}, бросай кубик!")
    else:
        roll = game["roll"]
        parts.append(f"🎲 Выпало {DICE[roll - 1]} <b>{roll}</b> — выбери, каким самолётом стрелять")

    if game["finished"]:
        w = game["winner"]
        stake = stake_text(game, name_of(game, w), name_of(game, other(w)))
    else:
        stake = stake_text(game)
    if stake:
        parts.append(stake)
    return "\n\n".join(parts)


def keyboard(game: dict, creator_id: int) -> InlineKeyboardMarkup:
    if game["finished"]:
        return finished_keyboard(f"a:{creator_id}:again")
    pre = f"a:{creator_id}:"
    rules_btn = InlineKeyboardButton(text="📖 Правила", callback_data=pre + "help")
    if game["roll"] is None:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎲 Бросить кубик", callback_data=pre + "roll")],
            [rules_btn],
        ])
    side = game["turn"]
    lanes = []
    for i in range(LANES):
        if lane_open(game, i):
            text = f"{KEYCAP[i]} {game['laser'][side][i]}/{FIELD}"
            lanes.append(InlineKeyboardButton(text=text, callback_data=pre + str(i)))
        else:
            lanes.append(InlineKeyboardButton(text="💥", callback_data=pre + "x"))
    return InlineKeyboardMarkup(inline_keyboard=[lanes, [rules_btn]])


async def redraw(bot: Bot, gid: str, game: dict, creator_id: int) -> None:
    await edit(bot, gid, render_text(game), keyboard(game, creator_id))


# ---------------------------------------------------------------- ходы
@router.callback_query(F.inline_message_id, F.data.startswith("a:"))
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
            return await cb.answer("Игра уже окончена")

        side, joined = identify(game, cb.from_user, B, R)
        if side is None:
            return await cb.answer("Это не ваша игра 🙂 Начните свою через @-упоминание бота",
                                   show_alert=True)
        if joined:
            storage.save_game(gid, game)
            await redraw(bot, gid, game, creator_id)

        if game["turn"] != side:
            return await cb.answer("Вы играете за 🔴. Ждём ход 🔵" if joined else "Сейчас не ваш ход ⏳")

        if action == "roll":
            if game["roll"] is not None:
                return await cb.answer("Кубик уже брошен — выбери самолёт")
            game["roll"] = random.randint(1, 6)
            answer = f"Выпало {game['roll']}!"
        elif action == "x":
            return await cb.answer("Этот ряд уже разыгран")
        else:
            if game["roll"] is None:
                return await cb.answer("Сначала брось кубик 🎲")
            answer = shoot(game, side, int(action))

        storage.save_game(gid, game)
        await redraw(bot, gid, game, creator_id)
    await cb.answer(answer)


def shoot(game: dict, side: str, lane: int) -> str:
    enemy = other(side)
    roll = game["roll"]
    who = f"{COLOR[side]} {name_of(game, side)}"
    game["laser"][side][lane] = min(FIELD, game["laser"][side][lane] + roll)
    length = game["laser"][side][lane]
    game["roll"] = None

    if length >= FIELD:
        game["alive"][enemy][lane] = False
        game["log"] = f"{who}: {DICE[roll - 1]} {roll} → ряд {lane + 1} — 💥 самолёт сбит!"
        answer = "💥 Сбил!"
        if sum(game["alive"][enemy]) <= LANES - 2:
            game["finished"], game["winner"] = True, side
            return "🏆 Победа!"
    else:
        game["log"] = f"{who}: {DICE[roll - 1]} {roll} → ряд {lane + 1} ({length}/{FIELD})"
        answer = f"Лазер: {length}/{FIELD}"

    if roll == 6:
        game["log"] += "\nШестёрка — бросает ещё раз!"
        answer += " Шестёрка — бросай ещё!"
    else:
        game["turn"] = enemy
    return answer


async def rematch(cb: CallbackQuery, bot: Bot, gid: str, game: dict):
    if not game["finished"]:
        return await cb.answer("Реванш уже начался!")
    if cb.from_user.id not in {game[B]["id"], game[R]["id"] if game[R] else None}:
        return await cb.answer("Реванш могут начать только игроки этой партии", show_alert=True)
    # меняемся сторонами: кто был 🔴, теперь ходит первым за 🔵
    new = new_game(game[R], game[B], game.get("stake"))
    storage.save_game(gid, new)
    await redraw(bot, gid, new, new[B]["id"])
    await cb.answer("Новая партия! 🔵 ходит первым")
