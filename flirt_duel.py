"""«Флирт-дуэль» 18+ — та же дуэль (duel.py), но с водяными пистолетами и флиртом.

Кнопки и логика общие с дуэлью, режим хранится в игре (game["flirt"]),
а в кнопках у неё свой префикс «dl:». Нажатия обрабатывает роутер duel.py.
"""

import duel

keyboard = duel.keyboard
render_text = duel.render_text
redraw = duel.redraw


def new_game(a: dict, b: dict | None = None, stake: str | None = None) -> dict:
    return duel.new_game(a, b, stake, flirt=True)
