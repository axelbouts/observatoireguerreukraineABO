"""Formations ukrainiennes que le ministère russe de la Défense dit avoir frappées (revendication non vérifiée).

Source : bilan quotidien « Сводка Министерства обороны … о ходе проведения специальной военной операции » sur le canal
Telegram @mod_russia (même source que strikes_ru_mod). Chaque paragraphe de groupement (« Подразделения группировки
войск «Центр» … Нанесено поражение живой силе и технике трех механизированных, аэромобильной, двух штурмовых бригад …
ВСУ в районах населенных пунктов … ») est réduit à un NOMBRE de formations, par groupement et par jour, plus le nombre
de formations numérotées distinctes (« 128-й горно-штурмовой бригады »).

Règle de sécurité : seul ce qui précède « в район(ах) » est lu ; aucune localité, aucun numéro d'unité, aucune paire
unité-localité n'est enregistrée. Seuls des décomptes sont écrits.

Groupements russes -> secteurs de data/forces/sectors.geojson (zones de responsabilité, approximatives) :
- « Север »  : Nord (Soumy–Tchernihiv), Kharkiv (Vovtchansk)
- « Запад »  : Koupiansk, Lyman–Siversk (Lyman, Borova)
- « Южная » (« Юг ») : Lyman–Siversk (Siversk), Kramatorsk–Kostiantynivka
- « Центр »  : Pokrovsk (Pokrovsk, Dobropillia, Novopavlivka)
- « Восток » : Houliaïpole–Velykomykhaïlivka, Zaporijjia (est)
- « Днепр »  : Zaporijjia (Orikhiv), Kherson–Dniepr
Depuis mars 2026 le ministère ne publie plus ce bilan détaillé sur Telegram (seulement le paragraphe des frappes,
le reste renvoie vers la messagerie MAX, hors liste blanche) : la série s'arrête là, sauf reprise.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.telegram import crawl_channel, empty_state

MOSCOW_OFFSET = timedelta(hours=3)
BACKFILL_UNTIL = date(2025, 9, 1)

GROUPS: dict[str, dict[str, Any]] = {
    "Север": {"label": "Nord", "sectors": ["Nord (Soumy–Tchernihiv)", "Kharkiv"], "battles": ["vovchansk"]},
    "Запад": {"label": "Ouest", "sectors": ["Koupiansk", "Lyman–Siversk"], "battles": ["kupiansk", "lyman"]},
    "Южная": {"label": "Sud", "sectors": ["Lyman–Siversk", "Kramatorsk–Kostiantynivka"],
              "battles": ["lyman", "kramatorsk", "kostiantynivka"]},
    "Центр": {"label": "Centre", "sectors": ["Pokrovsk"], "battles": ["pokrovsk"]},
    "Восток": {"label": "Est", "sectors": ["Houliaïpole–Velykomykhaïlivka", "Zaporijjia"], "battles": ["huliaipole"]},
    "Днепр": {"label": "Dniepr", "sectors": ["Zaporijjia", "Kherson–Dniepr"], "battles": ["zaporizhzhia"]},
}
_GROUP_RX = re.compile(r"группировк\w*\s+(?:войск\s+)?«(Север|Запад|Юг|Центр|Восток|Днепр)»|«(Южн)\w*»\s+группировк",
                       re.I)
_SUMMARY = re.compile(r"о ходе проведения специальной военной операции", re.I)
_DATE = re.compile(r"по состоянию на (\d{1,2}) (\w+) (\d{4})")
MONTHS = {m: i + 1 for i, m in enumerate(["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
                                           "сентября", "октября", "ноября", "декабря"])}
NUM = {"двух": 2, "трех": 3, "трёх": 3, "четырех": 4, "четырёх": 4, "пяти": 5, "шести": 6, "семи": 7, "восьми": 8,
       "девяти": 9, "десяти": 10, "одиннадцати": 11, "двенадцати": 12}
_FORMATION = re.compile(r"бригад|полк|батальон|отряд|дивизи|корпус|центр|групп", re.I)
# « поражение [живой силе и технике | формированиям | подразделениям] <liste> в район… »
_HIT = re.compile(r"поражени\w*\s+(?:живой\s+силе\s+и\s+технике|формировани\w+|подразделени\w+"
                  r"|штурмов\w+\s+групп\w+)\s+"
                  r"(.+?)(?=\s+в\s+район|\s+у\s+населенн|\s+на\s+\w+\s+направлени|[.;]|$)", re.I | re.S)
_NUMBERED = re.compile(r"(?<![\w-])\d{1,3}-?(?:й|я|ой|ей|го|ого)\s+(?:[а-яё-]+\s+){0,3}"
                       r"(?:бригад|полк|батальон|отряд)",
                       re.I)


def count_formations(phrase: str) -> int:
    """« трех механизированных, аэромобильной, двух штурмовых бригад, бригады морской пехоты » -> 6."""
    phrase = re.sub(r"«[^»]*»", "", phrase)
    if not _FORMATION.search(phrase):
        return 0
    n = 0
    for tok in re.split(r",|\s+и\s+|\s+а\s+также\s+", phrase):
        words = tok.split()
        if not words:
            continue
        n += NUM.get(words[0].lower(), 1)
    return n


def group_of(match: re.Match[str]) -> str:
    g = (match[1] or match[2]).capitalize()
    return "Южная" if g in ("Юг", "Южн") else g


def parse_summary(post: dict[str, Any]) -> dict[str, Any] | None:
    """Bilan -> {date, post_id, url, groups: {groupement: {formations, numbered}}} (décomptes seulement)."""
    text = post["text"]
    if not _SUMMARY.search(text[:300]):
        return None
    m = _DATE.search(text[:300])
    try:
        day = date(int(m[3]), MONTHS[m[2].lower()], int(m[1])) if m else None
    except KeyError:
        day = None
    if day is None:
        day = (datetime.fromisoformat(post["datetime"]) + MOSCOW_OFFSET).date()
    groups: dict[str, dict[str, Any]] = {}
    current: str | None = None
    for par in re.split(r"\n\s*", text):
        if re.match(r"\W*Оперативно-тактической", par) or "противовоздушной обороны" in par:
            current = None
            continue
        if gm := _GROUP_RX.search(par):
            current = group_of(gm)
        if not current:
            continue
        g = groups.setdefault(current, {"formations": 0, "numbered": set()})
        for hm in _HIT.finditer(par):
            g["formations"] += count_formations(hm[1])
        for nm in _NUMBERED.finditer(par):
            ctx = par[nm.end():nm.end() + 60]
            if re.search(r"ВСУ|Украин|нацгвард|тероборон|противник", ctx + par[max(0, nm.start() - 40):nm.start()]):
                g["numbered"].add(re.match(r"\d+", nm[0])[0] + re.sub(r"\W", "", nm[0].split()[-1])[:5])
    groups = {k: {"formations": v["formations"], "numbered": len(v["numbered"])} for k, v in groups.items()
              if v["formations"] or v["numbered"]}
    if not groups:
        return None
    return {"date": day.isoformat(), "post_id": post["id"], "url": post["url"], "groups": groups}


def merge_days(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un bilan peut être en 2 parties (2 messages) : on additionne par jour, une fois par message."""
    by_post = {i["post_id"]: i for i in items}
    days: dict[str, dict[str, Any]] = {}
    for it in sorted(by_post.values(), key=lambda i: i["post_id"]):
        d = days.setdefault(it["date"], {"date": it["date"], "by_group": {}, "posts": []})
        d["posts"].append({"post_id": it["post_id"], "url": it["url"]})
        for g, v in it["groups"].items():
            cur = d["by_group"].setdefault(g, {"formations": 0, "numbered": 0})
            cur["formations"] += v["formations"]
            cur["numbered"] += v["numbered"]
    return [days[k] for k in sorted(days)]


