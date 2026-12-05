"""Observatoire géopolitique : déclarations des États sur la guerre.

Trois origines, toujours étiquetées :
- official : flux officiels (RSS/Atom) en liste blanche (sources.yaml, kind: geopolitics) ;
- press_gdelt : déclarations reprises par de grands médias, via l'API GDELT DOC (best effort, limitée en débit) ;
- press_osint : items « diplomatie » du fil OSINT dont le titre cite un acteur étatique.
Acteur et thèmes sont repérés par mots-clés (titre d'abord). Texte brut, liens https de l'hôte de la source.
"""
from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from pipeline.collectors.osint import item_id, plain_text
from pipeline.core import Context, write_json_atomic

log = logging.getLogger(__name__)

RETENTION_DAYS = 120
ATOM = "{http://www.w3.org/2005/Atom}"

ACTORS: dict[str, dict[str, str]] = {
    "UA": {"label": "Ukraine", "declared_by": "UA",
           "terms": r"Zelensk|Ukrainian (?:president|foreign minist|government|defen[cs]e minist)|Kyiv (?:says|said|warns|urges|calls)|Зеленськ|МЗС України|Зеленск"},
    "RU": {"label": "Russie", "declared_by": "RU",
           "terms": r"Kremlin|Putin|Peskov|Lavrov|Zakharova|Russian (?:foreign ministry|president|defen[cs]e ministry)|Moscow (?:says|said|warns)|Кремл|Путин|Пєсков|Песков|Лавров|Захаров|Foreign Ministry Spokeswoman|Foreign Minister Sergey"},
    "US": {"label": "États-Unis", "declared_by": "other:US",
           "terms": r"White House|State Department|Pentagon|Trump|Washington (?:says|said|warns)|U\.?S\.? (?:president|administration|envoy|secretary)|Білий дім|Трамп|Белый дом"},
    "FR": {"label": "France", "declared_by": "other:FR",
           "terms": r"Macron|Élysée|Elysee|French (?:president|foreign minist|government)|Paris (?:says|said)|Макрон"},
    "DE": {"label": "Allemagne", "declared_by": "other:DE",
           "terms": r"Merz|German (?:chancellor|government|foreign minist|defen[cs]e minist)|Berlin (?:says|said)|Bundesregierung|Мерц"},
    "GB": {"label": "Royaume-Uni", "declared_by": "other:GB",
           "terms": r"Downing Street|British (?:prime minister|government|foreign secretary|defen[cs]e secretary)|UK (?:prime minister|government|foreign secretary)|London (?:says|said)"},
    "EU": {"label": "Union européenne", "declared_by": "other:EU",
           "terms": r"European Commission|European Council|von der Leyen|Kallas|\bEU (?:leaders|foreign|ministers|says|said|sanctions|package)|Council of the EU|Єврокоміс|Еврокомис"},
    "CN": {"label": "Chine", "declared_by": "other:CN",
           "terms": r"Beijing|Xi Jinping|Chinese (?:foreign ministry|president|government)|China (?:says|said|urges|calls)|Пекін|Пекин|Сі Цзіньпін|Си Цзиньпин"},
    "NATO": {"label": "OTAN", "declared_by": "other:NATO",
             "terms": r"\bNATO\b|Rutte|\bНАТО\b"},
}
_ACTOR_RE = {k: re.compile(v["terms"], re.I) for k, v in ACTORS.items()}

THEMES: dict[str, str] = {
    "aide militaire": r"military (?:aid|assistance|support)|weapons? (?:for|to|deliver|supply)|arms (?:for|to|deliver|supply)|aid package|air defen[cs]e|Patriot|F-16|Tomahawk|Taurus|missiles? for|ammunition|PURL|допомог|зброї|оруж|ППО",
    "sanctions": r"sanction|shadow fleet|price cap|frozen assets|reparations loan|санкц|теньов|тіньов",
    "négociations": r"talks|negotiat|ceasefire|cease-fire|peace (?:plan|deal|process|summit|consultation|and security|talks)|truce|security guarantees|переговор|перемир|мирн",
    "énergie": r"energy|gas|oil|nuclear (?:power )?plant|Zaporizhzhia NPP|grid|енерг|энерг|нафт|нефт",
    "escalade": r"nuclear (?:weapon|threat|doctrine|test)|escalat|red line|threat|militari[sz]ation|ядерн|ескалац|эскалац|загроз|угроз",
}
_THEME_RE = {k: re.compile(v, re.I) for k, v in THEMES.items()}
_WAR = re.compile(r"ukrain|russia|kyiv|kiev|moscow|kremlin|zelensk|putin|україн|украин|росі|росси", re.I)


def actors_in(text: str) -> list[str]:
    return [k for k, rx in _ACTOR_RE.items() if rx.search(text)]


def themes_in(text: str) -> list[str]:
    return [k for k, rx in _THEME_RE.items() if rx.search(text)]


