"""Frappes aériennes russes selon les bilans de l'armée de l'air ukrainienne (canal Telegram public).

Lecture via la prévisualisation web t.me/s/<canal> : pas de compte, pas d'API. Le texte est réduit
à du texte brut avant analyse. Les chiffres sont ceux déclarés par l'Ukraine (declared_by = UA).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.geo.oblasts import find_oblasts
from pipeline.telegram import crawl_channel, plain

log = logging.getLogger(__name__)

WAR_START = date(2022, 2, 24)
KYIV_OFFSET = timedelta(hours=2)

NUM_WORDS = {
    "одна": 1, "одну": 1, "однією": 1, "одною": 1, "два": 2, "дві": 2, "двома": 2, "три": 3, "трьома": 3,
    "чотири": 4, "чотирма": 4, "п'ять": 5, "п’ять": 5, "п'ятьма": 5, "п’ятьма": 5, "шість": 6, "шістьма": 6,
    "сім": 7, "сімома": 7, "вісім": 8, "вісьмома": 8, "дев'ять": 9, "дев’ять": 9, "дев'ятьма": 9,
    "дев’ятьма": 9, "десять": 10, "десятьма": 10,
}
_WORDS = "|".join(sorted((re.escape(w) for w in NUM_WORDS), key=len, reverse=True))
NUM = rf"(\d+(?:-[а-яії]+)?|{_WORDS})"
MONTHS = {"січня": 1, "лютого": 2, "березня": 3, "квітня": 4, "травня": 5, "червня": 6, "липня": 7,
          "серпня": 8, "вересня": 9, "жовтня": 10, "листопада": 11, "грудня": 12}
MODELS = ["Х-101", "Х-59", "Х-69", "Х-22", "Х-31", "Х-35", "Калібр", "Циркон", "Іскандер-М", "Іскандер-К",
          "Кинджал", "KN-23", "С-300", "С-400"]
_MODEL_RE = "|".join(re.escape(m) for m in MODELS)


def _n(token: str) -> int:
    token = token.lower()
    return NUM_WORDS[token] if token in NUM_WORDS else int(re.match(r"\d+", token).group())


_plain = plain


def _report_date(text: str, posted: datetime) -> date:
    m = re.search(r"У ніч на (\d{1,2}) ([а-яії]+)", text)
    local = (posted + KYIV_OFFSET).date()
    if m and m.group(2) in MONTHS:
        try:
            d = date(local.year, MONTHS[m.group(2)], int(m.group(1)))
            return d if d <= local else date(local.year - 1, d.month, d.day)
        except ValueError:  # coquille (« 31 лютого ») : on garde la date de publication
            return local
    return local


def _missiles_partial(attack: str) -> bool:
    """Vrai si un type de missile est cité sans nombre (ex. « балістичними ракетами Іскандер-М »)."""
    for m in re.finditer(rf"ракет\w*\s+[^\n;]{{0,15}}?({_MODEL_RE})", attack, re.I):
        before = attack[max(0, m.start() - 40):m.start()].split()[-3:]
        if not any(re.fullmatch(NUM, w.strip("–-(\"«»“”"), re.I) for w in before):
            return True
    return False


def parse_report(post: dict[str, Any]) -> dict[str, Any] | None:
    text = post["text"]
    m_enemy = re.search(r"противник (атакував|завдав)", text)
    if not m_enemy:
        return None
    start = text.rfind("\n", 0, m_enemy.start()) + 1  # début de la ligne, après le titre
    cut = re.search(r"Повітряний напад відбивали|💥|Станом на", text[start:])
    end = start + cut.start() if cut else len(text)
    attack, rest = text[start:end], text[end:]
    m_drones = re.search(rf"{NUM}\s+(?:[а-яії]+\s+){{0,2}}?(?:БпЛА|безпілотник)", attack, re.I)
    if not m_drones and "ракет" not in attack:
        return None
    missiles = sum(_n(m.group(1)) for m in re.finditer(rf"{NUM}\s+(?:[а-яії]+\s+){{0,2}}?ракет", attack, re.I))
    by_model: dict[str, int] = {}
    for m in re.finditer(rf"{NUM}\s+[^\d\n;:()]{{0,40}}?({_MODEL_RE})", attack, re.I):
        by_model[m.group(2)] = by_model.get(m.group(2), 0) + _n(m.group(1))

    headline = text.split("\n", 1)[0]
    d_m = d_d = None
    zones = (headline, rest) if re.search(r"ЗБИТО|ПОДАВЛЕНО", headline) else (rest,)
    for zone in zones:  # le titre (« ЗБИТО … ») d'abord, sinon le corps
        d_m = re.search(rf"{NUM}\s+(?:[а-яії]+\s+)?ракет", zone, re.I)
        d_d = re.search(rf"{NUM}\s+(?:[а-яії]+\s+){{0,2}}?(?:БпЛА|безпілотник)", zone, re.I)
        if d_m or d_d:
            break
    hits = re.search(r"влучання[^.]*?на\s+(\d+)\s+локаці", text)
    lost_re = rf"{NUM}\s+(?:[а-яії]+\s+)?(?:безпілотник|БпЛА|дрон)[^\n.]{{0,60}}?локаційно\s+втрачен"
    lost = re.search(lost_re, rest, re.I)
    posted = datetime.fromisoformat(post["datetime"])
    return {
        "date": _report_date(text, posted).isoformat(),
        "period": "day" if re.search(r"Протягом дня", text[:200]) else "night",
        "launched": {"missiles": missiles, "drones": _n(m_drones.group(1)) if m_drones else 0},
        "destroyed": {"missiles": _n(d_m.group(1)) if d_m else None, "drones": _n(d_d.group(1)) if d_d else None},
        "by_model": by_model,
        "hits_locations": int(hits.group(1)) if hits else None,
        "lost_ew": _n(lost.group(1)) if lost else None,
        "partial": _missiles_partial(attack),
        "post_id": post["id"],
        "post_url": post["url"],
    }


# --- Alertes en temps réel (« 🏍 Харківщина: реактивний БпЛА на Лозову ») -------------

WEAPONS: list[tuple[str, re.Pattern[str]]] = [
    ("balistique", re.compile(r"☄|баліст", re.I)),
    ("croisière", re.compile(r"крилат", re.I)),
    ("bombe guidée", re.compile(r"💣|КАБ|керован\w* авіаційн\w* бомб", re.I)),
    ("drone à réaction", re.compile(r"🏍|реактивн\w* БпЛА", re.I)),
    ("drone", re.compile(r"🛵|БпЛА|безпілотн|шахед", re.I)),
]


def parse_threat(post: dict[str, Any]) -> dict[str, Any] | None:
    """Alerte de menace -> {date, weapon, oblasts, text} ; None pour les autres messages (dont les bilans)."""
    text = post["text"]
    if not text or "противник" in text[:400] or "ЗБИТО" in text[:200]:
        return None
    line = text.split("\n", 1)[0][:300]
    weapon = next((w for w, rx in WEAPONS if rx.search(line)), None)
    oblasts = find_oblasts(line)
    if not weapon or not oblasts:
        return None
    local = (datetime.fromisoformat(post["datetime"]) + KYIV_OFFSET).date()
    return {"date": local.isoformat(), "weapon": weapon, "oblasts": oblasts, "text": line, "id": post["id"]}


def add_threats(days: dict[str, dict[str, dict[str, int]]], threats: list[dict[str, Any]]) -> None:
    """Ajoute aux comptes {date: {oblast: {arme: n}}} ; un texte répété le même jour compte une fois."""
    seen: set[tuple[str, str]] = set()
    for t in sorted(threats, key=lambda t: t["id"]):
        if (t["date"], t["text"]) in seen:
            continue
        seen.add((t["date"], t["text"]))
        day = days.setdefault(t["date"], {})
        for iso in t["oblasts"]:
            day.setdefault(iso, {})
            day[iso][t["weapon"]] = day[iso].get(t["weapon"], 0) + 1


def parse_post(post: dict[str, Any]) -> dict[str, Any] | None:
    r = parse_report(post)
    if r:
        return {**r, "kind": "report"}
    t = parse_threat(post)
    return {**t, "kind": "threat"} if t else None


ALERTS_RETENTION_DAYS = 400


def write_alerts(path: Path, src: dict, today: date, threats: list[dict[str, Any]]) -> None:
    prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    days = prev.get("days", {})
    add_threats(days, threats)
    cutoff = (today - timedelta(days=ALERTS_RETENTION_DAYS)).isoformat()
    days = {d: days[d] for d in sorted(days) if d >= cutoff}
    write_json_atomic(path, {
        "source": source_ref(src), "declared_by": src["declared_by"], "updated": today.isoformat(),
        "since": prev.get("since") or (min(days) if days else None), "weapons": [w for w, _ in WEAPONS],
        "days": days})


def _total(d: dict[str, Any]) -> int:
    return d["launched"]["missiles"] + d["launched"]["drones"]


def merge_days(existing: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un bilan par jour et par période (nuit/jour) : le plus important, les mises à jour étant plus petites."""
    def key(d: dict[str, Any]) -> tuple[str, str]:
        return d["date"], d.get("period", "night")

    by_key: dict[tuple[str, str], dict[str, Any]] = {key(d): d for d in existing}
    for d in new:
        cur = by_key.get(key(d))
        if cur is None or (_total(d), d["post_id"]) > (_total(cur), cur["post_id"]):
            by_key[key(d)] = d
    return [by_key[k] for k in sorted(by_key, key=lambda k: (k[0], k[1] != "night"))]


