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

import fatality
import weapons
from common import edit, finished_keyboard, game_id, identify, locks, stake_text, storage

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
    # 8 — кнопки нет (попа входит в «Пах»), запись оставлена для уже начатых партий
    ("🍑 Попа", "попа", "попу", (14, 22)),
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
    8: ["Пуля входит {v} в ягодицу. Сидеть теперь {v} будет только на одной половинке.",
        "{s} простреливает {v} попу навылет. Дырок там теперь на одну больше, чем задумано природой.",
        "Пуля застревает у {v} в заднице. {v} орёт так, что в соседнем селе крестятся."],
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

# ---------------------------------------------------------------- 💦 флирт-дуэль (18+)
# Водяные пистолеты вместо настоящих: без крови, игриво и с намёками.
FLIRT_HIT = {
    0: ["Струя прямо в лицо! {v} отплёвывается, но уголки губ выдают — понравилось 😏",
        "{s} метко попадает {v} в лоб и посылает воздушный поцелуй. {v} делает вид, что злится 😤💋",
        "Вода стекает по волосам {v}. Мокрый вид {v} так идёт, что {s} забывает перезарядиться 🙈"],
    1: ["Струя по руке — {v} роняет пистолет и игриво грозит пальчиком ☝️",
        "{s} попадает {v} в плечо, мокрая ткань липнет к коже. {v} показывает язык 😛"],
    2: ["Струя попадает {v} прямо в грудь — футболка мгновенно промокает, и соски предательски "
        "проступают сквозь ткань. {v} краснеет и прикрывается руками 🙈",
        "Мокрое пятно на груди {v} растёт, соски недвусмысленно проступают. {s} забывает, куда целился 😳",
        "{v} ахает от холодной воды на груди — соски тут же реагируют, а щёки заливаются краской 💦"],
    3: ["Мокрый рукав облепляет руку {v}. {v} медленно его закатывает, глядя {s} прямо в глаза 😏",
        "{s} попадает {v} в ладонь — {v} стряхивает капли прямо в лицо {s}. Квиты 😜"],
    4: ["Струя попадает {v} точно в пупок 🎯 Мокрая футболка облепляет животик, и {s} откровенно залипает 😏",
        "Холодная вода стекает по животу {v} — {v} втягивает его с тихим «ах», по коже бегут мурашки 💦",
        "{v} приподнимает мокрую футболку, чтобы выжать, — на секунду мелькает голый животик. "
        "{s} забывает, как дышать 😳",
        "Струя щекочет {v} живот — {v} визжит, хихикает и сгибается пополам. Покерфейс потерян 😆",
        "{s} целится в пупок и попадает. «Снайпер…» — мурлычет {v}, медленно стряхивая капли с живота 😼",
        # удар струёй: перехват дыхания, слюна
        "Мощная струя бьёт {v} точно в живот — {v} сгибается пополам, дыхание перехватывает, "
        "с губ срывается капелька слюны. «Нечестно…» — сипло выдыхает {v} 😵‍💫",
        "Бах — струя в упор в солнышко! {v} хватает ртом воздух, вытирает слюну с подбородка "
        "и смотрит на {s} с обидой и восхищением одновременно 🥴",
        "Струя врезается {v} в пресс, {v} охает и складывается. Пару секунд только сбитое дыхание "
        "и тоненькая ниточка слюны… «Ещё раз так сделаешь — поцелую» 😤💋"],
    # пах (спереди) — завуалированно и мило: мокрые шорты, бельё, «слишком чувствительно»
    5: ["Струя ниже пояса — мокрые шорты {v} просвечивают, и становится видно бельё с котиками 🐱 "
        "{v} заливается краской: «Не смотри!»",
        "{s} попадает ниже пояса. {v} прикрывается ладошками и пищит: "
        "«Это было ниже пояса… в прямом смысле!» 🙈",
        "Из-под мокрых шорт {v} выглядывает резинка белья в сердечках 💕 "
        "{s} делает вид, что ничего не заметил(а), но улыбается до ушей 😇",
        "Мокрые светлые шорты {v} становятся почти прозрачными — сквозь них проступает тонкое кружево 🤍 "
        "{s} резко находит потолок очень интересным 😇",
        "Сквозь намокшую ткань у {v} проглядывает кружевное бельё с крошечным бантиком спереди 🎀 "
        "«Ну и что ты там разглядываешь?» — смущённо фыркает {v} 😳",
        "Ай! Струя бьёт ниже пояса — {v} подскакивает, сводит коленки и шепчет: "
        "«Туда нельзя… это слишком чувствительно» 🥺",
        "Холодная вода ниже пояса — {v} вздрагивает всем телом и тихо охает. "
        "«Предупреждать надо!» — краснеет {v} до самых ушей 😳",
        "Мокрая ткань облепляет бёдра {v}, повторяя каждый изгиб. {s} громко сглатывает и роняет пистолет 😏",
        "Струя ниже пояса! {v} отпрыгивает, а на шортах расплывается пятно в форме сердечка. "
        "«Это знак», — подмигивает {s} 😏"],
    # попа — игриво и мило
    8: ["Струя прямо по попе! {v} подпрыгивает с визгом, на шортах остаётся мокрый отпечаток. "
        "«Ты специально!» 🍑",
        "Мокрые шорты облепляют попу {v}, сквозь ткань проступает кружевной край белья. "
        "{v} оглядывается через плечо: «Насмотрелся?» 😏",
        "Звонкий шлепок струи по попе! {v} краснеет до ушей и прикрывается ладошками сзади 🙈",
        "Струя по попе — {v} ойкает, а ровно посередине шорт расцветает мокрое сердечко 💕",
        "{s} попадает {v} точно в попу. {v} потирает пострадавшее место и обещает отомстить… "
        "тем же способом 😈",
        "Мокрая ткань обрисовывает каждый изгиб попы {v}. Следующий выстрел {s} уходит мимо — "
        "засмотрелся 😳",
        "{v} поворачивается спиной, чтобы увернуться, и получает струю прямо в попу. "
        "Сквозь мокрые шорты виднеются трусики в клубничку 🍓 «Только никому!» 🤫"],
    6: ["Струя по ногам — {v} прыгает на одной ножке в хлюпающих носках 🧦",
        "{s} попадает {v} в коленку. {v} картинно падает и требует поцелуй для исцеления 💋"],
    7: ["{v} получает струю в пятку и с визгом подпрыгивает прямо в объятия {s} 🤭",
        "Мокрая штанина липнет к ноге {v}. {v} выставляет ногу вперёд: «Нравится вид?» 😏"],
}
# «Пах» — это и перед, и попа: при попадании реплика выбирается случайно из обоих списков
HIT[5] = HIT[5] + HIT[8]
FLIRT_HIT[5] = FLIRT_HIT[5] + FLIRT_HIT[8]

