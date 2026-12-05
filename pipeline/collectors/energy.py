"""Guerre énergétique.

1) Ukraine : messages publics d'Ukrenergo (Telegram) -> par jour : coupures programmées annoncées (part des
   régions, nombre de « files » de coupure), coupures d'urgence par région, attaques sur le réseau et régions
   privées de courant. Déclarant : Ukraine.
2) Russie : frappes signalées sur des sites pétroliers (raffineries, dépôts, terminaux), repérées dans le fil
   OSINT et rattachées à une ville connue ; recoupement avec les feux de forte puissance (NASA FIRMS) à moins
   de 25 km dans les 48 h. La ville est celle du site, pas sa position exacte.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.collectors.strikes_airforce import KYIV_OFFSET, MONTHS
from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.geo.oblasts import find_oblasts
from pipeline.geo.weekly import GEOD
from pipeline.telegram import crawl_channel, empty_state

CAMPAIGN_START = datetime(2022, 10, 1).date()  # début des frappes systématiques sur le réseau ukrainien

# --- Ukrenergo -------------------------------------------------------------

_RESTRICT = re.compile(r"обмеження споживання", re.I)
_TOMORROW = re.compile(r"Завтра,\s*(\d{1,2})\s+([а-яії]+)", re.I)
_SCOPE = re.compile(r"у\s+(більшості|частині|усіх|всіх)\s+(?:областей|регіонів)", re.I)
_QUEUES = re.compile(r"від\s+(\d+(?:[.,]\d+)?)\s+до\s+(\d+(?:[.,]\d+)?)\s+черг", re.I)
_EMERGENCY = re.compile(r"аварійн\w*\s+відключен", re.I)
_ATTACK = re.compile(r"(атак|обстріл|удар)\w*[^.]{0,80}енерг|енерг\w*[^.]{0,40}(атак|обстріл|удар)|"
                     r"ворож\w*\s+(атак|обстріл|удар)", re.I)
_EMERGENCY_SENT = re.compile(r"[^.!]*аварійн\w*\s+відключен[^.!]*", re.I)
_DEENERGIZED = re.compile(r"[^.]*знеструмлен[^.]*", re.I)


def _local_date(post: dict[str, Any]):
    return (datetime.fromisoformat(post["datetime"]) + KYIV_OFFSET).date()


def parse_ukrenergo(post: dict[str, Any]) -> dict[str, Any] | None:
    """Un message -> {date, kind, ...} ; None si sans intérêt (communication institutionnelle…)."""
    text, local = post["text"], _local_date(post)
    base = {"id": post["id"], "url": post["url"]}
    if _RESTRICT.search(text[:120]) and (m := _TOMORROW.search(text)) and m[2].lower() in MONTHS:
        try:
            d = local.replace(month=MONTHS[m[2].lower()], day=int(m[1]))
        except ValueError:
            return None
        if d < local - timedelta(days=2):  # « завтра, 1 січня » publié le 31 décembre
            d = d.replace(year=d.year + 1)
        scope = _SCOPE.search(text)
        q = _QUEUES.search(text)
        return {**base, "date": d.isoformat(), "kind": "schedule",
                "hourly": bool(re.search(r"погодинних відключень", text, re.I)),
                "industry": bool(re.search(r"обмеження потужності", text, re.I)),
                "scope": {"більшості": "most", "частині": "part", "усіх": "all", "всіх": "all"}.get(
                    scope[1].lower(), "part") if scope else None,
                "queues_max": float(q[2].replace(",", ".")) if q else None}
    emergency = bool(_EMERGENCY.search(text))
    attack = bool(_ATTACK.search(text))
    if not (emergency or attack):
        return None
    dark = sorted({iso for s in _DEENERGIZED.findall(text) for iso in find_oblasts(s)})
    return {**base, "date": local.isoformat(), "kind": "incident", "attack": attack,
            "emergency_oblasts": sorted({iso for s in _EMERGENCY_SENT.findall(text) for iso in find_oblasts(s)}), "deenergized_oblasts": dark}


def merge_energy_days(days: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    for r in sorted(records, key=lambda r: r["id"]):
        d = days.setdefault(r["date"], {"schedule": None, "attack": False, "emergency_oblasts": [],
                                         "deenergized_oblasts": [], "posts": []})
        if r["kind"] == "schedule":
            d["schedule"] = {k: r[k] for k in ("hourly", "industry", "scope", "queues_max")}
        else:
            d["attack"] = d["attack"] or r["attack"]
            d["emergency_oblasts"] = sorted(set(d["emergency_oblasts"]) | set(r["emergency_oblasts"]))
            d["deenergized_oblasts"] = sorted(set(d["deenergized_oblasts"]) | set(r["deenergized_oblasts"]))
        if r["url"] not in d["posts"] and len(d["posts"]) < 6:
            d["posts"].append(r["url"])
    return dict(sorted(days.items()))


class UkrenergoCollector:
    name = "energy_ukrenergo"
    data_date: str | None = None

    def __init__(self, max_pages: int = 60, delay: float = 1.0):
        self.max_pages, self.delay = max_pages, delay

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["ukrenergo"]
        path = ctx.data_dir / "energy" / "ukrenergo.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        st = prev.get("state") or empty_state()
        found: list[dict[str, Any]] = []
        try:
            crawl_channel(ctx.fetch, src["urls"]["feed"], st, parse_ukrenergo, found,
                          max_pages=self.max_pages, delay=self.delay, backfill_until=CAMPAIGN_START)
        finally:
            days = merge_energy_days(prev.get("days", {}), found)
            self.data_date = max(days) if days else None
            write_json_atomic(path, {"source": source_ref(src), "declared_by": src["declared_by"],
                                     "updated": ctx.today.isoformat(), "state": st, "days": days})
        return [path]


# --- Frappes sur l'industrie pétrolière russe --------------------------------

# Villes de sites pétroliers régulièrement visés : (nom FR, motifs EN/RU/UA, lon, lat du centre-ville)
OIL_TOWNS: dict[str, tuple[str, str, float, float]] = {
    "ryazan": ("Riazan", r"Ryazan|Рязан", 39.74, 54.63),
    "volgograd": ("Volgograd", r"Volgograd|Волгоград", 44.52, 48.71),
    "saratov": ("Saratov", r"Saratov|Саратов", 46.03, 51.53),
    "syzran": ("Syzran", r"Syzran|Сызран|Сизран", 48.47, 53.16),
    "novokuibyshevsk": ("Novokouïbychevsk", r"Novokuibyshevsk|Novokuybyshevsk|Новокуйбышевск|Новокуйбишевськ", 49.94, 53.10),
    "samara": ("Samara", r"Samara|Самар", 50.15, 53.20),
    "kstovo": ("Kstovo (Nijni Novgorod)", r"Kstovo|Кстово|Nizhny Novgorod|Нижн\w+ Новгород", 44.21, 56.15),
    "yaroslavl": ("Iaroslavl", r"Yaroslavl|Ярослав", 39.89, 57.63),
    "kirishi": ("Kirichi", r"Kirishi|Кириш", 32.02, 59.45),
    "ust_luga": ("Oust-Louga", r"Ust-Luga|Усть-Луг", 28.31, 59.68),
    "primorsk": ("Primorsk", r"Primorsk|Приморськ|Приморск", 28.61, 60.36),
    "novorossiysk": ("Novorossiisk", r"Novorossiysk|Новоросійськ|Новороссийск", 37.77, 44.72),
    "tuapse": ("Touapsé", r"Tuapse|Туапсе", 39.07, 44.10),
    "afipsky": ("Afipski", r"Afipsk|Афипск|Афіпськ", 38.84, 44.90),
    "ilsky": ("Ilski", r"Ilsky|Ilskiy|Ильск|Ільськ", 38.56, 44.84),
    "slavyansk": ("Slaviansk-na-Koubani", r"Slavyansk-na-Kubani|Славянск-на-Кубани|Слов.янськ-на-Кубані", 38.13, 45.26),
    "krasnodar": ("Krasnodar", r"Krasnodar|Краснодар", 38.98, 45.04),
    "novoshakhtinsk": ("Novochakhtinsk", r"Novoshakhtinsk|Новошахтинск|Новошахтинськ", 39.93, 47.76),
    "bryansk": ("Briansk", r"Bryansk|Брянськ|Брянск", 34.36, 53.24),
    "orel": ("Orel", r"\bOryol\b|\bOrel\b|Орл[іе]|Орел", 36.08, 52.97),
    "kursk": ("Koursk", r"Kursk|Курськ|Курск", 36.19, 51.73),
    "belgorod": ("Belgorod", r"Belgorod|Бєлгород|Белгород", 36.59, 50.60),
    "voronezh": ("Voronej", r"Voronezh|Воронеж", 39.20, 51.66),
    "tambov": ("Tambov", r"Tambov|Тамбов", 41.45, 52.72),
    "ufa": ("Oufa", r"\bUfa\b|Уф[аи]", 55.96, 54.74),
    "salavat": ("Salavat", r"Salavat|Салават", 55.93, 53.36),
    "orsk": ("Orsk", r"\bOrsk\b|Орськ|Орск", 58.57, 51.23),
    "ukhta": ("Oukhta", r"Ukhta|Ухт", 53.68, 63.56),
    "almetyevsk": ("Almetievsk", r"Almetyevsk|Альметьевск|Альметьєвськ", 52.30, 54.90),
    "nizhnekamsk": ("Nijnekamsk", r"Nizhnekamsk|Нижнекамск|Нижньокамськ", 51.82, 55.64),
    "feodosia": ("Féodossia (Crimée)", r"Feodosi|Феодосі|Феодоси", 35.38, 45.03),
    "sevastopol": ("Sébastopol (Crimée)", r"Sevastopol|Севастопол", 33.52, 44.62),
    "taganrog": ("Taganrog", r"Taganrog|Таганрог", 38.90, 47.21),
    "rostov": ("Rostov-sur-le-Don", r"Rostov|Ростов", 39.72, 47.24),
    "azov": ("Azov", r"\bAzov\b|\bАзов[іе]?\b", 39.42, 47.11),
    "perm": ("Perm", r"\bPerm\b|Перм", 56.25, 58.01),
    "omsk": ("Omsk", r"\bOmsk\b|Омськ|Омск", 73.37, 54.99),
    "kaleikino": ("Kaleïkino (Almetievsk)", r"Kaleikino|Калейкин", 52.30, 54.90),
    "efremov": ("Efremov (Toula)", r"Yefremov|Efremov|Єфремов|Ефремов", 38.12, 53.15),
}
_TOWN_RE = {k: re.compile(v[1]) for k, v in OIL_TOWNS.items()}
_OIL = re.compile(r"нафтопереробн|НПС|refiner|oil (?:depot|terminal|facility|refinery|pumping)|fuel depot|НПЗ|нафтопереробн|нефтеперераб|"
                  r"нафтобаз|нефтебаз|нафтов\w+ термінал|нефтян\w+ терминал|нафтоперекачувальн|нефтеперекачивающ", re.I)
_HIT = re.compile(r"strike|struck|hit|attack|drone|fire|blaze|explosion|ураж|атак|удар|пожеж|пожар|вибух|взрыв|дрон|БпЛА|БПЛА", re.I)
NEAR_KM = 25
FIRE_WINDOW = timedelta(hours=48)


_CLAIM = re.compile(r"ураж|уразил|влучан|атакува|удар", re.I)


def parse_gs_oil(post: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Message de l'état-major ukrainien revendiquant une frappe sur un site pétrolier -> événements par ville."""
    text = post["text"]
    lead = text[:700]
    if not (_OIL.search(lead) and _CLAIM.search(lead)):
        return None
    towns = [k for k, rx in _TOWN_RE.items() if rx.search(lead)]
    if not towns:
        return None
    title = text.split("\n", 1)[0][:200]
    return [{"town": t, "date": post["datetime"], "title": title, "url": post["url"],
             "source": "État-major ukrainien", "declared_by": "UA", "origin": "claim"} for t in towns]


