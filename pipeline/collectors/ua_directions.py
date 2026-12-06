"""Directions (напрямки) de l'état-major ukrainien : nom canonique, libellé français, secteur et bataille suivis.

Le nom canonique est l'adjectif ukrainien au nominatif masculin (« Костянтинівський »), tel que l'état-major
l'emploie (« на Костянтинівському напрямку »). Une direction absente de la table est gardée sous son nom
(secteur et bataille inconnus). Le Курський напрямок (côté russe de la frontière) est toujours annoncé avec le
Північно-Слобожанський : on les fusionne.
"""
from __future__ import annotations

import re

# nom canonique -> (libellé français, secteur de data/forces/sectors.geojson ou None, id de bataille ou None)
DIRECTIONS: dict[str, tuple[str, str | None, str | None]] = {
    "Північно-Слобожанський": ("Slobojanchtchyna Nord (Soumy, Koursk)", "Nord (Soumy–Tchernihiv)", None),
    "Південно-Слобожанський": ("Slobojanchtchyna Sud (Kharkiv)", "Kharkiv", "vovchansk"),
    "Харківський": ("Kharkiv", "Kharkiv", "vovchansk"),
    "Вовчанський": ("Vovtchansk", "Kharkiv", "vovchansk"),
    "Куп’янський": ("Koupiansk", "Koupiansk", "kupiansk"),
    "Лиманський": ("Lyman", "Lyman–Siversk", "lyman"),
    "Сіверський": ("Siversk", "Lyman–Siversk", "lyman"),
    "Слов’янський": ("Sloviansk", "Kramatorsk–Kostiantynivka", "kramatorsk"),
    "Краматорський": ("Kramatorsk", "Kramatorsk–Kostiantynivka", "kramatorsk"),
    "Часовоярський": ("Tchassiv Iar", "Kramatorsk–Kostiantynivka", "kramatorsk"),
    "Бахмутський": ("Bakhmout", "Kramatorsk–Kostiantynivka", "kramatorsk"),
    "Костянтинівський": ("Kostiantynivka", "Kramatorsk–Kostiantynivka", "kostiantynivka"),
    "Торецький": ("Toretsk", "Kramatorsk–Kostiantynivka", "kostiantynivka"),
    "Покровський": ("Pokrovsk", "Pokrovsk", "pokrovsk"),
    "Добропільський": ("Dobropillia", "Pokrovsk", "pokrovsk"),
    "Курахівський": ("Kourakhove", "Pokrovsk", None),
    "Новопавлівський": ("Novopavlivka", "Pokrovsk", None),
    "Олександрівський": ("Oleksandrivka", "Houliaïpole–Velykomykhaïlivka", None),
    "Времівський": ("Vremivka", "Houliaïpole–Velykomykhaïlivka", None),
    "Гуляйпільський": ("Houliaïpole", "Houliaïpole–Velykomykhaïlivka", "huliaipole"),
    "Оріхівський": ("Orikhiv", "Zaporijjia", "zaporizhzhia"),
    "Запорізький": ("Zaporijjia", "Zaporijjia", "zaporizhzhia"),
    "Придніпровський": ("Dniepr (Kherson)", "Kherson–Dniepr", None),
    "Херсонський": ("Kherson", "Kherson–Dniepr", None),
    "Волинський": ("Volhynie (frontière biélorusse)", None, None),
    "Поліський": ("Polissia (frontière biélorusse)", None, None),
}
MERGED = {"Курський": "Північно-Слобожанський"}

# Ville qui donne son nom à une direction (« у самій Костянтинівці ») : sert seulement à rattacher une mention à
# cette direction quand le paragraphe n'en nomme aucune. La ville n'est jamais enregistrée.
TOWN_DIRECTION: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<!\w)Костянтинівк", re.I), "Костянтинівський"),
    (re.compile(r"(?<!\w)Покровськ(?!ому|ий|ого)", re.I), "Покровський"),
    (re.compile(r"(?<!\w)Куп[’'ʼ]янськ(?!ому|ий|ого)", re.I), "Куп’янський"),
    (re.compile(r"(?<!\w)Гуляйпол", re.I), "Гуляйпільський"),
    (re.compile(r"(?<!\w)Вовчанськ(?!ому|ий|ого)", re.I), "Вовчанський"),
]

_APOS = re.compile(r"[’'ʼ`]")
_ADJ = r"[А-ЯІЇЄҐ][а-яіїєґ’'ʼ`]+(?:-[А-ЯІЇЄҐ][а-яіїєґ’'ʼ`]+)?(?:ськ|цьк|зьк)"
_CASE = r"(?:ому|ий|ого|им|ім|их|ій)"
# « На Північно-Слобожанському і Курському напрямках », « Покровський напрямок », « на Оріхівському напрямку »
DIRECTION_RX = re.compile(rf"({_ADJ}{_CASE}(?:\s*(?:,|і|й|та)\s*{_ADJ}{_CASE})*)\s+напрям(?:ок|ку|ках|ки|ком)\b")
_ONE_ADJ = re.compile(rf"({_ADJ}){_CASE}")


def canonical(word: str) -> str:
    """« Куп'янському » -> « Куп’янський » (adjectif au nominatif, apostrophe typographique)."""
    m = _ONE_ADJ.fullmatch(_APOS.sub("’", word.strip()))
    name = f"{m[1]}ий" if m else word.strip()
    return MERGED.get(name, name)


def directions_in(fragment: str) -> list[str]:
    """Directions nommées dans un groupe « На A, B та C напрямках » (ordre du texte, sans doublon)."""
    out: list[str] = []
    for m in _ONE_ADJ.finditer(fragment):
        name = canonical(m[0])
        if name not in out:
            out.append(name)
    return out


def find_direction_groups(text: str) -> list[tuple[int, list[str]]]:
    """[(position, [directions])] pour chaque mention de direction(s) dans le texte."""
    return [(m.start(), directions_in(m[1])) for m in DIRECTION_RX.finditer(text)]


def town_direction(text: str) -> str | None:
    found = {d for rx, d in TOWN_DIRECTION if rx.search(text)}
    return found.pop() if len(found) == 1 else None


def info(name: str) -> dict[str, str | None]:
    fr, sector, battle = DIRECTIONS.get(name, (None, None, None))
    return {"label": fr or name, "sector": sector, "battle": battle}
