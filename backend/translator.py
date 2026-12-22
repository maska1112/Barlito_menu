from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

import requests

from .storage import DATA_DIR, ensure_data_dirs

CACHE_FILE = DATA_DIR / "translations.json"

# Common Slovenian -> English culinary phrases (longest match first)
PHRASE_DICT: list[tuple[str, str]] = [
    ("goveja juha z domačimi rezanci", "Beef soup with homemade noodles"),
    ("goveja juha z rezanci", "Beef soup with noodles"),
    ("kremna gobova juha z jurčki", "Creamy porcini mushroom soup"),
    ("kremna gobova juha", "Creamy mushroom soup"),
    ("bučna juha s praženimi semeni", "Pumpkin soup with roasted seeds"),
    ("kremna bučna juha", "Creamy pumpkin soup"),
    ("paradižnikova juha", "Tomato soup"),
    ("zelenjavna juha", "Vegetable soup"),
    ("česnova juha", "Garlic soup"),
    ("fižolova juha", "Bean soup"),
    ("prekmurska gibanica", "Prekmurje layer cake"),
    ("jabolčni zavitek", "Apple strudel"),
    ("skutin zavitek", "Cottage cheese strudel"),
    ("palačinke z marmelado", "Pancakes with jam"),
    ("palačinke z marelično marmelado", "Pancakes with apricot jam"),
    ("palačinke s čokolado", "Pancakes with chocolate"),
    ("čokoladna torta", "Chocolate cake"),
    ("sadna kupa", "Fruit cup"),
    ("dunajski zrezek", "Wiener schnitzel"),
    ("ljubljanski zrezek", "Ljubljana stuffed schnitzel"),
    ("pariški zrezek", "Parisian schnitzel"),
    ("puranji zrezek", "Turkey steak"),
    ("piščančji zrezek", "Chicken steak"),
    ("svinjski zrezek", "Pork steak"),
    ("goveji golaž", "Beef goulash"),
    ("segadin golaž", "Szeged goulash"),
    ("pražen krompir", "Sautéed potatoes"),
    ("praženim krompirjem", "sautéed potatoes"),
    ("krompirjeva solata", "Potato salad"),
    ("krompirjevo solato", "potato salad"),
    ("pečen krompir", "Roasted potatoes"),
    ("pečenim krompirjem", "roasted potatoes"),
    ("pire krompir", "Mashed potatoes"),
    ("pire krompirjem", "mashed potatoes"),
    ("pomfri", "French fries"),
    ("mešana solata", "Mixed salad"),
    ("mešano solato", "mixed salad"),
    ("sezonska solata", "Seasonal salad"),
    ("sezonsko solato", "seasonal salad"),
    ("zeljna solata", "Cabbage salad"),
    ("dušeno zelje", "Braised cabbage"),
    ("dušenim zeljem", "braised cabbage"),
    ("kislo zelje", "Sauerkraut"),
    ("kislim zeljem", "sauerkraut"),
    ("kuhana zelenjava", "Boiled vegetables"),
    ("žar zelenjava", "Grilled vegetables"),
    ("zelenjava na žaru", "Grilled vegetables"),
    ("tatarska omaka", "Tartar sauce"),
    ("tatarsko omako", "tartar sauce"),
    ("gobova omaka", "Mushroom sauce"),
    ("gobovo omako", "mushroom sauce"),
    ("poprova omaka", "Peppercorn sauce"),
    ("sirova omaka", "Cheese sauce"),
    ("na žaru", "grilled"),
    ("v pečici", "oven-baked"),
    ("po domače", "house-style"),
]

