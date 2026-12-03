"""Точка входа для Vercel: Telegram присылает сюда обновления (webhook).

URL функции: https://<проект>.vercel.app/api/webhook
Нужные переменные окружения (Vercel → Settings → Environment Variables):
  BOT_TOKEN       — токен от @BotFather
  WEBHOOK_SECRET  — любая длинная случайная строка (тот же секрет передаётся в setWebhook)
  база Redis      — появляется сама при подключении во вкладке Storage:
                    KV_REST_API_URL + KV_REST_API_TOKEN, UPSTASH_REDIS_REST_URL + _TOKEN,
                    или REDIS_URL / KV_URL

Если открыть адрес в браузере (GET), бот покажет, каких настроек не хватает.
"""

import asyncio
import json
import logging
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler
from pathlib import Path

# модули бота лежат в корне проекта
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
logging.basicConfig(level=logging.INFO)

# Не падаем при запуске, а запоминаем ошибку — чтобы показать её в браузере.
STARTUP_ERROR = None
try:
    from aiogram.types import Update

    import bot as bot_app

    dp = bot_app.create_dispatcher()
except Exception as e:  # noqa: BLE001
    STARTUP_ERROR = f"{type(e).__name__}: {e}"
    logging.error("Бот не запустился:\n%s", traceback.format_exc())

def redis_var_names() -> list[str]:
    """Названия (не значения!) переменных, похожих на настройки Redis."""
    return sorted(n for n in os.environ if ("REDIS" in n or "KV_" in n or n.startswith("KV")) and os.environ[n])


def checks() -> list[tuple[str, bool, str]]:
    redis = redis_var_names()
    return [
        ("BOT_TOKEN", bool(os.getenv("BOT_TOKEN")), ""),
        ("WEBHOOK_SECRET", bool(os.getenv("WEBHOOK_SECRET")), ""),
        ("база Redis", bool(redis), f" (переменные: {', '.join(redis)})" if redis else ""),
    ]


def diagnostics() -> str:
    lines = [f"{'✅' if ok else '❌'} {title}{extra}" for title, ok, extra in checks()]
    if STARTUP_ERROR:
        lines.append(f"\n❌ Ошибка запуска: {STARTUP_ERROR}")
    else:
        import common
        lines.append(f"✅ хранилище: {type(common.storage).__name__}")
    return "\n".join(lines)


async def process_update(data: dict) -> None:
    tg = bot_app.create_bot()
    try:
        update = Update.model_validate(data, context={"bot": tg})
        await dp.feed_update(tg, update)
    finally:
        await tg.session.close()


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        secret = os.getenv("WEBHOOK_SECRET", "")
        if not secret:
            return self._reply(500, "WEBHOOK_SECRET is not set")
        if self.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
            return self._reply(403, "forbidden")
        if STARTUP_ERROR:
            return self._reply(500, f"startup error: {STARTUP_ERROR}")

        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
            asyncio.run(process_update(data))
        except Exception:
            # всё равно отвечаем 200, иначе Telegram будет бесконечно слать то же обновление
            logging.exception("Ошибка при обработке обновления")
        self._reply(200, "ok")

    def do_GET(self):
        ok = STARTUP_ERROR is None and all(passed for _, passed, _ in checks())
        head = ("Бот работает. Telegram шлёт сюда обновления методом POST." if ok
                else "Бот не готов — чего-то не хватает:")
        self._reply(200 if ok else 500, f"{head}\n\n{diagnostics()}")

    def _reply(self, code: int, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
