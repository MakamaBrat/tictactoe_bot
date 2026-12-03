"""
Inline-бот с играми на двоих для Telegram: «Крестики-нолики», «Дуэль» и «Воздушный бой».
Во все игры можно играть на ставку.

Как играть: в любом чате набери @имя_бота и выбери игру.
Отправивший ходит первым, первый другой человек, нажавший на игру, становится соперником.
"""

import asyncio
import html
import logging
import os

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
)

import air_battle
import bomb
import duel
import roulette
import rps
import tickle
import tictactoe
from common import BASE_DIR, STAKE_MAX_LEN, STAKE_PRESETS, locks, short_name, storage

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot):
    me = await bot.me()
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="👫 Играть с другом", switch_inline_query=""),
    ]])
    await message.answer(
        "Привет! Я бот для игр на двоих прямо в чате:\n"
        "❌⭕ <b>Крестики-нолики</b>\n"
        "⚔️ <b>Воздушный бой</b> — бросай кубик и сбивай самолёты соперника\n"
        "🔫 <b>Дуэль</b> — стреляйте друг в друга по очереди, кто первым умрёт — проиграл\n"
        "🎰 <b>Русская рулетка</b> — один патрон, жмите на курок по очереди\n"
        "✊ <b>Камень-ножницы-бумага</b> — проигравший раунд получает наказание\n"
        "🪶 <b>Щекотка пером</b> — ищи слабые места, пока жертва держит покерфейс\n"
        "💣 <b>Бомба</b> — режьте провода, один взрывает, один спасает\n\n"
        "🎯 Можно играть на ставку: пупок, обнимашки, мостик, щекотка или своя — "
        "напиши её после имени бота\n\n"
        f"Напиши <code>@{me.username}</code> в любом чате и выбери игру, "
        "или нажми кнопку ниже 👇",
        reply_markup=kb,
    )


# ключ в callback_data -> (модуль игры, название, описание в меню)
GAMES = {
    "t": (tictactoe, "❌⭕ Крестики-нолики", "Без ставки. Свою ставку можно написать после @бота"),
    "d": (duel, "🔫 Дуэль", "Стреляйте друг в друга по очереди, бот смачно комментирует раны"),
    "u": (roulette, "🎰 Русская рулетка", "Один патрон из шести. Жмите на курок по очереди"),
    "k": (rps, "✊ Камень-ножницы-бумага", "Проигравший раунд получает наказание: щелбан, щекотка…"),
    "f": (tickle, "🪶 Щекотка пером", "Ищи слабые места жертвы, пока она держит покерфейс"),
    "w": (bomb, "💣 Бомба", "Режьте провода по очереди: один взрывает, один спасает"),
    "a": (air_battle, "⚔️ Воздушный бой", "Бросай кубик и сбивай самолёты соперника"),
}


def game_result(key: str, me: dict) -> InlineQueryResultArticle:
    module, title, description = GAMES[key]
    game = module.new_game(me)
    markup = (tictactoe.board_keyboard(None, me["id"]) if module is tictactoe
              else module.keyboard(game, me["id"]))
    return InlineQueryResultArticle(
        id=f"game-{key}",
        title=title,
        description=description,
        input_message_content=InputTextMessageContent(
            message_text=module.render_text(game), parse_mode=ParseMode.HTML),
        reply_markup=markup,
    )


def stake_result(me: dict, stake: str) -> InlineQueryResultArticle:
    """Игра на ставку: в чат уходит сообщение со ставкой и кнопками выбора игры."""
    code = storage.save_stake(stake)
    text = (f"🎯 <b>Игра на ставку</b>\n\nНа кону: <b>{html.escape(stake)}</b>\n\n"
            f"{html.escape(me['name'])} выбирает игру 👇")
    buttons = [InlineKeyboardButton(text=title, callback_data=f"s:{me['id']}:{code}:{key}")
               for key, (_, title, _) in GAMES.items()]
    kb = InlineKeyboardMarkup(inline_keyboard=[buttons[i:i + 2] for i in range(0, len(buttons), 2)])
    return InlineQueryResultArticle(
        id=f"stake-{code}",
        title=f"🎯 Ставка: {stake}",
        description="Проигравший должен победителю. Игру выберешь кнопкой",
        input_message_content=InputTextMessageContent(message_text=text, parse_mode=ParseMode.HTML),
        reply_markup=kb,
    )


@router.inline_query()
async def inline_games(query: InlineQuery):
    user = query.from_user
    name = short_name(user)
    storage.save_name(user.id, name)
    me = {"id": user.id, "name": name}

    text = " ".join(query.query.split())[:STAKE_MAX_LEN]
    if text:
        # своя ставка + подходящие готовые варианты
        presets = [p for p in STAKE_PRESETS if text.lower() in p.lower() and p != text]
        results = [stake_result(me, text)] + [stake_result(me, p) for p in presets]
    else:
        results = [game_result(key, me) for key in GAMES]
        results += [stake_result(me, p) for p in STAKE_PRESETS]
    await query.answer(results[:50], cache_time=1, is_personal=True)


@router.callback_query(F.inline_message_id, F.data.startswith("s:"))
async def on_pick_game(cb: CallbackQuery, bot: Bot):
    gid = cb.inline_message_id
    _, creator_raw, code, key = cb.data.split(":")
    creator_id = int(creator_raw)
    creator_name = storage.get_name(creator_id) or "Игрок"
    if cb.from_user.id != creator_id:
        return await cb.answer(f"Игру выбирает {creator_name}. Жми, когда она начнётся 😉")

    async with locks[gid]:
        if storage.get_game(gid) is not None:
            return await cb.answer("Игра уже выбрана")
        stake = storage.get_stake(code)
        module, title, _ = GAMES[key]
        game = module.new_game({"id": creator_id, "name": creator_name}, None, stake)
        storage.save_game(gid, game)
        await module.redraw(bot, gid, game, creator_id)
    await cb.answer(f"{title}! Ждём соперника")


def load_token() -> str:
    token = os.getenv("BOT_TOKEN")
    env_file = BASE_DIR / ".env"
    if not token and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("BOT_TOKEN="):
                token = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not token:
        raise SystemExit("Не найден BOT_TOKEN. Создайте файл .env с BOT_TOKEN=... (см. .env.example)")
    return token


async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(load_token(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_routers(router, tictactoe.router, air_battle.router, duel.router,
                       roulette.router, rps.router, bomb.router, tickle.router)
    me = await bot.me()
    logging.info("Бот @%s запущен", me.username)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