WORD_DICT: dict[str, str] = {
    "pečen": "Roasted",
    "pečena": "Roasted",
    "pečeno": "Roasted",
    "ocvrt": "Fried",
    "ocvrta": "Fried",
    "ocvrto": "Fried",
    "kuhan": "Boiled",
    "kuhana": "Boiled",
    "dušen": "Braised",
    "dušena": "Braised",
    "polnjen": "Stuffed",
    "polnjena": "Stuffed",
    "kremna": "Creamy",
    "kremni": "Creamy",
    "domača": "Homemade",
    "domači": "Homemade",
    "domačimi": "homemade",
    "piščanec": "chicken",
    "piščančji": "chicken",
    "piščančja": "chicken",
    "puran": "turkey",
    "puranji": "turkey",
    "govedina": "beef",
    "goveji": "beef",
    "goveja": "beef",
    "svinjina": "pork",
    "svinjski": "pork",
    "svinjska": "pork",
    "telečji": "veal",
    "telečja": "veal",
    "jagnjetina": "lamb",
    "riba": "fish",
    "oslič": "hake",
    "orada": "sea bream",
    "brancin": "sea bass",
    "postrv": "trout",
    "losos": "salmon",
    "lignji": "calamari",
    "kalamari": "calamari",
    "škampi": "shrimp",
    "file": "fillet",
    "zrezek": "steak",
    "medaljoni": "medallions",
    "čufti": "meatballs",
    "čevapčiči": "čevapčiči",
    "klobasa": "sausage",
    "juha": "soup",
    "rižota": "risotto",
    "testenine": "pasta",
    "špageti": "spaghetti",
    "rezanci": "noodles",
    "njoki": "gnocchi",
    "špecli": "spaetzle",
    "paprikaš": "paprikash",
    "polenta": "polenta",
    "polento": "polenta",
    "riž": "rice",
    "rižem": "rice",
    "krompir": "potatoes",
    "krompirjem": "potatoes",
    "kvinoja": "quinoa",
    "kvinojo": "quinoa",
    "solata": "salad",
    "solato": "salad",
    "zelenjava": "vegetables",
    "zelenjavni": "vegetable",
    "zelenjavna": "vegetable",
    "špinača": "spinach",
    "špinačni": "spinach",
    "blitva": "Swiss chard",
    "blitvo": "Swiss chard",
    "gobe": "mushrooms",
    "gobami": "mushrooms",
    "jurčki": "porcini mushrooms",
    "parmezan": "parmesan",
    "parmezanom": "parmesan",
    "sir": "cheese",
    "sirom": "cheese",
    "sira": "cheese",
    "skuta": "cottage cheese",
    "korenje": "carrots",
    "korenčkom": "carrots",
    "čebula": "onion",
    "čebulo": "onion",
    "česen": "garlic",
    "paradižnik": "tomato",
    "paprika": "bell pepper",
    "buča": "pumpkin",
    "bučna": "pumpkin",
    "pastinakova": "parsnip",
    "pastinjakova": "parsnip",
    "pastinak": "parsnip",
    "pastinjak": "parsnip",
    "cvetačna": "cauliflower",
    "cvetača": "cauliflower",
    "brokolijeva": "broccoli",
    "brokoli": "broccoli",
    "porova": "leek",
    "por": "leek",
    "špargljeva": "asparagus",
    "šparglji": "asparagus",
    "kolerabina": "kohlrabi",
    "bučkina": "zucchini",
    "bučke": "zucchini",
    "grahova": "pea",
    "grah": "peas",
    "lečina": "lentil",
    "leča": "lentils",
    "korenčkova": "carrot",
    "krompirjeva": "potato",
    "gobova": "mushroom",
    "čebulna": "onion",
    "pesina": "beetroot",
    "rdeča pesa": "beetroot",
    "čičerika": "chickpeas",
    "enolončnica": "stew",
    "mineštra": "minestrone",
    "obara": "stew",
    "žličniki": "dumplings",
    "pečenka": "roast",
    "fižol": "beans",
    "polpeti": "patties",
    "omaka": "sauce",
    "omako": "sauce",
    "palačinke": "pancakes",
    "zavitek": "strudel",
    "torta": "cake",
    "sladoled": "ice cream",
    "in": "and",
    "z": "with",
    "s": "with",
    "v": "in",
    "na": "on",
    "brez": "without",
    "ter": "and",
}


def _load_cache() -> dict[str, str]:
    ensure_data_dirs()
    if not CACHE_FILE.exists():
        return {}
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cache(cache: dict[str, str]) -> None:
    ensure_data_dirs()
    try:
        CACHE_FILE.write_text(
            json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def _translate_online(text: str) -> Optional[str]:
    try:
        resp = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "sl", "tl": "en", "dt": "t", "q": text},
            timeout=4.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                translated = "".join(
                    seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]
                ).strip()
                if translated:
                    return translated
    except Exception:
        pass
    try:
        resp = requests.get(
            "https://api.mymemory.translated.net/get",
            params={"q": text, "langpair": "sl|en"},
            timeout=4.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            translated = (data.get("responseData", {}).get("translatedText") or "").strip()
            if translated and translated.lower() != text.lower():
                return translated
    except Exception:
        pass
    return None


def _translate_with_dictionary(text: str) -> str:
    work = text.strip()
    lower = work.lower()

    for sl_phrase, en_phrase in PHRASE_DICT:
        pattern = re.compile(re.escape(sl_phrase), re.IGNORECASE)
        if pattern.search(lower):
            work = pattern.sub(en_phrase, work)
            lower = work.lower()

    tokens = re.split(r"(\s+|,|;)", work)
    out: list[str] = []
    for tok in tokens:
        key = tok.lower()
        if key in WORD_DICT:
            out.append(WORD_DICT[key])
        else:
            out.append(tok)

    result = "".join(out).strip()
    result = re.sub(r"\s{2,}", " ", result)
    if result:
        result = result[0].upper() + result[1:]
    return result


def translate_sl_to_en(text: str) -> tuple[str, str]:
    clean = text.strip()
    if not clean:
        return "", "empty"

    cache = _load_cache()
    cache_key = clean.lower()
    if cache_key in cache and cache[cache_key]:
        return cache[cache_key], "cache"

    online = _translate_online(clean)
    if not online and "," in clean:
        parts = [p.strip() for p in clean.split(",") if p.strip()]
        translated_parts = [_translate_online(p) or _translate_with_dictionary(p) for p in parts]
        online = ", ".join(translated_parts)
    if online:
        online = online[0].upper() + online[1:] if len(online) > 1 else online.upper()
        cache[cache_key] = online
        _save_cache(cache)
        return online, "online"

    if "," in clean:
        parts = [p.strip() for p in clean.split(",") if p.strip()]
        fallback = ", ".join(_translate_with_dictionary(p) for p in parts)
        if fallback:
            fallback = fallback[0].upper() + fallback[1:] if len(fallback) > 1 else fallback.upper()
        return fallback, "dictionary"

    fallback = _translate_with_dictionary(clean)
    return fallback, "dictionary"


def translate_batch_sl_to_en(texts: list[str]) -> list[dict]:
    results: list[dict] = []
    for t in texts:
        translated, source = translate_sl_to_en(t)
        results.append({"source_text": t, "translated_text": translated, "source": source})
    return results


def save_translation_to_cache(source_text: str, translated_text: str) -> None:
    src = source_text.strip().lower()
    tr = translated_text.strip()
    if not src or not tr:
        return
    cache = _load_cache()
    cache[src] = tr
    _save_cache(cache)

