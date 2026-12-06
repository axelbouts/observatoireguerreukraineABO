"""Régions (oblasts) d'Ukraine : reconnaissance dans un texte (UA/RU/EN) et rattachement d'un point."""
from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

from shapely.geometry import Point, shape

OBLASTS_PATH = Path(__file__).parents[2] / "data" / "geo" / "oblasts.geojson"

# iso -> débuts de mots : adjectif UA, forme en -щина, adjectif RU, nom EN. « Київ » compte pour UA-32.
STEMS: dict[str, list[str]] = {
    "UA-71": ["Черкаськ", "Черкащин", "Черкас", "Черкасск", "Cherkasy"],
    "UA-74": ["Чернігівськ", "Чернігівщин", "Чернігів", "Черниговск", "Chernihiv"],
    "UA-77": ["Чернівецьк", "Буковин", "Чернівц", "Черновицк", "Chernivtsi"],
    "UA-43": ["Крим", "Крым", "Crimea", "Севастопол", "Sevastopol"],
    "UA-12": ["Дніпропетровськ", "Дніпропетровщин", "Дніпр", "Днепропетровск", "Днепр", "Dnipro"],
    "UA-14": ["Донецьк", "Донеччин", "Донецк", "Donetsk"],
    "UA-26": ["Івано-Франківськ", "Прикарпатт", "Ивано-Франковск", "Ivano-Frankivsk"],
    "UA-63": ["Харківськ", "Харківщин", "Харків", "Харьковск", "Харьков", "Kharkiv"],
    "UA-65": ["Херсонськ", "Херсонщин", "Херсон", "Kherson"],
    "UA-68": ["Хмельницьк", "Хмельниччин", "Хмельницк", "Khmelnytskyi"],
    "UA-32": ["Київськ", "Київщин", "Київ", "Києв", "Киевск", "Киев", "Kyiv"],
    "UA-35": ["Кіровоградськ", "Кіровоградщин", "Кропивницьк", "Кировоградск", "Kirovohrad", "Kropyvnytskyi"],
    "UA-09": ["Луганськ", "Луганщин", "Луганск", "Luhansk"],
    "UA-46": ["Львівськ", "Львівщин", "Львів", "Львовск", "Львов", "Lviv"],
    "UA-48": ["Миколаївськ", "Миколаївщин", "Миколаїв", "Николаевск", "Николаев", "Mykolaiv"],
    "UA-51": ["Одеськ", "Одещин", "Одес", "Одесск", "Odesa", "Odessa"],
    "UA-53": ["Полтавськ", "Полтавщин", "Полтав", "Poltava"],
    "UA-56": ["Рівненськ", "Рівненщин", "Рівн", "Ровенск", "Rivne"],
    "UA-59": ["Сумськ", "Сумщин", "Суми", "Сумах", "Сумск", "Сумы", "Sumy"],
    "UA-61": ["Тернопільськ", "Тернопільщин", "Тернопіл", "Тернопольск", "Ternopil"],
    "UA-05": ["Вінницьк", "Вінниччин", "Вінниц", "Винницк", "Vinnytsia"],
    "UA-07": ["Волинськ", "Волин", "Волынск", "Volyn"],
    "UA-21": ["Закарпатськ", "Закарпатт", "Закарпатск", "Zakarpattia"],
    "UA-23": ["Запорізьк", "Запоріжж", "Запорожск", "Запорож", "Zaporizhzhia"],
    "UA-18": ["Житомирськ", "Житомирщин", "Житомир", "Zhytomyr"],
}
_RX = {iso: re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(s) for s in stems) + ")", re.I)
       for iso, stems in STEMS.items()}


def find_oblasts(text: str) -> list[str]:
    return [iso for iso, rx in _RX.items() if rx.search(text)]


def oblast_positions(text: str) -> dict[str, int]:
    """iso -> position de la première mention dans le texte."""
    return {iso: m.start() for iso, rx in _RX.items() if (m := rx.search(text))}


@cache
def _shapes() -> list[tuple[str, object]]:
    fc = json.loads(OBLASTS_PATH.read_text(encoding="utf-8"))
    return [(f["properties"]["iso"], shape(f["geometry"])) for f in fc["features"]]


def oblast_of(lon: float, lat: float, max_deg: float = 0.3) -> str | None:
    """Oblast contenant le point (ou le plus proche à moins de max_deg : Kyiv-ville est un trou du polygone)."""
    pt = Point(lon, lat)
    best = None
    for iso, geom in _shapes():
        if geom.contains(pt):
            return iso
        d = geom.distance(pt)
        if d <= max_deg and (best is None or d < best[1]):
            best = (iso, d)
    return best[0] if best else None