def oil_events(osint_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in osint_items:
        blob = f"{it['title']}\n{it.get('text', '')}"
        if not (_OIL.search(blob) and _HIT.search(blob)):
            continue
        towns = [k for k, rx in _TOWN_RE.items() if rx.search(it["title"])] or \
                [k for k, rx in _TOWN_RE.items() if rx.search(blob)][:1]
        for t in towns:
            out.append({"town": t, "date": it["date"], "title": it["title"], "url": it["url"],
                        "source": it["source"]["name"], "declared_by": it["declared_by"], "origin": "press"})
    return out


def fire_near(event: dict[str, Any], points: list[dict[str, Any]], min_frp: float) -> dict[str, Any] | None:
    _, _, lon, lat = OIL_TOWNS[event["town"]]
    t0 = datetime.fromisoformat(event["date"])
    best = None
    for p in points:
        if p["frp"] < min_frp:
            continue
        tp = datetime.fromisoformat(f"{p['date']}T{p['time'][:2]}:{p['time'][2:]}:00+00:00")
        if abs(tp - t0) > FIRE_WINDOW:
            continue
        d = GEOD.inv(lon, lat, p["lon"], p["lat"])[2] / 1000
        if d <= NEAR_KM and (best is None or p["frp"] > best["frp"]):
            best = {"frp": p["frp"], "lat": p["lat"], "lon": p["lon"], "km": round(d, 1), "date": p["date"]}
    return best


GS_BACKFILL_UNTIL = datetime(2024, 1, 1).date()
# Villes qui sont aussi des noms de région (« Краснодарський край », « Ростовська область »…) : écartées quand
# le même message cite un site plus précis.
REGIONAL = {"krasnodar", "rostov", "samara", "volgograd", "saratov", "belgorod", "kursk", "bryansk", "voronezh"}


def drop_regional(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_url: dict[str, set[str]] = {}
    for e in events:
        by_url.setdefault(e["url"], set()).add(e["town"])
    return [e for e in events if not (e["town"] in REGIONAL and by_url[e["url"]] - REGIONAL)]


class RussianOilStrikesCollector:
    """Revendications de l'état-major ukrainien (canal parcouru, état persistant) + presse du fil OSINT."""

    name = "energy_ru_oil"
    data_date: str | None = None

    def __init__(self, max_pages: int = 60, delay: float = 1.0):
        self.max_pages, self.delay = max_pages, delay

    def collect(self, ctx: Context) -> list[Path]:
        path = ctx.data_dir / "energy" / "ru_oil.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        st = prev.get("state") or empty_state()
        claims: list[list[dict[str, Any]]] = []
        errors: dict[str, str] = {}
        src = ctx.sources.get("general_staff_ua")
        if src:
            try:
                crawl_channel(ctx.fetch, src["urls"]["feed"], st, parse_gs_oil, claims,
                              max_pages=self.max_pages, delay=self.delay, backfill_until=GS_BACKFILL_UNTIL)
            except Exception as exc:  # le canal en panne n'empêche pas d'écrire ce qui a été lu
                errors["general_staff_ua"] = f"{type(exc).__name__}: {exc}"[:200]
        osint_p, firms_p = ctx.data_dir / "osint" / "feed.json", ctx.data_dir / "firms" / "fires.json"
        items = json.loads(osint_p.read_text(encoding="utf-8")).get("items", []) if osint_p.exists() else []
        firms = json.loads(firms_p.read_text(encoding="utf-8")) if firms_p.exists() else {"points": [], "high_frp_mw": 50}
        by_key = {(e["town"], e["url"]): e for e in prev.get("events", [])}
        for e in [e for group in claims for e in group] + oil_events(items):
            old = by_key.get((e["town"], e["url"]), {})
            fire = fire_near(e, firms["points"], firms["high_frp_mw"]) or old.get("fire")
            by_key[(e["town"], e["url"])] = {**e, "fire": fire}
        events = sorted(drop_regional(list(by_key.values())), key=lambda e: e["date"], reverse=True)
        self.data_date = events[0]["date"][:10] if events else None
        write_json_atomic(path, {
            "updated": ctx.today.isoformat(), "state": st, "source_errors": errors,
            "towns": {k: {"name": v[0], "lon": v[2], "lat": v[3]} for k, v in OIL_TOWNS.items()},
            "events": events})
        return [path]
