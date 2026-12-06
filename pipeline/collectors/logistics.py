"""Frappes signalées sur la logistique militaire, vue par ses effets (ne télécharge rien).

Règle de sécurité : on ne localise jamais un dépôt ou un site actif. On ne reprend que des frappes ou incendies
déjà publiés par une source attribuée, à la position que donne cette source (ville ou localité citée, jamais affinée),
avec le camp qui les déclare.

Entrées (jeux de données existants) :
- energy/ru_oil.json : frappes revendiquées sur des sites pétroliers (raffineries, dépôts, terminaux), ville du site ;
- osint/feed.json : messages du fil OSINT dont le texte décrit une frappe sur une cible logistique, rattachés à la
  première localité citée ; le fichier est cumulatif (le fil ne garde que quelques jours) ;
- firms/fires.json : feux de forte puissance (NASA FIRMS) à moins de FIRE_KM d'un événement, à ± FIRE_DAYS jours
  -> « feu confirmé par satellite ». Un feu n'est pas une preuve de frappe : seulement une concordance.

Classement par mots-clés sur le texte de la cible (titre, puis texte), premier type trouvé dans l'ordre de TYPES :
raffinerie, terminal ou station de pompage pétrolier, dépôt de carburant, dépôt de munitions, aérodrome, pont,
infrastructure ferroviaire, entrepôt / base logistique. Les événements pétroliers sans précision dans le titre
deviennent « site pétrolier ». Pour le fil OSINT, il faut en plus un verbe de frappe (_STRIKE) et une localité.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from pipeline.collectors.osint import Gazetteer
from pipeline.core import Context, write_json_atomic
from pipeline.geo.weekly import GEOD

FIRE_KM = 3.0
FIRE_DAYS = 2
PRECISION = "ville ou localité citée par la source"

TYPES: list[tuple[str, str, re.Pattern[str]]] = [
    ("raffinerie", "Raffinerie", re.compile(r"НПЗ|нафтопереробн|нефтеперераб|refiner", re.I)),
    ("terminal_petrolier", "Terminal ou station de pompage pétrolier", re.compile(
        r"(?:нафтов|нефтян|нафто|нефте|oil)\w*\s+термінал|терминал|oil\s+terminal|\bНПС\b|нафтоперекачувальн|"
        r"нефтеперекачивающ|pumping\s+station|перекачувальн", re.I)),
    ("depot_carburant", "Dépôt de carburant", re.compile(
        r"нафтобаз|нефтебаз|fuel\s+(?:depot|storage)|oil\s+depot|\bПММ\b|паливно-мастильн|горюче-смазочн|\bГСМ\b|"
        r"склад\w*\s+(?:пального|палива|топлива)", re.I)),
    ("depot_munitions", "Dépôt de munitions", re.compile(
        r"боєприпас|боеприпас|ammunition|\bammo\b|арсенал|arsenal", re.I)),
    ("aerodrome", "Aérodrome", re.compile(r"аеродром|аэродром|airfield|air\s?base|авіабаз|авиабаз", re.I)),
    ("pont", "Pont", re.compile(r"\bміст\b|\bмост(?:а|у|ом|ы|і|и)?\b|\bbridges?\b|переправ", re.I)),
    ("ferroviaire", "Infrastructure ferroviaire", re.compile(
        r"залізнич|железнодорож|railway|\brail(?:road)?\b|локомотив|locomotive|ешелон|эшелон|\bдепо\b", re.I)),
    ("entrepot", "Entrepôt ou base logistique", re.compile(
        r"\bсклад(?:и|ів|у|ах|ом|ы|ов)?\s+(?:з\s|із\s|для\s|с\s|зброї|вооружени|техніки|техники|матеріальн|материальн|"
        r"МТЗ|БпЛА|БПЛА|дронів|дронов|ракет)|складськ|складск|warehouse|логістичн\w*\s+(?:центр|хаб|вузол|об.єкт)|"
        r"логистическ\w*\s+(?:центр|хаб|узел|объект)|logistics?\s+(?:hub|cent(?:er|re)|base|facility)|"
        r"supply\s+(?:depot|hub|base)", re.I)),
]
TYPE_LABELS = {k: label for k, label, _ in TYPES} | {"petrole": "Site pétrolier (sans précision)"}
_STRIKE = re.compile(r"удар|ураж|уразил|атак|влучан|вибух|взрыв|пожеж|пожар|знищ|уничтож|поражен|"
                     r"\bhit\b|struck|strike|attack|explosion|blaze|\bfire\b|destroy", re.I)


OIL_TYPES = ("raffinerie", "terminal_petrolier", "depot_carburant")


def classify(text: str, only: tuple[str, ...] | None = None) -> str | None:
    """Type de cible logistique d'un texte (premier type de TYPES trouvé, parmi `only` si donné), None si aucun."""
    for key, _, rx in TYPES:
        if (only is None or key in only) and rx.search(text):
            return key
    return None


