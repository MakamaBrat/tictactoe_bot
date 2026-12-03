"""Точка входа для Vercel: Telegram присылает сюда обновления (webhook).

URL функции: https://<проект>.vercel.app/api/webhook
Нужные переменные окружения (Vercel → Settings → Environment Variables):
  BOT_TOKEN       — токен от @BotFather
  WEBHOOK_SECRET  — любая длинная случайная строка (тот же секрет передаётся в set_webhook.py)
  UPSTASH_REDIS_REST_URL / UPSTASH_REDIS_REST_TOKEN (или KV_REST_API_URL / KV_REST_API_TOKEN)
                  — появляются сами при подключении Upstash Redis во вкладке Storage
"""

import asyncio
import json
import logging
import os
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

# модули бота лежат в корне проекта
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram.types import Update  # noqa: E402

import bot as bot_app  # noqa: E402

logging.basicConfig(level=logging.INFO)
dp = bot_app.create_dispatcher()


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

        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
            asyncio.run(process_update(data))
        except Exception:
            # всё равно отвечаем 200, иначе Telegram будет бесконечно слать то же обновление
            logging.exception("Ошибка при обработке обновления")
        self._reply(200, "ok")

    def do_GET(self):
        self._reply(200, "Бот работает. Telegram шлёт сюда обновления методом POST.")

    def _reply(self, code: int, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
