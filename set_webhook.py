"""Подключить бота к Vercel (запускать у себя на компьютере).

  python set_webhook.py https://<проект>.vercel.app   — включить webhook
  python set_webhook.py --info                        — посмотреть статус и последнюю ошибку
  python set_webhook.py --delete                      — выключить webhook (для локального запуска)

BOT_TOKEN и WEBHOOK_SECRET берутся из .env или переменных окружения —
WEBHOOK_SECRET должен совпадать с тем, что записан в Vercel.
"""

import asyncio
import os
import sys

import common  # noqa: F401  — подхватывает .env
from bot import create_bot


async def main(args: list[str]) -> None:
    bot = create_bot()
    try:
        if not args or args[0] == "--info":
            info = await bot.get_webhook_info()
            print(f"URL: {info.url or '— (webhook выключен)'}")
            print(f"Ожидают обработки: {info.pending_update_count}")
            if info.last_error_message:
                print(f"Последняя ошибка: {info.last_error_message}")
        elif args[0] == "--delete":
            await bot.delete_webhook(drop_pending_updates=True)
            print("Webhook выключен. Теперь можно запускать локально: python bot.py")
        else:
            secret = os.getenv("WEBHOOK_SECRET")
            if not secret:
                raise SystemExit("Нет WEBHOOK_SECRET в .env — впиши тот же, что в Vercel")
            url = args[0].rstrip("/")
            if not url.endswith("/api/webhook"):
                url += "/api/webhook"
            await bot.set_webhook(
                url,
                secret_token=secret,
                allowed_updates=["message", "inline_query", "callback_query"],
                drop_pending_updates=True,
            )
            me = await bot.me()
            print(f"Готово! @{me.username} теперь работает через {url}")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
