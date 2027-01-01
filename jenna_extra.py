# -*- coding: utf-8 -*-
"""Фразы-шутки, время, погода, поиск в Википедии и таймер. Всё без модели.

Погода: MET Norway (api.met.no), лицензия CC BY 4.0, нужно указывать источник.
Факты и координаты городов: Википедия, тексты под CC BY-SA 4.0.
Новости: заголовки из The GDELT Project (gdeltproject.org), нужно его называть.
"""
import datetime
import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ElementTree

# свои фразы: (что сказать целиком, что она ответит). Новые добавляются строкой ниже.
PHRASES = [(r"(?:а )?яндекс это(?: что| кто)?", "Контора долбаёбов.")]
DEFAULT_CITY = "Минск"
DEFAULT_COUNTRY = "Беларусь"
NEWS_URL = "https://api.gdeltproject.org/api/v2/doc/doc?"
NEWS_SECONDS = 15 * 60                       # GDELT обновляется раз в 15 минут и не любит частые запросы
# запасные RSS-ленты на случай, когда GDELT не отвечает. Свои можно задать в config.json: "news_feeds"
FEEDS = {"BO": ["https://www.belta.by/rss"],
         "RS": ["https://lenta.ru/rss", "https://tass.ru/rss/v2.xml"]}
# для стран без своей ленты: из общих лент берутся заголовки, где эта страна упомянута
MENTIONS = {"UP": "украин|киев", "KZ": "казах|астан", "PL": "польш|польск|поляк|варшав", "LH": "литв|литов|вильнюс",
            "LG": "латви|латыш|риг[аеиу]\\b", "EN": "эстон|таллин", "GM": "герман|немец|берлин|фрг",
            "US": "сша\\b|американ|вашингтон|трамп", "UK": "британ|англи|лондон", "FR": "франц|париж",
            "IT": "итали|итальян|рим[ае]?\\b", "SP": "испани|испанск|испанц|мадрид", "CH": "кита|пекин",
            "JA": "япон|токио", "TU": "турц|турецк|турк|анкар|стамбул", "GG": "грузи|грузин|тбилис",
            "AM": "армени|армян|ереван", "UZ": "узбек|ташкент", "AJ": "азербайдж|баку",
            "KG": "киргиз|кыргыз|бишкек", "MD": "молдов|молдав|кишин", "TI": "таджик|душанбе",
            "IS": "израил|тель-авив|иерусалим", "CA": "канад|оттав"}
_gdelt = {"off_until": 0.0}                   # не ждать недоступный сервис при каждой просьбе
_news = {}
# название, как его говорят (начало слова) -> (как писать, код страны в GDELT)
COUNTRIES = [("белар|белорус", "Беларусь", "BO"), ("росси", "Россия", "RS"), ("украин", "Украина", "UP"),
             ("казах", "Казахстан", "KZ"), ("польш", "Польша", "PL"), ("литв", "Литва", "LH"),
             ("латви", "Латвия", "LG"), ("эстон", "Эстония", "EN"), ("герман", "Германия", "GM"),
             ("сша|америк", "США", "US"), ("великобритан|британи|англи", "Великобритания", "UK"),
             ("франц", "Франция", "FR"), ("итали", "Италия", "IT"), ("испани", "Испания", "SP"),
             ("кита", "Китай", "CH"), ("япон", "Япония", "JA"), ("турци", "Турция", "TU"),
             ("грузи", "Грузия", "GG"), ("армени", "Армения", "AM"), ("узбек", "Узбекистан", "UZ"),
             ("азербайдж", "Азербайджан", "AJ"), ("киргиз|кыргыз", "Кыргызстан", "KG"),
             ("молдов|молдав", "Молдова", "MD"), ("таджик", "Таджикистан", "TI"), ("израил", "Израиль", "IS"),
             ("канад", "Канада", "CA")]

WIKI_URL = "https://ru.wikipedia.org/w/api.php?"
MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact?"
AGENT = "Jenna2D/1.0 (desktop companion)"    # службы просят, чтобы программа называла себя
CACHE_SECONDS = 3 * 3600                     # прогноз повторно не запрашивается чаще
_forecasts = {}
KNOWN = {"Минск": (53.9, 27.5667), "Гомель": (52.4345, 30.9754), "Гродно": (53.6884, 23.8258),
         "Брест": (52.0976, 23.7341), "Витебск": (55.1904, 30.2049), "Могилёв": (53.9168, 30.3449)}

