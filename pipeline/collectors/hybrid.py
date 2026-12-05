"""Observatoire de la guerre hybride en Europe : sabotages, survols de drones, brouillage GNSS, câbles,
cyberattaques, désinformation, espionnage, flotte fantôme, instrumentalisation des frontières.

Trois origines :
- auto : flux spécialisés (sources.yaml, kind: hybrid) + fils OSINT et géopolitique déjà collectés,
  filtrés par mots-clés (catégorie ET pays européen hors Ukraine/Russie) ;
- manual : data/hybrid/incidents.yaml, saisi à la main avec source.
L'attribution n'est qu'un repérage : « Russie évoquée » signifie que l'article cite la Russie, pas une preuve.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from pipeline.collectors.geopolitics import parse_feed
from pipeline.collectors.osint import item_id
from pipeline.core import Context, write_json_atomic

log = logging.getLogger(__name__)
RETENTION_DAYS = 365

CATEGORIES: dict[str, str] = {
    "sabotage": r"sabota|arson|incendiar|rail(?:way)? (?:line )?(?:explosion|blast|damage)|explosive device|parcel bomb|"
                r"диверс|підпал|поджог|диверсі",
    "drones / espace aérien": r"drone (?:sighting|incursion|overflight)s?|drones? (?:\w+ ){0,2}(?:over|near|above) (?:the |an? )?(?:\w+ ){0,2}"
                              r"(?:airport|air ?base|base|military|power plant|port|naval|nuclear)|airport (?:closed|shut|suspend)|airspace (?:violation|violated|incursion)|"
                              r"violated .{0,20}airspace|shot down .{0,30}drone over|scrambled jets|balloons? from Belarus|"
                              r"порушенн\w+ повітрян|нарушени\w+ воздушн",
    "brouillage GNSS": r"GPS (?:jamming|interference|spoofing)|GNSS|jamming of (?:GPS|navigation)|spoofing",
    "câbles / infrastructures": r"undersea cable|subsea cable|data cable|power cable|Balticconnector|Estlink|pipeline damage|"
                                r"anchor drag|cable (?:damage|cut|severed)|critical infrastructure (?:attack|incident)",
    "cyber": r"cyber ?attack|hacker|ransomware|DDoS|APT ?28|APT ?29|Sandworm|Fancy Bear|Cozy Bear|NoName057|hacktivist|"
             r"кібератак|кибератак",
    "désinformation": r"disinformation|influence (?:operation|campaign)|Doppelg[aä]nger|Storm-1516|Matryoshka|Pravda network|"
                      r"election (?:interference|meddling)|fake news campaign|bot network|дезінформ|дезинформ",
    "espionnage": r"\bspy\b|spies|espionage|spying|charged with (?:spying|treason)|GRU (?:agent|officer|unit)|FSB (?:agent|officer)|"
                  r"intelligence (?:officer|agent)s? (?:expelled|arrested)|шпигун|шпион",
    "flotte fantôme": r"shadow fleet|dark fleet|sanctioned tanker|Eagle S|тіньов\w+ флот|теневого флота",
    "frontière / migrants": r"instrumentali[sz]|weaponi[sz](?:ed|ing) migra|migrants? (?:pushed|crossing) .{0,30}Belarus|"
                            r"border (?:provocation|incident) .{0,30}(?:Belarus|Russia)",
}
_CAT_RE = {k: re.compile(v, re.I) for k, v in CATEGORIES.items()}

# Pays européens suivis (hors Ukraine et Russie) : iso2 -> (nom FR, motifs EN/FR/UA/RU, centre lon/lat)
COUNTRIES: dict[str, tuple[str, str, tuple[float, float]]] = {
    "PL": ("Pologne", r"Poland|Polish|Warsaw|Pologne|Польщ|Польш", (19.4, 52.1)),
    "LT": ("Lituanie", r"Lithuania|Vilnius|Lituanie|Литв", (23.9, 55.3)),
    "LV": ("Lettonie", r"Latvia|Riga\b|Lettonie|Латві|Латви", (24.6, 56.9)),
    "EE": ("Estonie", r"Estonia|Tallinn|Estonie|Естоні|Эстони", (25.0, 58.7)),
    "FI": ("Finlande", r"Finland|Finnish|Helsinki|Finlande|Фінлянд|Финлянд", (25.7, 62.5)),
    "SE": ("Suède", r"Sweden|Swedish|Stockholm|Suède|Швеці|Швеци", (15.5, 60.5)),
    "NO": ("Norvège", r"Norway|Norwegian|Oslo|Norvège|Норвег", (9.5, 61.0)),
    "DK": ("Danemark", r"Denmark|Danish|Copenhagen|Danemark|Дані|Дани", (9.5, 56.0)),
    "DE": ("Allemagne", r"Germany|German\b|Berlin|Munich|Allemagne|Німеччин|Германи", (10.4, 51.2)),
    "FR": ("France", r"France|French|Paris\b|Франці|Франци", (2.4, 46.6)),
    "GB": ("Royaume-Uni", r"Britain|British|\bUK\b|United Kingdom|London|Royaume-Uni|Британі|Британи", (-1.9, 52.5)),
    "NL": ("Pays-Bas", r"Netherlands|Dutch|Amsterdam|Pays-Bas|Нідерланд|Нидерланд", (5.3, 52.2)),
    "BE": ("Belgique", r"Belgium|Belgian|Brussels|Belgique|Бельгі", (4.5, 50.6)),
    "CZ": ("Tchéquie", r"Czech|Prague|Tchèque|Чехі|Чехи", (15.3, 49.8)),
    "SK": ("Slovaquie", r"Slovakia|Slovak|Bratislava|Словаччин|Словаки", (19.5, 48.7)),
    "HU": ("Hongrie", r"Hungary|Hungarian|Budapest|Hongrie|Угорщин|Венгри", (19.4, 47.2)),
    "RO": ("Roumanie", r"Romania|Romanian|Bucharest|Roumanie|Румуні|Румыни", (24.9, 45.9)),
    "MD": ("Moldavie", r"Moldova|Moldovan|Chișinău|Chisinau|Moldavie|Молдов", (28.4, 47.2)),
    "BG": ("Bulgarie", r"Bulgaria|Bulgarian|Sofia\b|Bulgarie|Болгар", (25.5, 42.7)),
    "IT": ("Italie", r"Italy|Italian|Rome\b|Italie|Італі|Итали", (12.5, 42.8)),
    "ES": ("Espagne", r"Spain|Spanish|Madrid|Espagne|Іспані|Испани", (-3.7, 40.4)),
    "AT": ("Autriche", r"Austria|Austrian|Vienna|Autriche|Австрі|Австри", (14.5, 47.5)),
    "IE": ("Irlande", r"Ireland|Irish|Dublin|Irlande|Ірланд|Ирланд", (-8.0, 53.4)),
    "GE": ("Géorgie", r"Georgia(?!n? \(US)|Tbilisi|Géorgie|Грузі|Грузи", (43.4, 42.3)),
    "BY": ("Biélorussie", r"Belarus|Minsk|Lukashenko|Biélorussie|Білорус|Беларус", (28.0, 53.7)),
}
_COUNTRY_RE = {k: re.compile(v[1]) for k, v in COUNTRIES.items()}
_RUSSIA = re.compile(r"Russia|Kremlin|\bGRU\b|\bFSB\b|\bSVR\b|Wagner|Moscow|Росі|Росси|Кремл", re.I)


def categories_in(text: str) -> list[str]:
    return [k for k, rx in _CAT_RE.items() if rx.search(text)]


def countries_in(text: str) -> list[str]:
    return [k for k, rx in _COUNTRY_RE.items() if rx.search(text)]


def classify(title: str, text: str) -> dict[str, Any] | None:
    """Catégories cherchées dans titre + texte ; pays d'abord dans le titre (sinon le texte). None si hors sujet."""
    blob = f"{title}\n{text}"
    cats = categories_in(blob)
    countries = countries_in(title)
    if not countries:
        countries = countries_in(text)
        if len(countries) > 4:  # liste de participants (réunion, déclaration commune) : pas un incident localisé
            return None
    countries = [c for c in countries if c != "BY"] or countries  # la Biélorussie seule = acteur, pas cible
    if not cats or not countries:
        return None
    return {"categories": cats, "countries": countries,
            "attribution": "Russie évoquée" if _RUSSIA.search(blob) else "non attribuée"}