FLIRT_BLOCK = [
    "{v} закрывается подносом — струя отскакивает прямо в лицо {s}. Мокро и унизительно 😂",
    "{v} ловко уворачивается от выстрела в {part} и подмигивает 😉",
    "{s} целится в {part}, но {v} прикрывается и шепчет: «Не так быстро, красавчик» 😏",
]
FLIRT_MISS = [
    "{s} так засмотрелся на {v}, что промахнулся мимо всего 🙈",
    "Пистолет {s} жалобно пшикает пустотой. {v} снисходительно улыбается 😏",
    "Струя {s} улетает в потолок и капает на голову самому стрелку. {v} хохочет 😂",
]
FLIRT_CRIT = [
    "💦 ДВОЙНОЙ ЗАЛП! {v} промокает до нитки и уже не пытается это скрыть 😳",
    "💦 ПРЯМОЕ ПОПАДАНИЕ! {v} взвизгивает так, что соседи стучат по батарее 🔥",
]
FLIRT_END = [
    "🏳️ {v} промок(ла) до нитки и сдаётся: «Ладно, ты победил(а)… полотенце принесёшь?» 😏",
    "💦 {v} падает на диван мокрым и счастливым, требуя реванш. И, может быть, поцелуй 💋",
    "🏳️ {v} машет мокрым полотенцем — сдаюсь! {s} гордо дует на ствол водяного пистолета 😎",
]
# Одежда во флирт-дуэли: каждое повторное попадание в ту же зону — следующая стадия.
# зона -> (что это, [стадия 1, стадия 2, стадия 3])
OUTFIT = {
    0: ("причёска", ["мокрая 💦", "растрёпана 🩹", "полный хаос ✨"]),
    1: ("левый рукав", ["мокрый 💦", "порван 🩹", "оторван, плечо голое ✨"]),
    2: ("футболка на груди", ["мокрая 💦", "порвана 🩹", "в лоскутках ✨"]),
    3: ("правый рукав", ["мокрый 💦", "порван 🩹", "оторван, плечо голое ✨"]),
    4: ("футболка на животе", ["мокрая 💦", "задралась 🩹", "животик голый ✨"]),
    5: ("шорты", ["мокрые 💦", "лопнули по шву 🩹", "видно бельё ✨"]),
    6: ("левая штанина", ["мокрая 💦", "порвана 🩹", "нога голая до бедра ✨"]),
    7: ("правая штанина", ["мокрая 💦", "порвана 🩹", "нога голая до бедра ✨"]),
}
# что происходит, когда зона доходит до стадии 2 и 3
OUTFIT_EVENTS = {
    0: {2: ["💇 Резинка слетает, мокрые волосы {v} рассыпаются по плечам 💦"],
        3: ["💇 Причёска {v} — полный хаос, тушь слегка потекла… но {v} выглядит только милее 😏"]},
    1: {2: ["👕 Левый рукав {v} с треском рвётся по шву 💦"],
        3: ["✨ Левый рукав окончательно отрывается — голое плечо {v} покрывается мурашками 😏"]},
    2: {2: ["👕 Ткань на груди {v} с треском расходится по шву — в прорехе мелькает кружево 🙈",
            "👕 Футболка {v} рвётся на груди. {v} поспешно придерживает её ладошкой 😳"],
        3: ["✨ От футболки {v} остаются мокрые лоскутки, которые почти ничего не прикрывают. "
            "{v} скрещивает руки на груди и заливается краской 😳",
            "✨ Футболка {v} окончательно сдаётся. {v} прикрывается руками: «Это уже нечестно!» 🙈"]},
    3: {2: ["👕 Правый рукав {v} с треском рвётся по шву 💦"],
        3: ["✨ Правый рукав улетает вслед за струёй — голое плечо {v} блестит от воды 😏"]},
    4: {2: ["👕 Футболка {v} задирается и рвётся снизу — животик почти весь на виду 😏"],
        3: ["✨ Животик {v} полностью оголён, мокрый пупок блестит. {s} забывает, что это дуэль 😳",
            "✨ Футболка на животе {v} превращается в топик. Очень короткий топик 😏"]},
    5: {2: ["👕 Шорты {v} предательски лопаются по шву 🙈"],
        3: ["✨ Шорты {v} держатся на честном слове — бельё полностью на виду. {v} прикрывается ладошками 😳",
            "✨ От шорт {v} остались клочки ткани на кружевном белье. {s} краснеет сильнее, чем {v} 🙈"]},
    6: {2: ["👕 Левая штанина {v} рвётся до колена 💦"],
        3: ["✨ Левая штанина разорвана до бедра — голая ножка {v} на виду, {s} присвистывает 😏"]},
    7: {2: ["👕 Правая штанина {v} рвётся до колена 💦"],
        3: ["✨ Правая штанина разорвана до бедра. {v} выставляет ножку: «Ну, любуйся» 😏"]},
}