NUM = {"ноль": 0, "один": 1, "одна": 1, "одну": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5,
       "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12,
       "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17,
       "восемнадцать": 18, "девятнадцать": 19, "двадцать": 20, "тридцать": 30, "сорок": 40,
       "пятьдесят": 50, "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90, "пару": 2, "пара": 2, "полторы": 1.5,
       "полтора": 1.5, "пол": 0.5}


def clean(text):
    """Строчными, без знаков и без обращения в начале."""
    s = str(text).lower().replace("ё", "е")
    s = " ".join(re.findall(r"\d+(?:[.,]\d+)?|[a-zа-я]+(?:-[a-zа-я]+)*", s))
    s = re.sub(r"^(?:(?:дженна|женя|ум|эм|ну|а(?= (?:какая|сколько|который|что))|так|слушай|скажи|подскажи|пожалуйста)\s+)+", "", s)
    return re.sub(r"\s+(?:пожалуйста|плиз)\b|\b(?:пожалуйста|плиз)\s+", "", s).strip()


def plural(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def feminine(n):
    """«1 минута» голос прочитал бы как «один минута», поэтому эти числа пишем словами."""
    if n % 100 in (11, 12) or n % 10 not in (1, 2):
        return str(n)
    tens = {0: "", 2: "двадцать ", 3: "тридцать ", 4: "сорок ", 5: "пятьдесят "}.get(n // 10)
    if tens is None:
        return str(n)
    return tens + ("одна" if n % 10 == 1 else "две")


def duration(seconds, accusative=False):
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = []
    if hours:
        parts.append(f"{hours} {plural(hours, 'час', 'часа', 'часов')}")
    for value, stem in ((minutes, "минут"), (secs, "секунд")):
        if value:
            word = feminine(value)
            if accusative:
                word = re.sub(r"одна$", "одну", word)
            parts.append(f"{word} {stem + plural(value, 'у' if accusative else 'а', 'ы', '')}")
    return " ".join(parts) or "0 секунд"

# числа словами для громкости и яркости: «пятьдесят пять», «до тридцати»
PERCENT = {word: value for value, words in {
    0: "ноль нуля", 1: "один одну одного", 2: "два двух", 3: "три трех", 4: "четыре четырех", 5: "пять пяти",
    6: "шесть шести", 7: "семь семи", 8: "восемь восьми", 9: "девять девяти", 10: "десять десяти",
    11: "одиннадцать одиннадцати", 12: "двенадцать двенадцати", 13: "тринадцать тринадцати",
    14: "четырнадцать четырнадцати", 15: "пятнадцать пятнадцати", 16: "шестнадцать шестнадцати",
    17: "семнадцать семнадцати", 18: "восемнадцать восемнадцати", 19: "девятнадцать девятнадцати",
    20: "двадцать двадцати", 30: "тридцать тридцати", 40: "сорок сорока", 50: "пятьдесят пятидесяти",
    60: "шестьдесят шестидесяти", 70: "семьдесят семидесяти", 80: "восемьдесят восьмидесяти",
    90: "девяносто девяноста", 100: "сто ста"}.items() for word in words.split()}


def digits(text):
    """«на пятьдесят пять процентов» -> «на 55 процентов»."""
    out, tens = [], False
    for word in str(text).split():
        value = PERCENT.get(word.replace("ё", "е"))
        if value is None:
            out.append(word)
        elif tens and 0 < value < 10:
            out[-1] = str(int(out[-1]) + value)
        else:
            out.append(str(value))
        tens = value is not None and 20 <= value < 100
    return " ".join(out)


def parse_duration(s):
    """«5 минут», «час тридцать минут», «полторы минуты», «полчаса» -> секунды или None."""
    s = s.replace("полчаса", "30 минут").replace("полминуты", "30 секунд")
    s = re.sub(r"\bс половиной\b", "споловиной", s)
    total, value, found, last = 0.0, None, False, 0
    for word in s.split():
        unit = 3600 if re.fullmatch(r"час(?:а|ов)?", word) else 60 if re.fullmatch(r"мин(?:ут[аыу]?|уточк[уи])?", word) \
            else 1 if re.fullmatch(r"сек(?:унд[аыу]?)?", word) else None
        if unit:
            total += (1 if value is None else value) * unit
            value, found, last = None, True, unit
        elif word in NUM or re.fullmatch(r"\d+(?:[.,]\d+)?", word):
            number = NUM[word] if word in NUM else float(word.replace(",", "."))
            value = number if value is None else value + number
        elif word == "споловиной":
            if value is not None:
                value += 0.5
            else:
                total += 0.5 * last
        elif word not in ("на", "и"):
            return None
    if value is not None:                      # «таймер на 5»: считаем минутами; «час 30» тоже
        total += value * (1 if last == 60 else 60)
        found = True
    return int(round(total)) if found and 0 < total <= 24 * 3600 else None


def command(text):
    """Словарь с тем, что сделать, или None: пусть отвечают другие команды и модель."""
    s = clean(text)
    if not s or len(s) > 70:
        return None
    m = re.fullmatch(r"(?:найди|поищи|посмотри|загугли|погугли)(?: (?:мне )?(?:в (?:интернете|инете|сети|википедии)|"
                     r"информацию(?: (?:о|об|про))?))+ (?:(?:о|об|про) )?(.+)", s) \
        or re.fullmatch(r"(?:загугли|погугли) (.+)", s) \
        or re.fullmatch(r"расскажи(?: мне)?(?: интересный)? факт (?:о|об|про) (.+)", s)
    if m:
        return {"do": "lookup", "query": m.group(1), "asked": True}
    m = re.fullmatch(r"(?:а )?(?:кто так(?:ой|ая|ие)|что такое) (.+)", s)
    if m and not re.search(r"\b(?:ты|я|мы|вы|он|она|они|это|этот|эта|твой|твоя|мой|моя)\b", m.group(1)):
        return {"do": "lookup", "query": m.group(1), "asked": False}    # не нашла: ответит модель
    m = re.fullmatch(r"(?:запомни[, ]*)?(?:меня зовут|мое имя|зови меня|называй меня) ([а-яa-z]+(?:-[а-яa-z]+)?)", s)
    if m and m.group(1) not in ("как", "так", "это"):
        return {"do": "name", "name": "-".join(part.capitalize() for part in m.group(1).split("-"))}
    if re.fullmatch(r"(?:а )?(?:как меня зовут|как мое имя|ты помнишь (?:мое имя|как меня зовут))", s):
        return {"do": "name_ask"}
    if re.fullmatch(r"забудь (?:мое имя|как меня зовут)", s):
        return {"do": "name", "name": ""}
    m = re.fullmatch(r"(?:запомни[, ]*)?(?:моя страна|мою страну|я живу в стране) ([а-яa-z -]{2,30})", s)
    if m:
        return {"do": "country", "country": m.group(1)}
    m = re.fullmatch(r"(?:(?:какие|что за|покажи|расскажи|прочитай|почитай|есть)(?: там)?(?: (?:свежие|последние))? )?"
                     r"(?:(?:свежие|последние) )?новости(?: (?:на )?сегодня)?(?: (?:(?:в|из|по) )?([а-я -]{2,30}?))?(?: сегодня)?", s)
    if m:
        name = m.group(1)
        if not name or find_country(name):
            return {"do": "news", "country": name}
    for pattern, answer in PHRASES:
        if re.fullmatch(pattern, s):
            return {"do": "say", "text": answer}
    if re.fullmatch(r"(?:а )?(?:сколько(?: сейчас)? времени|сколько(?: сейчас)? время|который(?: сейчас)? час|"
                    r"какое(?: сейчас)? время|время)(?: сейчас)?", s):
        return {"do": "time"}
    m = re.fullmatch(r"(?:запомни )?(?:мой город|я живу в городе) ([а-яa-z -]{2,30})", s)
    if m:
        return {"do": "city", "city": m.group(1)}
    m = re.fullmatch(r"(?:(?:какая|какой|что там|что|покажи|расскажи)(?: там)? )?(?:(сегодня|завтра) )?"
                     r"(?:погод[аеуы]|прогноз(?: погоды)?|по погоде)(?: (?:на )?(сегодня|завтра))?"
                     r"(?: в(?: городе)? ([а-я -]{2,30}?))?(?: (?:на )?(сегодня|завтра))?", s)
    if m:
        day = 1 if "завтра" in (m.group(1), m.group(2), m.group(4)) else 0
        return {"do": "weather", "day": day, "city": m.group(3)}
    if re.fullmatch(r"(?:отмени|выключи|убери|останови|сбрось|удали)(?: все)? таймеры?", s):
        return {"do": "timer_cancel"}
    if re.fullmatch(r"сколько(?: там| еще)?(?: времени)? осталось(?: (?:на|до) таймер[еа])?|что (?:с|там с) таймером", s):
        return {"do": "timer_left", "named": "таймер" in s}
    m = re.fullmatch(r"(?:(?:поставь|постав|запусти|включи|заведи|засеки|установи|сделай) )?(?:мне )?таймер (?:на )?(.+)", s) \
        or re.fullmatch(r"засеки (?:мне )?(.+)", s) \
        or re.fullmatch(r"(?:поставь|запусти|заведи|установи) (?:мне )?(?:на )?(.+?) таймер", s)
    if m:
        seconds = parse_duration(m.group(1))
        if seconds:
            return {"do": "timer", "seconds": seconds}
    return None


def time_text(now=None):
    now = now or datetime.datetime.now()
    h, m = now.hour, now.minute
    text = f"Сейчас {h} {plural(h, 'час', 'часа', 'часов')}"
    return text + (f" {feminine(m)} {plural(m, 'минута', 'минуты', 'минут')}." if m else " ровно.")


def fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def wiki_search(query, extra, fetch):
    """Статьи Википедии по запросу, самые подходящие первыми. Падежи поиск понимает сам."""
    params = {"action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": 5}
    params.update(extra)
    pages = fetch(WIKI_URL + urllib.parse.urlencode(params)).get("query", {}).get("pages", {})
    return sorted(pages.values(), key=lambda page: page.get("index", 99))


def stem(word):
    word = word.lower().replace("ё", "е")
    return word[:max(3, len(word) - 2)]


def short(text, limit=350):
    """Первые два-три предложения без скобок и значков ударения: чтобы не читать вслух лишнее."""
    text = text.replace("\u0301", "")
    for _ in range(3):
        text = re.sub(r"\s*(?:\([^()]*\)|\[[^\[\]]*\])", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    # «г.», «англ.», инициалы предложение не заканчивают: перед точкой нужно слово подлиннее
    sentences = re.split(r"(?<=[а-яё»0-9]{3}[.!?])(?<!англ\.)(?<!лат\.)(?<!греч\.)\s+(?=[А-ЯЁA-Z«])", text)
    result = sentences[0]
    for sentence in sentences[1:3]:
        if len(result) + len(sentence) >= limit:
            break
        result += " " + sentence
    return result if len(result) <= limit + 100 else result[:limit].rsplit(" ", 1)[0] + "…"


def lookup(query, fetch=fetch_json):
    """Ответ из Википедии. None — ничего подходящего; OSError — нет связи."""
    pages = wiki_search(query, {"prop": "extracts|pageprops", "exintro": 1, "explaintext": 1,
                                "exlimit": "max", "ppprop": "disambiguation"}, fetch)
    wanted = [stem(w) for w in query.split() if len(w) > 2] or [query]
    for page in pages:
        text = page.get("extract", "").strip()
        head = (page.get("title", "") + " " + text[:250]).lower().replace("ё", "е")
        if not text or "disambiguation" in page.get("pageprops", {}) or not any(w in head for w in wanted):
            continue
        return f"В Википедии пишут так. {short(text)}"
    return None


def find_city(city, fetch=fetch_json):
    """{"name", "latitude", "longitude"} или None. Понимает и «в гомеле», «в москве»."""
    said = city.strip().lower().replace("ё", "е")
    wanted = stem(said)
    for name, (lat, lon) in KNOWN.items():
        plain = name.lower().replace("ё", "е")
        if said.startswith(plain[:-1]) and len(said) <= len(plain) + 1:      # «в минске», «в бресте»
            return {"name": name, "latitude": lat, "longitude": lon}
    for page in wiki_search(city, {"prop": "coordinates", "colimit": "max"}, fetch):
        title = page.get("title", "").split(" (")[0].split(",")[0]
        spot = page.get("coordinates")
        if spot and stem(title).startswith(wanted[:3]) and "област" not in title and "район" not in title:
            return {"name": title, "latitude": spot[0]["lat"], "longitude": spot[0]["lon"]}
    return None


def find_country(text):
    """(название, код) или None. Понимает «в россии», «из польши», «беларуси»."""
    said = str(text).strip().lower().replace("ё", "е")
    for pattern, name, code in COUNTRIES:
        if re.match(rf"(?:{pattern})", said):
            return name, code
    return None


def fetch_text(url):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read()


def tidy(title):
    title = re.sub(r"\s+", " ", html.unescape(str(title)))
    title = re.sub(r"\s+([,.:;!?%»)])", r"\1", title)                  # GDELT отрывает знаки от слов
    title = re.sub(r"([«(])\s+", r"\1", title).strip()
    return re.split(r" [|] | [-—–] (?=[^-—–]{2,25}$)", title)[0].strip(" .")     # без названия сайта


def pick(articles, per_site=1):
    """Три заголовка без повторов из [(заголовок, сайт)]."""
    result, seen, sites = [], [], {}
    for title, site in articles:
        title = tidy(title)
        words = set(re.findall(r"[а-яё]{4,}", title.lower()))
        if len(words) < 3 or sites.get(site, 0) >= per_site or any(len(words & old) >= 3 for old in seen):
            continue
        result.append((title, site))
        seen.append(words)
        sites[site] = sites.get(site, 0) + 1
        if len(result) == 3:
            break
    return result


def from_gdelt(code, fetch):
    data = fetch(NEWS_URL + urllib.parse.urlencode({
        "query": f"sourcecountry:{code} sourcelang:russian", "mode": "artlist", "format": "json",
        "maxrecords": 40, "timespan": "1d", "sort": "datedesc"}))
    return pick((a.get("title", ""), a.get("domain", "")) for a in data.get("articles", []))


def from_feed(url, fetch, mention=None):
    """Обычная RSS- или Atom-лента. mention: оставить только заголовки, где это упомянуто."""
    raw = fetch(url)
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw:       # не лента или подозрительный файл
        raise ValueError("не RSS")
    root = ElementTree.fromstring(raw)
    site = urllib.parse.urlparse(url).netloc.replace("www.", "")
    titles = []
    for item in root.iter():
        if item.tag.split("}")[-1] in ("item", "entry"):
            titles += [(child.text or "", site) for child in item if child.tag.split("}")[-1] == "title"]
    if mention:
        titles = [t for t in titles if re.search(rf"\b(?:{mention})", t[0].lower().replace("ё", "е"))]
    return pick(titles, per_site=3)


def headlines(code, fetch=fetch_json, now=None, feeds=None, fetch_raw=fetch_text):
    """До трёх свежих заголовков [(заголовок, сайт)]: GDELT, потом ленты. OSError — ничего не ответило."""
    now = time.monotonic() if now is None else now
    saved = _news.get(code)
    if saved and now - saved[0] < NEWS_SECONDS:
        return saved[1]
    answered, result = False, []
    if now >= _gdelt["off_until"]:
        try:
            result, answered = from_gdelt(code, fetch), True
        except Exception:
            _gdelt["off_until"] = now + NEWS_SECONDS
    own = feeds or FEEDS.get(code)
    if not result:
        found = []
        for url in own or [u for group in FEEDS.values() for u in group]:
            try:
                found += from_feed(url, fetch_raw, None if own else MENTIONS.get(code))
                answered = True
            except Exception:
                continue
            if own and found:
                break
        result = pick(found, per_site=3 if own else 2)
    if result:
        _news[code] = (now, result)
    elif not answered:
        raise OSError("ни один источник не ответил")
    return result


def news(country, fetch=fetch_json, now=None, feeds=None, fetch_raw=fetch_text):
    """(что сказать, список сайтов-источников)."""
    found = find_country(country)
    if not found:
        return f"Не знаю такую страну: «{country}».", []
    name, code = found
    try:
        items = headlines(code, fetch, now, (feeds or {}).get(name), fetch_raw)
    except OSError:
        return "Не получилось узнать новости. Проверь интернет или спроси позже.", []
    if not items:
        return f"Свежих новостей про эту страну не нашла: {name}.", []
    text = " ".join(f"{number}: {title}." for number, (title, _) in zip(("Первая", "Вторая", "Третья"), items))
    return f"Новости, {name}. {text}", list(dict.fromkeys(site for _, site in items))


def sky(code):
    """Значок прогноза («lightrainshowers_day») -> по-русски."""
    code = str(code).split("_")[0]
    plain = {"clearsky": "ясно", "fair": "почти ясно", "partlycloudy": "переменная облачность",
             "cloudy": "пасмурно", "fog": "туман"}
    if code in plain:
        return plain[code]
    if "thunder" in code:
        return "гроза"
    kind = "мокрый снег" if "sleet" in code else "снег" if "snow" in code else "дождь"
    strength = "небольшой " if code.startswith("light") else "сильный " if code.startswith("heavy") else ""
    return strength + kind


def degrees(value):
    n = int(round(value))
    sign = "плюс " if n > 0 else "минус " if n < 0 else ""
    return f"{sign}{abs(n)} {plural(abs(n), 'градус', 'градуса', 'градусов')}"


def forecast(place, fetch=fetch_json, now=None):
    key = (round(place["latitude"], 4), round(place["longitude"], 4))
    now = now or datetime.datetime.now(datetime.timezone.utc)
    saved = _forecasts.get(key)
    if saved and (now - saved[0]).total_seconds() < CACHE_SECONDS:
        return saved[1]
    data = fetch(MET_URL + urllib.parse.urlencode({"lat": key[0], "lon": key[1]}))
    series = [(datetime.datetime.fromisoformat(item["time"].replace("Z", "+00:00")), item["data"])
              for item in data["properties"]["timeseries"]]
    _forecasts[key] = (now, series)
    return series


def weather_text(city, day, fetch=fetch_json, now=None):
    try:
        place = find_city(city, fetch)
        if not place:
            return f"Не нашла город «{city}». Скажи «мой город …» с названием в именительном падеже."
        now = now or datetime.datetime.now(datetime.timezone.utc)
        series = forecast(place, fetch, now)
        date = now.astimezone().date() + datetime.timedelta(days=day)
        hours = [(at.astimezone(), data) for at, data in series
                 if at >= now - datetime.timedelta(hours=1) and at.astimezone().date() == date]
        if not hours:
            return "Прогноза на этот день пока нет."
        temps = [data["instant"]["details"]["air_temperature"] for _, data in hours]
        rain, covered = 0.0, None                  # суммирует осадки, не считая часы дважды
        for at, data in hours:
            if covered and at < covered:
                continue
            for name, length in (("next_1_hours", 1), ("next_6_hours", 6)):
                if name in data:
                    rain += data[name].get("details", {}).get("precipitation_amount", 0)
                    covered = at + datetime.timedelta(hours=length)
                    break
        rain = " Возможны осадки." if rain >= 0.5 else " Без заметных осадков."
        first = hours[0][1]
        middle = min(hours, key=lambda h: abs(h[0].hour - 13))[1] if day else first

        def symbol(data):
            for name in ("next_6_hours", "next_1_hours", "next_12_hours") if day else \
                    ("next_1_hours", "next_6_hours", "next_12_hours"):
                if name in data:
                    return sky(data[name]["summary"]["symbol_code"])
            return "без подробностей"

        high = int(round(max(temps)))              # «до 1 градуса», «до 5 градусов»
        span = (f"от {degrees(min(temps)).rsplit(' ', 1)[0]} до {degrees(high).rsplit(' ', 1)[0]} "
                f"{plural(abs(high), 'градуса', 'градусов', 'градусов')}")
        if day:
            return f"{place['name']}, завтра: {symbol(middle)}, {span}.{rain}"
        details = first["instant"]["details"]
        wind = int(round(details["wind_speed"]))
        return (f"{place['name']}, сейчас {degrees(details['air_temperature'])}, {symbol(first)}, ветер {wind} "
                f"{plural(wind, 'метр', 'метра', 'метров')} в секунду. До конца дня {span}.{rain}")
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return "Не получилось узнать погоду. Проверь интернет."
