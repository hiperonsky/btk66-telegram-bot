"""Search BTK through its public search form using a dedicated Chromium instance."""

import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen


HOME = "https://www.btk66.ru/"
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


class BrowserSearchError(OSError):
    pass


class Browser:
    def __init__(self):
        self.endpoint = os.environ.get("BTK_WEBDRIVER_URL", "http://127.0.0.1:4444").rstrip("/")
        self.session = ""

    def command(self, path, data=None, method=None):
        body = None if data is None else json.dumps(data).encode()
        request = Request(
            self.endpoint + self.session + path, data=body, method=method,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=55) as response:
            return json.load(response)["value"]

    def __enter__(self):
        result = self.command("/session", {"capabilities": {"alwaysMatch": {
            "browserName": "chrome",
            "pageLoadStrategy": "eager",
            "goog:chromeOptions": {"args": ["--incognito"]},
            "goog:loggingPrefs": {"performance": "ALL"},
        }}})
        self.session = "/session/" + result["sessionId"]
        return self

    def __exit__(self, *_):
        try:
            self.command("", method="DELETE")
        except (OSError, ValueError, KeyError):
            pass

    def script(self, script, *args):
        return self.command("/execute/sync", {"script": script, "args": args})

    def submit_article(self, article):
        self.command("/timeouts", {"implicit": 12000, "pageLoad": 40000})
        self.command("/goog/cdp/execute", {"cmd": "Network.enable", "params": {}})
        self.command("/url", {"url": HOME})
        field = self.command("/element", {
            "using": "css selector", "value": 'input[placeholder*="артикул"]',
        })[ELEMENT]
        disabled = self.script("""
            const label = [...document.querySelectorAll('label')].find(
                l => l.innerText.trim() === 'Аналоги' && l.control?.type === 'checkbox');
            if (!label) return false;
            if (label.control.checked) label.click();
            return !label.control.checked;
        """)
        if not disabled:
            raise BrowserSearchError("BTK analogs control unavailable")
        self.command(f"/element/{field}/value", {"text": article + "\ue007"})

    def select_brand(self, brand):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            clicked = self.script("""
                const brand = arguments[0];
                const main = document.querySelector('main');
                if (!main) return false;
                const candidates = [...main.querySelectorAll('*')].filter(e =>
                    e.childElementCount === 0 && e.textContent.trim().toUpperCase() === brand
                    && e.getClientRects().length);
                const label = candidates.find(e => e.closest(
                    'a, button, [role=button], [class*="brand" i], [class*="swiper-slide"]'));
                if (label) {
                    label.click();
                    return true;
                }
                const more = [...main.querySelectorAll('button, a, span')].find(e =>
                    e.textContent.trim() === 'Смотреть все' && e.getClientRects().length);
                if (more) more.click();
                return false;
            """, brand.upper())
            if clicked:
                return
            time.sleep(0.75)
        raise BrowserSearchError("BTK did not show the selected brand")

    def brand_response(self, article):
        responses = set()
        completed = set()
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            for entry in self.command("/log", {"type": "performance"}):
                event = json.loads(entry["message"])["message"]
                params = event.get("params", {})
                request_id = params.get("requestId")
                if event["method"] == "Network.responseReceived":
                    response = params["response"]
                    url = urlsplit(response["url"])
                    query = parse_qs(url.query)
                    if (url.hostname == "www.btk66.ru"
                            and url.path == "/api/v2/client/fast-search/"
                            and query.get("article") == [article]
                            and query.get("withAnalogs") == ["0"]):
                        if response["status"] != 200:
                            raise BrowserSearchError("BTK search returned HTTP " + str(response["status"]))
                        responses.add(request_id)
                elif event["method"] == "Network.loadingFinished":
                    completed.add(request_id)
            for request_id in responses & completed:
                try:
                    body = self.command("/goog/cdp/execute", {
                        "cmd": "Network.getResponseBody", "params": {"requestId": request_id},
                    })
                    return json.loads(body["body"])["data"]
                except HTTPError:
                    responses.remove(request_id)
            time.sleep(0.5)
        raise BrowserSearchError("BTK search response timed out")


    def offers(self, article, brand):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            page = self.script("""
                const body = document.querySelector('main')?.innerText || '';
                const url = new URL(location.href);
                return {
                    body,
                    brand: url.searchParams.get('brand'),
                    pending: body.includes('Опрашиваем поставщиков'),
                    completed: performance.getEntriesByType('resource').some(r =>
                        r.name.includes('/api/v2/client/search/') && r.responseStatus === 200),
                };
            """)
            if (page["brand"] == brand and not page["pending"]
                    and (page["completed"] or "Результаты по магазину" in page["body"])):
                return read_offers(page["body"], article, brand)
            time.sleep(0.75)
        raise BrowserSearchError("BTK did not finish loading offers")


def read_offers(text, article, brand):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    identity = f"{brand} {article}".upper()
    offers = []
    for index, title in enumerate(lines):
        if title not in {"МИНИМАЛЬНАЯ ЦЕНА", "БЫСТРАЯ ДОСТАВКА"}:
            continue
        card = lines[index + 1:index + 4]
        if len(card) != 3 or " ".join(card[0].upper().split()) != identity:
            continue
        term = re.fullmatch(r"(\d+)(?:\s*[–—-]\s*(\d+))?\s*дн\.?", card[1])
        price = re.fullmatch(r"([\d\s]+(?:[,.]\d+)?)\s*[₽Р]", card[2])
        if term and price:
            offers.append({
                "title": title.lower(), "article": article, "brand": brand,
                "term": int(term[1]), "termMax": int(term[2] or term[1]),
                "price": float("".join(price[1].split()).replace(",", ".")),
            })
    return offers


def search(article, brand=None):
    with Browser() as browser:
        browser.submit_article(article)
        data = browser.brand_response(article)
        if brand is None:
            return data
        selected = next((item["name"] for item in data["brands"] if item.get("selected")), None)
        if selected != brand:
            browser.select_brand(brand)
        return {"bestOffers": browser.offers(article, brand)}