class RuModUaClaimsCollector:
    name = "ru_mod_claims_ua"
    data_date: str | None = None

    def __init__(self, max_pages: int = 150, delay: float = 1.0):
        self.max_pages, self.delay = max_pages, delay

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["ru_mod"]
        path = ctx.data_dir / "forces" / "ru_mod_claims_ua.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        st = prev.get("state") or empty_state()
        found: list[dict[str, Any]] = []
        error = None
        try:
            crawl_channel(ctx.fetch, src["urls"]["feed"], st, parse_summary, found, max_pages=self.max_pages,
                          delay=self.delay, backfill_until=BACKFILL_UNTIL)
        except Exception as exc:  # canal en panne : on garde ce qui a été lu
            error = f"{type(exc).__name__}: {exc}"[:200]
        by_day = {d["date"]: d for d in prev.get("days", [])}
        by_day.update({d["date"]: d for d in merge_days(found)})  # un jour relu remplace l'ancien
        days = [by_day[k] for k in sorted(by_day)]
        self.data_date = days[-1]["date"] if days else None
        write_json_atomic(path, {
            "source": source_ref(src), "declared_by": "RU", "updated": ctx.today.isoformat(), "error": error,
            "note": ("Revendication non vérifiée du ministère russe de la Défense : nombre de formations ukrainiennes "
                     "dites frappées, par groupement russe. Ni localités ni numéros d'unités ne sont conservés."),
            "groups": GROUPS, "state": st, "last_summary": self.data_date, "days": days})
        return [path]
