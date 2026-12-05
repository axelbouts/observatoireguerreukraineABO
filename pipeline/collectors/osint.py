"""Fil OSINT : flux RSS et canaux Telegram publics en liste blanche (sources.yaml, kind: osint).

Sécurité : texte brut uniquement (HTML supprimé), liens limités aux URL https de l'hôte de la source,
aucun média embarqué. Chaque item porte sa source et le camp de la source (declared_by).
Lieux : repérés par un gazetteer (pipeline/osint/places.yaml) -> coordonnées et secteur.
Confirmation (heuristique) : même lieu et même thème rapportés par ≥ 2 sources distinctes en 36 h.
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from shapely.geometry import Point, shape

from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.telegram import crawl_channel, empty_state

log = logging.getLogger(__name__)

PLACES_PATH = Path(__file__).parents[1] / "osint" / "places.yaml"
RETENTION_DAYS = 30
MAX_TEXT = 500
CONFIRM_WINDOW = timedelta(hours=36)

TAGS: dict[str, str] = {
    "frappe": r"strike|missile|shell|bomb|attack|удар|ракет|обстр|атак|бомб",
    "drones": r"drone|uav|shahed|geran|дрон|бпла|безпілот|беспилот|шахед",
    "combat": (r"offensive|assault|advance|captur|liberat|frontline|front line"
               r"|штурм|наступ|звільн|захоп|освобо|продвиж|позиці|позици"),
    "diplomatie": (r"talks|negotiat|ceasefire|sanction|summit|peace"
                   r"|переговор|перемир|санкц|саміт|саммит|мирн\w* план"),
    "énergie": r"energy|power grid|power plant|blackout|refiner|oil depot|енерг|энерг|нпз|нафто|нефте|електро|электро",
    "pertes": r"killed|casualt|injured|wounded|загин|убит|поранен|ранен|жертв",
}
_TAG_RE = {k: re.compile(v, re.I) for k, v in TAGS.items()}
_RELEVANT = re.compile(r"ukrain|украин|україн|russia.{0,20}war|kremlin|zelensk|putin", re.I)


def plain_text(fragment: str) -> str:
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", fragment or "", flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"\n\s*\n+", "\n", text)).strip()


def safe_url(url: str, hosts: list[str]) -> str | None:
    """URL https d'un hôte de la source, sinon None (jamais de javascript:, data:, http:)."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return None
    if parts.scheme != "https" or parts.hostname not in hosts:
        return None
    return parts.geturl()


class Gazetteer:
    def __init__(self, places: dict[str, dict], sectors: dict | None):
        self.places = places
        self._re = {name: re.compile(r"(?<!\w)(?:" + "|".join(re.escape(s) for s in p["stems"]) + ")", re.I)
                    for name, p in places.items()}
        self._sectors = [(f["properties"]["name"], shape(f["geometry"])) for f in (sectors or {}).get("features", [])]

    @classmethod
    def load(cls, sectors_path: Path) -> Gazetteer:
        places = yaml.safe_load(PLACES_PATH.read_text(encoding="utf-8"))
        sectors = json.loads(sectors_path.read_text(encoding="utf-8")) if sectors_path.exists() else None
        return cls(places, sectors)

    def find(self, text: str) -> list[str]:
        return [name for name, rx in self._re.items() if rx.search(text)]

    def sector(self, place: str) -> str | None:
        p = self.places[place]
        pt = Point(p["lon"], p["lat"])
        return next((name for name, geom in self._sectors if geom.contains(pt)), None)


def tags_for(text: str) -> list[str]:
    return [k for k, rx in _TAG_RE.items() if rx.search(text)]


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat()


def parse_rss(xml: bytes, hosts: list[str]) -> list[dict[str, Any]]:
    root = ET.fromstring(xml)
    out = []
    for it in root.iter("item"):
        url = safe_url(it.findtext("link") or "", hosts)
        title = plain_text(it.findtext("title") or "")
        pub = it.findtext("pubDate")
        if not (url and title and pub):
            continue
        try:
            when = parsedate_to_datetime(pub)
        except (TypeError, ValueError):
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        out.append({"url": url, "title": title[:200], "text": plain_text(it.findtext("description") or "")[:MAX_TEXT],
                    "date": _iso(when)})
    return out


def telegram_item(post: dict[str, Any]) -> dict[str, Any] | None:
    text = post["text"].strip()
    if not text:
        return None
    first, _, rest = text.partition("\n")
    title = re.sub(r"^[^\w«\"(]+", "", first).strip()[:200] or "(sans titre)"
    return {"url": post["url"], "title": title, "text": rest.strip()[:MAX_TEXT],
            "date": _iso(datetime.fromisoformat(post["datetime"]))}