def _https(url: str, hosts: list[str]) -> str | None:
    parts = urlsplit((url or "").strip())
    if parts.scheme not in ("http", "https") or parts.hostname not in hosts:
        return None
    return parts._replace(scheme="https").geturl()  # les flux officiels publient parfois des liens http


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            d = parsedate_to_datetime(s)
        except (TypeError, ValueError):
            return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def parse_feed(xml: bytes, hosts: list[str]) -> list[dict[str, Any]]:
    """RSS 2.0 ou Atom -> [{url, title, summary, date}] (texte brut, liens https de l'hôte)."""
    root = ET.fromstring(xml)
    out = []
    for it in root.iter("item"):
        when = it.findtext("pubDate") or it.findtext(f"{ATOM}updated")  # le Conseil de l'UE utilise a10:updated
        out.append((it.findtext("link"), it.findtext("title"), it.findtext("description"), when))
    for e in root.iter(f"{ATOM}entry"):
        link = e.find(f"{ATOM}link")
        out.append((link.get("href") if link is not None else None, e.findtext(f"{ATOM}title"),
                    e.findtext(f"{ATOM}summary"), e.findtext(f"{ATOM}updated") or e.findtext(f"{ATOM}published")))
    items = []
    for link, title, summary, when in out:
        url, d, t = _https(link or "", hosts), _date(when), plain_text(title or "")
        if url and d and t:
            items.append({"url": url, "title": t[:300], "summary": plain_text(summary or "")[:400],
                          "date": d.astimezone(UTC).replace(microsecond=0).isoformat()})
    return items


def parse_gdelt(body: bytes) -> list[dict[str, Any]]:
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:  # GDELT renvoie du texte brut quand il limite le débit
        raise ValueError(f"GDELT : réponse non JSON ({body[:80]!r})") from exc
    out = []
    for a in data.get("articles", []):
        parts = urlsplit(a.get("url", ""))
        if parts.scheme not in ("http", "https") or not parts.hostname:
            continue
        try:
            d = datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        except (KeyError, ValueError):
            continue
        out.append({"url": parts._replace(scheme="https").geturl(), "title": plain_text(a.get("title", ""))[:300],
                    "domain": a.get("domain", parts.hostname), "date": d.isoformat()})
    return out


# Requête GDELT unique (la longueur est limitée) : un ou deux termes par acteur, l'acteur est ensuite détecté dans le titre.
GDELT_TERMS = '(Zelensky OR Kremlin OR Putin OR "White House" OR Macron OR Merz OR "Downing Street" OR "von der Leyen" OR Beijing OR NATO)'


def make_item(raw: dict, actor: str, origin: str, source: dict, extra_text: str = "") -> dict[str, Any]:
    blob = f"{raw['title']} {extra_text}"
    return {"id": item_id(raw["url"]), "actor": actor, "origin": origin,
            "declared_by": ACTORS[actor]["declared_by"] if origin == "official" else "independent",
            "date": raw["date"], "title": raw["title"], "summary": raw.get("summary", ""), "url": raw["url"],
            "source": source, "themes": themes_in(blob)}


class GeopoliticsCollector:
    name = "geopolitics"
    data_date: str | None = None


    def collect(self, ctx: Context) -> list[Path]:
        path = ctx.data_dir / "geopolitics" / "feed.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        new: list[dict[str, Any]] = []
        errors: dict[str, str] = {}

        for key, src in ctx.sources.items():
            if src.get("kind") != "geopolitics":
                continue
            ref = {"name": src["name"], "url": src["urls"]["site"]}
            try:
                if key == "gdelt":  # une seule requête (limite : 1 toutes les 5 s), acteur détecté dans le titre
                    q = f"{GDELT_TERMS} Ukraine (" + " OR ".join(f"domainis:{d}" for d in src["domains"]) + ")"
                    url = (f"{src['urls']['api']}?query={quote(q)}&mode=artlist&format=json"
                           "&maxrecords=250&timespan=2d&sort=datedesc")
                    for a in parse_gdelt(ctx.fetch(url)):
                        if not _WAR.search(a["title"]):
                            continue
                        for actor in actors_in(a["title"]):
                            new.append({**make_item(a, actor, "press_gdelt",
                                                    {"name": a["domain"], "url": f"https://{a['domain']}"}),
                                        "id": item_id(f"{a['url']}#{actor}")})
                    continue
                rx = re.compile(src["filter"], re.I) if src.get("filter") else None
                for raw in parse_feed(ctx.fetch(src["urls"]["feed"]), src["hosts"]):
                    if rx and not rx.search(f"{raw['title']} {raw['summary']}"):
                        continue
                    new.append(make_item(raw, src["actor"], "official", ref, raw["summary"]))
            except Exception as exc:  # une source en panne ne bloque pas les autres
                log.warning("source géopolitique %s en échec : %s", key, exc)
                errors[key] = f"{type(exc).__name__}: {exc}"[:200]

        # items « diplomatie » du fil OSINT qui citent un acteur dans le titre
        osint_path = ctx.data_dir / "osint" / "feed.json"
        if osint_path.exists():
            for it in json.loads(osint_path.read_text(encoding="utf-8")).get("items", []):
                if "diplomatie" not in it["tags"]:
                    continue
                for actor in actors_in(it["title"]):
                    new.append({**make_item(it, actor, "press_osint", it["source"], it["text"]),
                                "id": item_id(f"{it['url']}#{actor}")})

        cutoff = (datetime.combine(ctx.today, datetime.min.time(), UTC) - timedelta(days=RETENTION_DAYS)).isoformat()
        by_id = {i["id"]: i for i in prev.get("items", [])}
        by_id.update({i["id"]: i for i in new})
        items = sorted((i for i in by_id.values() if i["date"] >= cutoff), key=lambda i: i["date"], reverse=True)
        if not items and errors:
            raise RuntimeError("aucune déclaration collectée : " + "; ".join(errors.values()))
        self.data_date = items[0]["date"][:10] if items else None
        write_json_atomic(path, {"updated": ctx.today.isoformat(), "source_errors": errors,
                                 "actors": {k: v["label"] for k, v in ACTORS.items()}, "items": items})
        return [path]