def outfit_zone(part: int) -> int:
    return 5 if part == 8 else part  # «попа» входит в «Пах» → шорты


FLIRT_RULES = ("Водяные пистолеты! Раунд: один стреляет, другой прикрывается. Оба тайно жмут часть тела. "
               "Угадал — блок. Потом роли меняются. 100 «сухости», кто первым промок — проиграл. 18+")

router = Router()


def texts(game: dict) -> dict:
    if game.get("flirt"):
        return {"hit": FLIRT_HIT, "block": FLIRT_BLOCK, "miss": FLIRT_MISS,
                "crit": FLIRT_CRIT, "end": FLIRT_END}
    return {"hit": HIT, "block": BLOCK, "miss": MISS, "crit": CRIT, "end": DEATH}


def prefix(game: dict) -> str:
    """У флирт-дуэли свой префикс в кнопках — чтобы первое нажатие знало режим."""
    return "dl" if game.get("flirt") else "d"


def other(side: str) -> str:
    return B if side == A else A


GRAB = -1  # вместо защиты — тянется за оружием


def new_game(a: dict, b: dict | None = None, stake: str | None = None, flirt: bool = False) -> dict:
    return {"type": "duel", "flirt": flirt, "fatal": None, A: a, B: b, "stake": stake,
            "hp": {A: HP_MAX, B: HP_MAX},
            "wounds": {A: [], B: []}, "shooter": A, "aim": None, "block": None,
            # оружие: что лежит на поле, что в руках, что кто хоть раз брал (для фаталити)
            "loot": None, "armed": {A: None, B: None}, "taken": {A: [], B: []},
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
    flirt = game.get("flirt")
    if flirt:
        icon = "🫠" if hp <= 0 else "😏"
        line = f"{icon} {name_of(game, side)}  💧 сухость {hp}\n{hp_bar(hp)}"
    else:
        icon = "💀" if hp <= 0 else "🤠"
        line = f"{icon} {name_of(game, side)}  ❤️ {hp}\n{hp_bar(hp)}"
    if game["wounds"][side] and flirt:
        hits = [outfit_zone(i) for i in game["wounds"][side]]
        items = [f"{OUTFIT[z][0]}: {OUTFIT[z][1][min(hits.count(z), 3) - 1]}" for z in dict.fromkeys(hits)]
        line += "\n👕 " + " · ".join(items)
    elif game["wounds"][side]:
        wounds = ", ".join(dict.fromkeys(PARTS[i][1] for i in game["wounds"][side]))
        line += f"\n🩸 {wounds}"
    tool = game.get("armed", {}).get(side)
    if tool is not None and not game["finished"]:
        line += f"\n🖐 В руках: {weapons.name(tool, bool(flirt))}"
    return line


def render_text(game: dict) -> str:
    name = "💦 <b>Флирт-дуэль</b> 18+" if game.get("flirt") else "🔫 <b>Дуэль</b>"
    title = name + ("" if game["finished"] else f" · раунд {game['round']}")
    parts = [title, f"{fighter(game, A)}\n\nvs.\n\n{fighter(game, B)}"]
    if game["log"]:
        parts.append(game["log"])
    if game["finished"]:
        w = game["winner"]
        parts.append(f"🏆 Победитель: <b>{name_of(game, w)}</b>")
        stake = stake_text(game, name_of(game, w), name_of(game, other(w)))
        if stake:
            parts.append(stake)
        if game.get("flirt"):
            parts.append(fatality_text(game))
    else:
        stake = stake_text(game)
        if stake:
            parts.append(stake)
        s, d = game["shooter"], other(game["shooter"])
        aim = "✅ цель выбрана" if game["aim"] is not None else "⏳ выбирает, куда стрелять"
        block = "✅ защита выбрана" if game["block"] is not None else "⏳ выбирает, что прикрыть"
        if game.get("loot") is not None:
            parts.append(f"🎁 На поле: {weapons.name(game['loot'], bool(game.get('flirt')))}! "
                         "Защищающийся может потянуться за оружием — но подставится под выстрел")
        parts.append(f"🔫 Стреляет {name_of(game, s)} — {aim}\n"
                     f"🛡 Защищается {name_of(game, d)} — {block}")
    return "\n\n".join(parts)


def fatality_text(game: dict) -> str:
    w, l = name_of(game, game["winner"]), name_of(game, other(game["winner"]))
    fatal = game.get("fatal")
    if not fatal:
        return f"😈 {w} может устроить {l} <b>фаталити</b> — жми кнопку 💋"
    if fatal["part"] is None:
        return f"💋 <b>ФАТАЛИТИ!</b> {w} выбирает, какой части тела {l} достанется…"
    part = fatality.PARTS[fatal["part"]][1]
    if fatal["action"] is None:
        extra = " (🔓 открыто оружие из боя!)" if winner_tools(game) else ""
        return f"💋 <b>ФАТАЛИТИ!</b> {w} выбирает {part}. Теперь — чем мучить?{extra}"
    action = fatal["action"]
    if action >= fatality.TOOL_ACTION_BASE:
        title, story = fatality.TOOL_STORIES[(fatal["part"], action - fatality.TOOL_ACTION_BASE)]
    else:
        title, story = fatality.STORIES[(fatal["part"], action)]
    return f"💋 <b>ФАТАЛИТИ: «{title}»</b>\n{story.format(w=w, l=l)}"


def winner_tools(game: dict) -> list[int]:
    """Оружие, которое победитель хоть раз брал в этой игре."""
    return game.get("taken", {}).get(game["winner"], [])


def fatality_buttons(game: dict, pre: str) -> list[list[InlineKeyboardButton]] | None:
    """Кнопки выбора части тела / воздействия, пока фаталити не завершено."""
    fatal = game.get("fatal")
    if not fatal:
        return [[InlineKeyboardButton(text="💋 Фаталити", callback_data=pre + "fx")]]
    if fatal["part"] is None:
        items = [(f"fp{i}", label) for i, (label, _) in enumerate(fatality.PARTS)]
    elif fatal["action"] is None:
        items = [(f"fa{i}", label) for i, (label, _) in enumerate(fatality.ACTIONS)]
        items += [(f"fa{fatality.TOOL_ACTION_BASE + t}", "🔓 " + weapons.name(t, True))
                  for t in winner_tools(game)]
    else:
        return None
    buttons = [InlineKeyboardButton(text=label, callback_data=pre + code) for code, label in items]
    return [buttons[i:i + 2] for i in range(0, len(buttons), 2)]


def keyboard(game: dict, creator_id: int) -> InlineKeyboardMarkup:
    pre = f"{prefix(game)}:{creator_id}:"
    if game["finished"]:
        final = finished_keyboard(pre + "again")
        if game.get("flirt"):
            fatal_rows = fatality_buttons(game, pre)
            if fatal_rows and game.get("fatal"):  # идёт выбор — показываем только его
                return InlineKeyboardMarkup(inline_keyboard=fatal_rows)
            if fatal_rows:
                return InlineKeyboardMarkup(inline_keyboard=fatal_rows + final.inline_keyboard)
        return final
    rows = []
    for layout_row in LAYOUT:
        rows.append([
            InlineKeyboardButton(text=EMPTY_BTN, callback_data=pre + "n") if i is None
            else InlineKeyboardButton(text=PARTS[i][0], callback_data=pre + str(i))
            for i in layout_row
        ])
    if game.get("loot") is not None:
        tool = weapons.name(game["loot"], bool(game.get("flirt")))
        rows.append([InlineKeyboardButton(text=f"🖐 Схватить: {tool}", callback_data=pre + "g")])
    rows.append([InlineKeyboardButton(text="📖 Правила", callback_data=pre + "help")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def redraw(bot: Bot, gid: str, game: dict, creator_id: int) -> None:
    await edit(bot, gid, render_text(game), keyboard(game, creator_id))


# ---------------------------------------------------------------- логика раунда
def resolve(game: dict) -> None:
    s, v = game["shooter"], other(game["shooter"])
    aim, block = game["aim"], game["block"]
    flirt = bool(game.get("flirt"))
    armed = game.setdefault("armed", {A: None, B: None})
    taken = game.setdefault("taken", {A: [], B: []})
    tool = armed.get(s)            # оружие стрелка (если брал в прошлом раунде)
    grabbing = block == GRAB       # жертва вместо защиты тянется за оружием
    loot = game.get("loot")
    names = {"s": name_of(game, s), "v": name_of(game, v), "part": PARTS[aim][2]}

    header = f"🎯 {names['s']} целится в {PARTS[aim][2]}"
    if tool is not None:
        header += f" — в руках {weapons.name(tool, flirt)}!"
    if grabbing:
        header += f"\n🖐 {names['v']} тянется за {weapons.name(loot, flirt, 'ins')} и открывается!"
    else:
        header += f"\n🛡 {names['v']} прикрывает {PARTS[block][2]}"

    t = texts(game)
    if not grabbing and aim == block:
        text = random.choice(t["block"]).format(**names)
        if tool is not None:
            text += f"\nДаже с {weapons.name(tool, flirt, 'ins')} защиту не пробить 😤"
    elif tool is None and not grabbing and random.random() < MISS_CHANCE:
        text = random.choice(t["miss"]).format(**names)
    else:
        dmg = random.randint(*PARTS[aim][3])
        if tool is not None:  # удар оружием: сильнее и со своей репликой
            dmg = int(dmg * weapons.TOOLS[tool][3])
            line = (weapons.FLIRT_LINES[tool][weapons.group(aim)] if flirt
                    else random.choice(weapons.LINES[tool]))
            text = line.format(**names)
        else:
            text = random.choice(t["hit"][aim]).format(**names)
        if grabbing:
            dmg = int(dmg * weapons.GRAB_PENALTY)
            text += f"\n😱 {names['v']} подставляется, пока тянется за оружием!"
        if random.random() < CRIT_CHANCE:
            dmg = int(dmg * 1.5)
            text += "\n" + random.choice(t["crit"]).format(**names)
        game["hp"][v] = max(0, game["hp"][v] - dmg)

        zone = outfit_zone(aim)
        before = [outfit_zone(i) for i in game["wounds"][v]].count(zone)
        game["wounds"][v].append(aim)
        if flirt and tool == weapons.SCISSORS:  # ножницы режут одежду — сразу на стадию больше
            game["wounds"][v].append(aim)
        if flirt:  # одежда портится: на 2-й и 3-й стадии — событие
            level = min([outfit_zone(i) for i in game["wounds"][v]].count(zone), 3)
            if before < 3 and level >= 2:
                text += "\n" + random.choice(OUTFIT_EVENTS[zone][level]).format(**names)
        text += f"\n<b>−{dmg} {'сухости' if flirt else 'HP'}</b>"
        if game["hp"][v] == 0:
            text += "\n\n" + random.choice(t["end"]).format(**names)
            game["finished"], game["winner"] = True, s

    if tool is not None:  # оружие одноразовое
        armed[s] = None
    if grabbing:
        game["loot"] = None
        if not game["finished"]:
            armed[v] = loot
            if loot not in taken[v]:
                taken[v].append(loot)
            text += (f"\n🖐 {names['v']} хватает {weapons.name(loot, flirt, 'acc')}! "
                     "Следующий выстрел будет мощнее.")
    # на поле может появиться новое оружие
    if (not game["finished"] and game.get("loot") is None
            and all(x is None for x in armed.values()) and random.random() < weapons.LOOT_CHANCE):
        game["loot"] = random.randrange(len(weapons.TOOLS))
        text += f"\n\n🎁 На поле внезапно появилось оружие: {weapons.name(game['loot'], flirt)}!"

    game["log"] = f"{header}\n\n{text}"
    game["aim"] = game["block"] = None
    if not game["finished"]:
        game["shooter"] = v
        game["round"] += 1


@router.callback_query(F.data.startswith(("d:", "dl:")))
async def on_action(cb: CallbackQuery, bot: Bot):
    gid = game_id(cb)
    mode, creator_raw, action = cb.data.split(":")
    creator_id = int(creator_raw)
    flirt = mode == "dl"

    if action == "help":
        return await cb.answer(FLIRT_RULES if flirt else RULES, show_alert=True)
    if action == "n":
        return await cb.answer()

    async with locks[gid]:
        game = storage.get_game(gid)
        if game is None:
            game = new_game({"id": creator_id, "name": storage.get_name(creator_id) or "Игрок"},
                            flirt=flirt)

        if action == "again":
            return await rematch(cb, bot, gid, game)
        if action.startswith("f"):
            return await do_fatality(cb, bot, gid, game, action, creator_id)
        if game["finished"]:
            return await cb.answer("Дуэль окончена, тут уже некого спасать")

        side, joined = identify(game, cb.from_user, A, B)
        if side is None:
            return await cb.answer("Это не твоя дуэль 🙂 Вызови кого-нибудь сам через @-упоминание бота",
                                   show_alert=True)

        if action == "g":  # потянуться за оружием вместо защиты
            if game.get("loot") is None:
                return await cb.answer("Тут уже ничего не лежит")
            if side == game["shooter"]:
                return await cb.answer("Хватать может только тот, кто защищается — стрелку некогда 🙂")
            if game["block"] is not None:
                return await cb.answer("Защита уже выбрана, ждём выстрела")
            game["block"] = GRAB
            answer = (f"🖐 Тянешься за {weapons.name(game['loot'], bool(game.get('flirt')), 'ins')}… "
                      "ты открыт(а) для выстрела!")
        elif side == game["shooter"]:
            if game["aim"] is not None:
                return await cb.answer("Цель уже выбрана, ждём защиту соперника")
            game["aim"] = int(action)
            answer = f"🎯 Цель: {PARTS[game['aim']][1]}"
        else:
            if game["block"] is not None:
                return await cb.answer("Защита уже выбрана, ждём выстрела")
            game["block"] = int(action)
            answer = f"🛡 Прикрываешь: {PARTS[game['block']][2]}"
        if joined:
            answer = "Вызов принят! " + answer

        if game["aim"] is not None and game["block"] is not None:
            resolve(game)
            answer += " — выстрел!"

        storage.save_game(gid, game)
        await redraw(bot, gid, game, creator_id)
    await cb.answer(answer)


async def do_fatality(cb: CallbackQuery, bot: Bot, gid: str, game: dict, action: str, creator_id: int):
    if not (game["finished"] and game.get("flirt") and game.get("winner")):
        return await cb.answer("Фаталити — только после победы во флирт-дуэли 😏")
    if cb.from_user.id != game[game["winner"]]["id"]:
        return await cb.answer("Фаталити выбирает победитель 😏 Тебе остаётся только ждать…")

    fatal = game.get("fatal")
    if action == "fx":
        if fatal:
            return await cb.answer("Фаталити уже начато")
        game["fatal"] = {"part": None, "action": None}
        answer = "💋 Выбирай часть тела"
    elif action.startswith("fp") and fatal and fatal["part"] is None:
        fatal["part"] = int(action[2:])
        answer = f"Выбрано: {fatality.PARTS[fatal['part']][0]}. Теперь — чем?"
    elif action.startswith("fa") and fatal and fatal["part"] is not None and fatal["action"] is None:
        choice = int(action[2:])
        tool = choice - fatality.TOOL_ACTION_BASE
        if tool >= 0 and tool not in winner_tools(game):
            return await cb.answer("Этого оружия у тебя в бою не было 😏")
        fatal["action"] = choice
        answer = "💋 ФАТАЛИТИ!"
    else:
        return await cb.answer("Это уже выбрано")

    storage.save_game(gid, game)
    await redraw(bot, gid, game, creator_id)
    await cb.answer(answer)


async def rematch(cb: CallbackQuery, bot: Bot, gid: str, game: dict):
    if not game["finished"]:
        return await cb.answer("Реванш уже идёт!")
    if cb.from_user.id not in {game[A]["id"], game[B]["id"] if game[B] else None}:
        return await cb.answer("Реванш могут начать только дуэлянты", show_alert=True)
    # первым теперь стреляет тот, кто стрелял вторым
    new = new_game(game[B], game[A], game.get("stake"), flirt=bool(game.get("flirt")))
    storage.save_game(gid, new)
    await redraw(bot, gid, new, new[A]["id"])
    await cb.answer("Новая дуэль! Заряжай")