def _item(raw: dict[str, Any], source: dict[str, str], declared_by: str, origin: str, cls: dict[str, Any]) -> dict[str, Any]:
    return {"id": item_id(raw["url"]), "date": raw["date"], "title": raw["title"], "summary": raw.get("summary", "")[:400],
            "url": raw["url"], "source": source, "declared_by": declared_by, "origin": origin, **cls}


class HybridCollector:
    name = "hybrid"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        path = ctx.data_dir / "hybrid" / "incidents.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        new: list[dict[str, Any]] = []
        errors: dict[str, str] = {}
        for key, src in ctx.sources.items():
            if src.get("kind") != "hybrid":
                continue
            ref = {"name": src["name"], "url": src["urls"]["site"]}
            try:
                for raw in parse_feed(ctx.fetch(src["urls"]["feed"]), src["hosts"]):
                    if cls := classify(raw["title"], raw["summary"]):
                        new.append(_item(raw, ref, src["declared_by"], "auto", cls))
            except Exception as exc:  # une source en panne ne bloque pas les autres
                log.warning("source hybride %s en échec : %s", key, exc)
                errors[key] = f"{type(exc).__name__}: {exc}"[:200]
        # fils déjà collectés (OSINT, géopolitique)
        for rel, text_key in (("osint/feed.json", "text"), ("geopolitics/feed.json", "summary")):
            p = ctx.data_dir / rel
            for it in (json.loads(p.read_text(encoding="utf-8")).get("items", []) if p.exists() else []):
                if cls := classify(it["title"], it.get(text_key, "")):
                    new.append(_item({**it, "summary": it.get(text_key, "")}, it["source"], it["declared_by"], "auto", cls))
        # saisies manuelles
        manual_path = ctx.data_dir / "hybrid" / "incidents.yaml"
        manual = (yaml.safe_load(manual_path.read_text(encoding="utf-8")) or {}).get("items") or [] if manual_path.exists() else []
        for m in manual:
            new.append({"id": item_id(m["url"]), "date": f"{m['date']}T00:00:00+00:00", "title": m["title"],
                        "summary": m.get("summary", ""), "url": m["url"], "source": m["source"],
                        "declared_by": m.get("declared_by", "independent"), "origin": "manual",
                        "categories": m["categories"], "countries": m["countries"],
                        "attribution": m.get("attribution", "non attribuée")})

        cutoff = (datetime.combine(ctx.today, datetime.min.time(), UTC) - timedelta(days=RETENTION_DAYS)).isoformat()
        by_id = {i["id"]: i for i in prev.get("items", []) if i["origin"] == "auto"}  # le manuel est relu à chaque fois
        by_id.update({i["id"]: i for i in new})
        items = sorted((i for i in by_id.values() if i["date"] >= cutoff), key=lambda i: i["date"], reverse=True)
        self.data_date = items[0]["date"][:10] if items else None
        write_json_atomic(path, {
            "updated": ctx.today.isoformat(), "source_errors": errors,
            "categories": list(CATEGORIES),
            "countries": {k: {"name": v[0], "lon": v[2][0], "lat": v[2][1]} for k, v in COUNTRIES.items()},
            "items": items})
        return [path]
