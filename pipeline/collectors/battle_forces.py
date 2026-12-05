"""Forces en présence par bataille : saisie sourcée (data/battles/forces.yaml) + relevé automatique OSINT.

Chaque unité a un point d'ancrage indicatif dans la zone de la bataille (pas de position précise), une période de
présence, une source et un niveau de confiance (confirmée / probable / signalée). Les unités relevées dans le fil
OSINT (30 jours) sont « signalées », ancrées sur la localité clé citée, et cèdent la place à une saisie de la même
unité.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from pipeline.collectors.battles import _dist_km
from pipeline.collectors.forces import find_units
from pipeline.core import Context, write_json_atomic

KINDS = {"mécanisé", "assaut", "aéroporté", "infanterie de marine", "motorisé", "blindé", "artillerie", "drones",
         "défense territoriale", "garde nationale", "autre"}
ECHELONS = {"bataillon", "régiment", "brigade", "division", "corps", "armée"}
CONFIDENCE = {"confirmée", "probable", "signalée"}
SIDES = {"UA", "RU"}
DECLARED = {"UA", "RU", "independent"}
REQUIRED = ("battle", "side", "unit", "kind", "echelon", "anchor", "anchor_label", "start", "confidence",
            "declared_by", "source")

# (motif, valeur) : premier qui correspond, sur la désignation en minuscules
_KIND_RX = [
    (r"дшб|десант|airborne|air assault|aéroport", "aéroporté"),
    (r"мп\b|морск|морськ|marine|naval infantry", "infanterie de marine"),
    (r"мотострелк|motori[sz]ed|motoris", "motorisé"),
    (r"тбр|танк|tank|blind", "blindé"),
    (r"абр|артил|artiller", "artillerie"),
    (r"тро|територ|territorial", "défense territoriale"),
    (r"шбр|штурм|assault|assaut", "assaut"),
    (r"мбр|меха|mechani|mécanis", "mécanisé"),
]
_ECHELON_RX = [
    (r"дивизи|дивізі|division", "division"), (r"полк|regiment|régiment", "régiment"),
    (r"corps|корпус", "corps"), (r"\barmy\b|арми|армі", "armée"), (r"батальй|батальон|battalion", "bataillon"),
    (r"бр\b|бригад|brigade", "brigade"),
]
_RU_WORDS = re.compile(r"мотострелков|гвардейск|морской пехоты|дивизи|полк[аеу]?\b", re.I)
_UA_WORDS = re.compile(r"механізован|штурмов|морської піхоти|дивізі|окрем", re.I)


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode() or s.lower()


def classify(name: str) -> tuple[str, str]:
    low = name.lower()
    kind = next((v for rx, v in _KIND_RX if re.search(rx, low)), "autre")
    echelon = next((v for rx, v in _ECHELON_RX if re.search(rx, low)), "brigade")
    return kind, echelon


def infer_side(name: str, side: str | None) -> str | None:
    if side:
        return side
    if _RU_WORDS.search(name):
        return "RU"
    if _UA_WORDS.search(name):
        return "UA"
    return None


def unit_key(u: dict[str, Any]) -> tuple[str, str, str]:
    m = re.search(r"\d{1,3}", u["unit"])
    return u["side"], m.group(0) if m else _norm(u["unit"]), u["echelon"]


def _day(v: Any) -> str | None:
    if v is None:
        return None
    return v.isoformat() if isinstance(v, date) else date.fromisoformat(str(v)).isoformat()


def load_manual(items: list[dict[str, Any]], battles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Valide les saisies ; ValueError explicite au premier problème."""
    by_id = {b["id"]: b for b in battles}
    out = []
    for i, e in enumerate(items):
        where = f"forces.yaml, entrée {i + 1} ({e.get('unit', '?')})"
        missing = [k for k in REQUIRED if e.get(k) in (None, "")]
        if missing:
            raise ValueError(f"{where} : champs manquants {missing}")
        b = by_id.get(e["battle"])
        if b is None:
            raise ValueError(f"{where} : bataille inconnue {e['battle']}")
        checks = [(e["side"] in SIDES, "camp"), (e["kind"] in KINDS, "type"), (e["echelon"] in ECHELONS, "échelon"),
                  (e["confidence"] in CONFIDENCE, "confiance"), (e["declared_by"] in DECLARED, "déclarant"),
                  (str(e["source"].get("url", "")).startswith("https://") and bool(e["source"].get("name")), "source")]
        for ok, label in checks:
            if not ok:
                raise ValueError(f"{where} : {label} invalide")
        lon, lat = e["anchor"]
        if _dist_km(lon, lat, *b["center"]) > b["radius_km"] * 2:
            raise ValueError(f"{where} : ancre hors de la zone de la bataille")
        start, end = _day(e["start"]), _day(e.get("end"))
        if end is not None and end < start:
            raise ValueError(f"{where} : fin avant le début")
        keys = ("battle", "side", "unit", "kind", "echelon", "anchor_label", "confidence", "declared_by")
        u = {k: e[k] for k in keys}
        u |= {"anchor": [float(lon), float(lat)], "start": start, "end": end, "origin": "saisie",
              "source": {"name": e["source"]["name"], "url": e["source"]["url"]}}
        if e.get("note"):
            u["note"] = str(e["note"])
        out.append(u)
    return out