def item_id(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:12]


def enrich(raw: dict[str, Any], key: str, src: dict[str, Any], gaz: Gazetteer) -> dict[str, Any] | None:
    blob = f"{raw['title']}\n{raw['text']}"
    if src.get("filter") and not _RELEVANT.search(blob):
        return None
    places = gaz.find(blob)
    return {
        "id": item_id(raw["url"]), "source_key": key, "source": source_ref(src), "declared_by": src["declared_by"],
        "date": raw["date"], "title": raw["title"], "text": raw["text"], "url": raw["url"],
        "tags": tags_for(blob), "places": places,
        "sectors": sorted({s for p in places if (s := gaz.sector(p))}),
        "confidence": "non confirmé",
    }


def _norm_title(t: str) -> str:
    return re.sub(r"\W+", " ", t.lower()).strip()


def mark_confirmed(items: list[dict[str, Any]]) -> None:
    """confirmé si un autre item d'une autre source partage un lieu et un thème à moins de 36 h."""
    for it in items:
        it["confidence"] = "non confirmé"
    dated = [(datetime.fromisoformat(i["date"]), i) for i in items]
    for i, (di, a) in enumerate(dated):
        for dj, b in dated[i + 1:]:
            if a["source_key"] == b["source_key"] or abs(di - dj) > CONFIRM_WINDOW:
                continue
            if set(a["places"]) & set(b["places"]) and set(a["tags"]) & set(b["tags"]):
                a["confidence"] = b["confidence"] = "confirmé"


def merge(existing: list[dict], new: list[dict], today: datetime) -> list[dict]:
    """Dédoublonne (id, puis titre identique d'une même source), garde 30 jours, du plus récent au plus ancien."""
    by_id = {i["id"]: i for i in existing}
    by_id.update({i["id"]: i for i in new})
    cutoff = _iso(today - timedelta(days=RETENTION_DAYS))
    seen, out = set(), []
    for it in sorted(by_id.values(), key=lambda i: i["date"], reverse=True):
        k = (it["source_key"], _norm_title(it["title"]))
        if it["date"] < cutoff or k in seen:
            continue
        seen.add(k)
        out.append(it)
    return out


class OsintCollector:
    name = "osint"
    data_date: str | None = None

    def __init__(self, tg_pages: int = 6, delay: float = 1.0):
        self.tg_pages = tg_pages
        self.delay = delay

    def collect(self, ctx: Context) -> list[Path]:
        path = ctx.data_dir / "osint" / "feed.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        states: dict[str, Any] = prev.get("telegram_state", {})
        gaz = Gazetteer.load(ctx.data_dir / "forces" / "sectors.geojson")
        new: list[dict[str, Any]] = []
        errors: dict[str, str] = {}
        for key, src in ctx.sources.items():
            if src.get("kind") != "osint":
                continue
            try:
                if src["osint_kind"] == "rss":
                    raws = parse_rss(ctx.fetch(src["urls"]["feed"]), src["hosts"])
                else:
                    st = states.setdefault(key, empty_state())
                    raws = []
                    crawl_channel(ctx.fetch, src["urls"]["feed"], st, telegram_item, raws,
                                  max_pages=self.tg_pages, delay=self.delay, backfill_until=None)
                new += [e for r in raws if (e := enrich(r, key, src, gaz))]
            except Exception as exc:  # une source en panne ne bloque pas le fil
                log.warning("source OSINT %s en échec : %s", key, exc)
                errors[key] = f"{type(exc).__name__}: {exc}"[:200]
        n_sources = sum(1 for s in ctx.sources.values() if s.get("kind") == "osint")
        if n_sources and len(errors) == n_sources:
            raise RuntimeError("toutes les sources OSINT sont en échec : " + "; ".join(errors.values()))
        now = datetime.combine(ctx.today, datetime.min.time(), UTC) + timedelta(days=1)
        items = merge(prev.get("items", []), new, now)
        mark_confirmed(items)
        self.data_date = items[0]["date"][:10] if items else None
        write_json_atomic(path, {"updated": ctx.today.isoformat(), "source_errors": errors,
                                 "telegram_state": states, "places": {
                                     n: {"lat": p["lat"], "lon": p["lon"]} for n, p in gaz.places.items()},
                                 "items": items})
        return [path]