class AirforceCollector:
    """Bilans de l'armée de l'air : canal parcouru par pipeline.telegram.crawl_channel (état dans daily.json)."""

    name = "strikes_airforce"

    def __init__(self, max_pages: int = 300, delay: float = 1.0):
        self.max_pages = max_pages
        self.delay = delay
        self.data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["airforce_ua"]
        path = ctx.data_dir / "strikes" / "daily.json"
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        st = {
            "newest": state.get("newest_post_id", 0),
            "oldest": state.get("oldest_post_id"),
            "done": state.get("backfill_complete", False),
            "gaps": [list(g) for g in state.get("gaps", [])],
        }
        found: list[dict[str, Any]] = []
        try:
            crawl_channel(ctx.fetch, src["urls"]["feed"], st, parse_post, found,
                          max_pages=self.max_pages, delay=self.delay, backfill_until=WAR_START)
        finally:
            reports = [{k: v for k, v in f.items() if k != "kind"} for f in found if f["kind"] == "report"]
            alerts_path = ctx.data_dir / "strikes" / "alerts_by_oblast.json"
            write_alerts(alerts_path, src, ctx.today, [f for f in found if f["kind"] == "threat"])
            days = merge_days(state.get("days", []), reports)
            write_json_atomic(path, {
                "source": source_ref(src), "declared_by": src["declared_by"],
                "updated": ctx.today.isoformat(), "newest_post_id": st["newest"],
                "oldest_post_id": st["oldest"], "backfill_complete": st["done"], "gaps": st["gaps"],
                "days": days,
            })
            self.data_date = days[-1]["date"] if days else None
        return [path, alerts_path]