def _id(url: str, place: str) -> str:
    return hashlib.sha1(f"{url}|{place}".encode()).hexdigest()[:12]


def from_oil(oil: dict[str, Any]) -> list[dict[str, Any]]:
    """Frappes sur des sites pétroliers (energy/ru_oil.json) : ville du site telle que nommée par la source.

    Le titre peut citer d'autres cibles (aérodrome…) situées ailleurs : seuls les types pétroliers sont retenus."""
    towns = oil.get("towns", {})
    out = []
    for e in oil.get("events", []):
        town = towns.get(e["town"])
        if not town:
            continue
        out.append({"id": _id(e["url"], e["town"]), "date": e["date"][:10], "lon": town["lon"], "lat": town["lat"],
                    "place": town["name"], "precision": PRECISION, "type": classify(e["title"], OIL_TYPES) or "petrole",
                    "title": e["title"], "source": {"name": e["source"], "url": e["url"]},
                    "declared_by": e["declared_by"], "origin": "ru_oil"})
    return out


_SENTENCE = re.compile(r"(?<=[.!?\n])\s+")
# rétrospectives, revues de presse et récapitulatifs : pas un événement du jour
_RECAP = re.compile(r"\bsince\b|how life|anniversar|річниц|годовщин|итоги|главное|підсумк|дайджест|digest|recap", re.I)


def from_osint(feed: dict[str, Any], gazetteer: Gazetteer) -> list[dict[str, Any]]:
    """Messages du fil OSINT décrivant une frappe sur une cible logistique.

    Une même phrase doit contenir la cible (TYPES), un verbe de frappe et une localité du répertoire OSINT : la
    position est celle de cette localité (centre-ville), une seule par message et par localité.
    """
    places = feed.get("places", {})
    out, seen = [], set()
    for it in feed.get("items", []):
        if _RECAP.search(it["title"]):
            continue
        for sentence in _SENTENCE.split(f"{it['title']}\n{it.get('text', '')}"):
            kind = classify(sentence)
            if not kind or not _STRIKE.search(sentence):
                continue
            for place in gazetteer.find(sentence):
                if place not in places or (it["url"], place) in seen:
                    continue
                seen.add((it["url"], place))
                out.append({"id": _id(it["url"], place), "date": it["date"][:10], "lon": places[place]["lon"],
                            "lat": places[place]["lat"], "place": place, "precision": PRECISION, "type": kind,
                            "title": it["title"][:200], "excerpt": sentence.strip()[:280],
                            "source": {"name": it["source"]["name"], "url": it["url"]},
                            "declared_by": it["declared_by"], "origin": "osint"})
    return out


def fire_near(event: dict[str, Any], points: list[dict[str, Any]], min_frp: float) -> dict[str, Any] | None:
    """Feu FIRMS de forte puissance le plus intense à ≤ FIRE_KM de l'événement, à ± FIRE_DAYS jours."""
    d0 = date.fromisoformat(event["date"])
    best = None
    for p in points:
        if p["frp"] < min_frp or abs(date.fromisoformat(p["date"]) - d0) > timedelta(days=FIRE_DAYS):
            continue
        km = GEOD.inv(event["lon"], event["lat"], p["lon"], p["lat"])[2] / 1000
        if km <= FIRE_KM and (best is None or p["frp"] > best["frp"]):
            best = {"frp": p["frp"], "lat": p["lat"], "lon": p["lon"], "km": round(km, 1), "date": p["date"]}
    return best


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


class LogisticsStrikesCollector:
    name = "strikes_logistics"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        path = ctx.data_dir / "strikes" / "logistics.json"
        prev = _read(path)
        firms = _read(ctx.data_dir / "firms" / "fires.json")
        points, min_frp = firms.get("points", []), firms.get("high_frp_mw", 50.0)
        by_id = {e["id"]: e for e in prev.get("events", [])}
        gazetteer = Gazetteer.load(ctx.data_dir / "forces" / "sectors.geojson")
        fresh = from_oil(_read(ctx.data_dir / "energy" / "ru_oil.json")) + \
            from_osint(_read(ctx.data_dir / "osint" / "feed.json"), gazetteer)
        for e in fresh:
            old = by_id.get(e["id"], {})
            by_id[e["id"]] = {**e, "fire": fire_near(e, points, min_frp) or old.get("fire")}
        events = sorted(by_id.values(), key=lambda e: (e["date"], e["id"]), reverse=True)
        self.data_date = events[0]["date"] if events else None
        write_json_atomic(path, {
            "updated": ctx.today.isoformat(), "types": TYPE_LABELS, "fire_km": FIRE_KM, "fire_days": FIRE_DAYS,
            "firms_available": bool(firms), "events": events})
        return [path]
