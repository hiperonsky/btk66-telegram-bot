import json
import logging
import os
import re
import secrets
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BTK = "https://www.btk66.ru/api/v2/client/search/"
ARTICLE = re.compile(r"[A-ZА-Я0-9][A-ZА-Я0-9 ._/-]{0,63}")
CHOICE_TTL = 900


def request_json(url, payload=None, timeout=15):
    body = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data=body, headers={
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "BTK66-Telegram-Bot/1.0",
    })
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def search(article, brand=None):
    params = dict(article=article, withAnalogs=0, noSession=1, step=1)
    if brand is not None:
        params.update(step=2, brand=brand)
    return request_json(BTK + "?" + urlencode(params))["data"]


def format_offers(article, brand, data):
    lines = [f"{brand} · {article}"]
    for title, label in (
        ("минимальная цена", "Минимальная цена"),
        ("быстрая доставка", "Самая быстрая доставка"),
    ):
        offer = next((o for o in data["bestOffers"] if o.get("title") == title), None)
        if offer is None:
            continue
        low, high = offer["term"], offer["termMax"]
        term = str(low) if low == high else f"{low}–{high}"
        price = f'{offer["price"]:,.2f}'.rstrip("0").rstrip(".")
        price = price.replace(",", " ").replace(".", ",")
        lines.append(f"{label} — {price} ₽ · {term} дн.")
    if len(lines) == 1:
        return f"{lines[0]}\nДоступных предложений не найдено."
    link = urlencode(dict(article=article, brand=brand, withAnalogs=0))
    lines.append(f"https://www.btk66.ru/search.html?{link}")
    return "\n".join(lines)


class Bot:
    def __init__(self, token):
        self.url = f"https://api.telegram.org/bot{token}/"
        self.pending = {}

    def call(self, method, **params):
        response = request_json(self.url + method, params, timeout=40)
        if not response["ok"]:
            raise RuntimeError("Telegram rejected " + method)
        return response["result"]

    def send(self, chat, text, **params):
        return self.call(
            "sendMessage", chat_id=chat, text=text,
            link_preview_options={"is_disabled": True}, **params,
        )

    def handle(self, update):
        now = time.monotonic()
        self.pending = {
            key: value for key, value in self.pending.items() if value[0] > now
        }
        callback = update.get("callback_query")
        if callback:
            self.choose(callback)
        elif update.get("message", {}).get("text"):
            self.receive(update["message"], now)

    def receive(self, message, now):
        chat = message["chat"]["id"]
        sender = message["from"]["id"]
        if message["chat"]["type"] != "private":
            return
        article = message["text"].strip().upper()
        if article.startswith("/") or not ARTICLE.fullmatch(article):
            self.send(chat, "Отправьте артикул запчасти, например 90915YZZD2.")
            return
        try:
            brands = list(dict.fromkeys(item["name"] for item in search(article)["brands"]))
        except (OSError, ValueError, KeyError, TypeError) as error:
            logging.warning("BTK brand search failed (%s)", type(error).__name__)
            self.send(chat, "БТК пока не ответил на поиск. Попробуйте ещё раз.")
            return
        if not brands:
            self.send(chat, f"По артикулу {article} производители не найдены.")
            return
        nonce = secrets.token_hex(6)
        key = (chat, sender)
        self.pending[key] = (now + CHOICE_TTL, nonce, article, brands)
        buttons = [
            {"text": brand, "callback_data": f"{nonce}:{index}"}
            for index, brand in enumerate(brands)
        ]
        keyboard = [buttons[i:i + 3] for i in range(0, len(buttons), 3)]
        self.send(chat, f"{article} · Выберите производителя.",
                  reply_markup={"inline_keyboard": keyboard})

    def choose(self, callback):
        message = callback.get("message")
        key = (message["chat"]["id"], callback["from"]["id"]) if message else None
        pending = self.pending.get(key)
        nonce, _, index = callback.get("data", "").partition(":")
        if not pending or nonce != pending[1] or not index.isdecimal() or len(index) > 6:
            self.call("answerCallbackQuery", callback_query_id=callback["id"],
                      text="Кнопка устарела. Отправьте артикул ещё раз.")
            return
        _, _, article, brands = pending
        if int(index) >= len(brands):
            self.call("answerCallbackQuery", callback_query_id=callback["id"],
                      text="Производитель не найден.")
            return
        self.call("answerCallbackQuery", callback_query_id=callback["id"])
        brand = brands[int(index)]
        try:
            reply = format_offers(article, brand, search(article, brand))
        except (OSError, ValueError, KeyError, TypeError) as error:
            logging.warning("BTK offer search failed (%s)", type(error).__name__)
            self.send(key[0], "БТК пока не вернул предложения. Нажмите кнопку ещё раз.")
            return
        self.send(key[0], reply)
        self.pending.pop(key, None)

    def run(self):
        offset = 0
        while True:
            try:
                updates = self.call("getUpdates", offset=offset, timeout=25,
                                    allowed_updates=["message", "callback_query"])
            except (OSError, ValueError, KeyError, RuntimeError) as error:
                logging.warning("Telegram polling failed (%s)", type(error).__name__)
                time.sleep(5)
                continue
            for update in updates:
                try:
                    self.handle(update)
                except (OSError, ValueError, KeyError, RuntimeError) as error:
                    logging.warning("Telegram update failed (%s)", type(error).__name__)
                offset = update["update_id"] + 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN")
    Bot(token).run()
