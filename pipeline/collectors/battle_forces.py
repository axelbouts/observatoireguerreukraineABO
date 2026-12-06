"""Forces en présence par bataille : saisie sourcée (data/battles/forces.yaml), marqueurs DeepStateMap, relevé OSINT.

Chaque unité a un point d'ancrage indicatif dans la zone de la bataille (pas de position précise), une période de
présence, une source et un niveau de confiance (confirmée / probable / signalée). Les unités relevées dans le fil
OSINT (30 jours) sont « signalées », ancrées sur la localité clé citée, et cèdent la place à une saisie de la même
unité.

Unités russes placées par DeepStateMap (forces/ru_units) : ajoutées quand leur marqueur est à moins de 2 × rayon du
centre de la bataille, confiance « probable », déclarant indépendant, période = premier → dernier jour dans la zone
(présences fusionnées à moins de MERGE_GAP_DAYS d'écart). Une saisie de la même unité (même numéro et échelon)
l'emporte. Rien pour l'Ukraine : DeepState ne publie pas de positions d'unités ukrainiennes et l'Observatoire n'en
déduit aucune.
"""
from __future__ import annotations

import json
import math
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
         "défense territoriale", "garde nationale", "forces spéciales", "reconnaissance", "génie", "infanterie",
         "interarmes", "Storm-Z", "BARS (volontaires)", "Akhmat", "Wagner", "Rosgvardia", "autre"}
ECHELONS = {"détachement", "bataillon", "régiment", "brigade", "division", "corps", "armée"}
MERGE_GAP_DAYS = 21
DS_ANCHOR = "marqueur DeepStateMap (position indicative)"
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
    m = re.search(r"\d{1,4}", u["unit"])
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


def _presences(days: list[str], seen: dict[str, tuple[float, float]]) -> list[tuple[str, str]]:
    """Périodes (premier, dernier jour) où l'unité est dans la zone, sur la suite des jours stockés ; deux périodes
    séparées de moins de MERGE_GAP_DAYS sont fusionnées."""
    runs: list[list[str]] = []
    prev_in = False
    for d in days:
        if d in seen:
            if prev_in:
                runs[-1][1] = d
            elif runs and (date.fromisoformat(d) - date.fromisoformat(runs[-1][1])).days <= MERGE_GAP_DAYS:
                runs[-1][1] = d
            else:
                runs.append([d, d])
        prev_in = d in seen
    return [(a, b) for a, b in runs]


def deepstate_units(data_dir: Path, battles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Unités russes dont le marqueur DeepStateMap tombe dans la zone élargie (2 × rayon) de chaque bataille."""
    udir = data_dir / "forces" / "ru_units"
    ipath = udir / "index.json"
    if not ipath.exists():
        return []
    catalog = json.loads(ipath.read_text(encoding="utf-8")).get("units", {})
    files = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(udir.glob("????-??-??.json"))]
    if not files:
        return []
    days = [f["date"] for f in files]
    urls = {f["date"]: f.get("snapshot_url") or f["source"]["url"] for f in files}
    out = []
    for b in battles:
        lon0, lat0 = b["center"]
        reach = 2 * b["radius_km"]
        dlat, dlon = reach / 110.0, reach / (111.0 * math.cos(math.radians(lat0)))
        since = (date.fromisoformat(str(b["since"])) - timedelta(days=365)).isoformat()
        hits: dict[str, dict[str, tuple[float, float]]] = {}
        for f in files:
            if f["date"] < since:
                continue
            for uid, lon, lat in f["positions"]:
                meta = catalog.get(uid)
                if meta is None or meta.get("belarus") or abs(lon - lon0) > dlon or abs(lat - lat0) > dlat:
                    continue
                if _dist_km(lon, lat, lon0, lat0) <= reach:
                    hits.setdefault(uid, {})[f["date"]] = (lon, lat)
        window = [d for d in days if d >= since]
        for uid, seen in sorted(hits.items()):
            meta = catalog[uid]
            for start, last in _presences(window, seen):
                lon, lat = seen[last]
                note = f"Position indicative publiée par DeepStateMap, pas une position précise. Nom d'origine : " \
                       f"{meta['name_en']}"
                u = {"battle": b["id"], "side": "RU", "unit": meta["label"], "kind": meta["kind"],
                     "echelon": meta["echelon"] if meta["echelon"] in ECHELONS else "détachement",
                     "anchor": [lon, lat], "anchor_label": DS_ANCHOR, "start": start,
                     "end": None if last == days[-1] else last, "confidence": "probable",
                     "declared_by": "independent", "origin": "deepstate", "ru_id": uid,
                     "source": {"name": f"DeepStateMap, carte du {date.fromisoformat(last):%d/%m/%Y}",
                                "url": urls[last]},
                     "note": note[:400]}
                if meta.get("parent"):
                    u["parent"] = meta["parent"]
                out.append(u)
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
        auto = [u for u in deepstate_units(ctx.data_dir, battles) if (u["battle"], unit_key(u)) not in manual_keys]
        self.added = {b["id"]: len({u["ru_id"] for u in auto if u["battle"] == b["id"]}) for b in battles}
        taken = manual_keys | {(u["battle"], unit_key(u)) for u in auto}
        merged: dict[tuple, dict[str, Any]] = {}
        for u in osint_units(items, battles, d30):  # du plus récent au plus ancien
            k = (u["battle"], unit_key(u))
            if k in taken:
                continue  # la saisie, puis le marqueur DeepStateMap, l'emportent sur une mention isolée
            if k in merged:  # plusieurs mentions : période = première → dernière mention, source = la plus récente
                m = merged[k]
                m["start"], m["end"] = min(m["start"], u["start"]), max(m["end"], u["end"])
            else:
                merged[k] = u
        for u in manual + auto + list(merged.values()):
            out[u["battle"]].append({k2: v for k2, v in u.items() if k2 != "battle"})
        self.data_date = ctx.today.isoformat()
        path = ctx.data_dir / "battles" / "forces.json"
        write_json_atomic(path, {"updated": ctx.today.isoformat(), "battles": out})
        return [path]