def osint_units(items: list[dict[str, Any]], battles: list[dict[str, Any]], since: str) -> list[dict[str, Any]]:
    out = []
    for it in items:
        if it["date"] < since:
            continue
        text = f"{it['title']}\n{it.get('text', '')}"
        low = text.lower()
        for b in battles:
            loc = next((loc for loc in b.get("localities", [])
                        if any(a.lower() in low for a in [loc["name"], *loc.get("aliases", [])])), None)
            if loc is None:
                continue
            for name, side in find_units(text):
                s = infer_side(name, side)
                if s is None:
                    continue
                kind, echelon = classify(name)
                d = it["date"][:10]
                out.append({"battle": b["id"], "side": s, "unit": name, "kind": kind, "echelon": echelon,
                            "anchor": [loc["lon"], loc["lat"]], "anchor_label": loc["name"], "start": d, "end": d,
                            "confidence": "signalée", "declared_by": it["declared_by"], "origin": "osint",
                            "source": {"name": it["source"]["name"], "url": it["url"]}})
    return out


class BattleForcesCollector:
    name = "battle_forces"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        battles = yaml.safe_load((ctx.data_dir / "battles" / "battles.yaml").read_text(encoding="utf-8"))["items"]
        fpath = ctx.data_dir / "battles" / "forces.yaml"
        raw = (yaml.safe_load(fpath.read_text(encoding="utf-8")) or {}).get("items") or [] if fpath.exists() else []
        manual = load_manual(raw, battles)
        feed_path = ctx.data_dir / "osint" / "feed.json"
        items = json.loads(feed_path.read_text(encoding="utf-8")).get("items", []) if feed_path.exists() else []
        d30 = (datetime.combine(ctx.today, datetime.min.time(), UTC) - timedelta(days=30)).isoformat()
        out: dict[str, list[dict[str, Any]]] = {b["id"]: [] for b in battles}
        manual_keys = {(u["battle"], unit_key(u)) for u in manual}
        merged: dict[tuple, dict[str, Any]] = {}
        for u in osint_units(items, battles, d30):  # du plus récent au plus ancien
            k = (u["battle"], unit_key(u))
            if k in manual_keys:
                continue  # la saisie l'emporte
            if k in merged:  # plusieurs mentions : période = première → dernière mention, source = la plus récente
                m = merged[k]
                m["start"], m["end"] = min(m["start"], u["start"]), max(m["end"], u["end"])
            else:
                merged[k] = u
        for u in manual + list(merged.values()):
            out[u["battle"]].append({k2: v for k2, v in u.items() if k2 != "battle"})
        self.data_date = ctx.today.isoformat()
        path = ctx.data_dir / "battles" / "forces.json"
        write_json_atomic(path, {"updated": ctx.today.isoformat(), "battles": out})
        return [path]
