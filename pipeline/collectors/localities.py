"""Localités changeant de mains, semaine après semaine.

1) Répertoire : villes, bourgs et villages d'OpenStreetMap dans la zone du front (requête Overpass),
   mis en cache dans data/geo/settlements.json et rafraîchi tous les 90 jours (licence ODbL).
2) Pour chaque instantané hebdomadaire de la carte du front (data/front/daily), statut de chaque
   localité : occupée, contestée ou ukrainienne ; on publie les changements entre semaines consécutives.
Les bords des polygones bougent parfois sans combat réel (redessin) : un aller-retour en une semaine est
signalé comme tel (« revenue ») pour ne pas être lu comme un double changement de contrôle.
"""
from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np
import shapely
from shapely.geometry import shape

from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.geo.normalize import clean
from pipeline.geo.weekly import _week_snapshots

log = logging.getLogger(__name__)

BBOX = (46.0, 33.0, 51.5, 40.3)  # sud, ouest, nord, est (ordre Overpass) : zone du front et frontière nord
REFRESH_DAYS = 90
KEEP_WEEKS = 104
STATUS = ("ukrainienne", "contestée", "occupée")
QUERY = (f"[out:json][timeout:25];node[place~\"^(city|town|village)$\"]{BBOX};out;").replace(" ", "")


def parse_overpass(body: bytes) -> list[dict[str, Any]]:
    data = json.loads(body)
    if "elements" not in data:
        raise ValueError("Overpass : réponse sans « elements »")
    out = []
    for e in data["elements"]:
        tags = e.get("tags") or {}
        name = tags.get("name:uk") or tags.get("name")
        if e.get("type") != "node" or not name or "lat" not in e:
            continue
        pop = tags.get("population", "")
        out.append({"id": e["id"], "name": name, "name_en": tags.get("name:en") or tags.get("name:fr") or "",
                    "place": tags.get("place"), "lat": round(e["lat"], 5), "lon": round(e["lon"], 5),
                    "population": int(pop) if pop.isdigit() else None})
    if not out:
        raise ValueError("Overpass : aucune localité")
    return sorted(out, key=lambda s: s["id"])


def statuses(path: Path, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """0 = ukrainienne, 1 = contestée, 2 = occupée (l'occupation prime)."""
    fc = json.loads(path.read_text(encoding="utf-8"))
    out = np.zeros(len(xs), dtype=np.int8)
    for code, layer in ((1, "contested"), (2, "occupied")):
        geoms = [clean(shape(f["geometry"])) for f in fc["features"] if f["properties"]["layer"] == layer]
        if geoms:
            g = shapely.union_all(geoms)
            shapely.prepare(g)
            out[shapely.contains_xy(g, xs, ys)] = code
    return out


class LocalitiesCollector:
    name = "localities"
    data_date: str | None = None

    def _gazetteer(self, ctx: Context) -> dict[str, Any]:
        path = ctx.data_dir / "geo" / "settlements.json"
        cached = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        if cached and date.fromisoformat(cached["fetched"]) > ctx.today - timedelta(days=REFRESH_DAYS):
            return cached
        src = ctx.sources.get("overpass")
        if not src:
            if cached:
                return cached
            raise RuntimeError("répertoire des localités absent et source Overpass non configurée")
        try:
            items = parse_overpass(ctx.fetch(f"{src['urls']['api']}?data={quote(QUERY)}"))
        except Exception:
            if cached:  # un échec de rafraîchissement n'empêche pas le calcul avec l'ancien répertoire
                log.warning("Overpass indisponible : répertoire en cache conservé")
                return cached
            raise
        gaz = {"fetched": ctx.today.isoformat(), "source": source_ref(src),
               "license": "© contributeurs OpenStreetMap, ODbL 1.0", "bbox": list(BBOX), "items": items}
        write_json_atomic(path, gaz)
        return gaz

    def collect(self, ctx: Context) -> list[Path]:
        gaz = self._gazetteer(ctx)
        items = gaz["items"]
        xs = np.array([s["lon"] for s in items])
        ys = np.array([s["lat"] for s in items])
        sectors_fc = json.loads((ctx.data_dir / "forces" / "sectors.geojson").read_text(encoding="utf-8"))
        sector_of = np.full(len(items), None, dtype=object)
        for f in sectors_fc["features"]:
            g = shape(f["geometry"])
            shapely.prepare(g)
            sector_of[shapely.contains_xy(g, xs, ys)] = f["properties"]["name"]

        daily = ctx.data_dir / "front" / "daily"
        snaps = _week_snapshots(daily)[-(KEEP_WEEKS + 1):]
        weeks: list[dict[str, Any]] = []
        prev = prev2 = None
        for week, day in snaps:
            cur = statuses(daily / f"{day}.geojson", xs, ys)
            if prev is not None:
                changes = []
                for i in np.flatnonzero(cur != prev):
                    s = items[i]
                    changes.append({"id": s["id"], "name": s["name"], "name_en": s["name_en"], "place": s["place"],
                                    "population": s["population"], "lat": s["lat"], "lon": s["lon"],
                                    "sector": sector_of[i], "from": STATUS[prev[i]], "to": STATUS[cur[i]],
                                    "reverted": bool(prev2 is not None and prev2[i] == cur[i])})
                changes.sort(key=lambda c: (-(c["population"] or 0), c["name"]))
                weeks.append({"week": week, "snapshot": day,
                              "ru_gained": sum(c["to"] == "occupée" and not c["reverted"] for c in changes),
                              "ua_regained": sum(c["from"] == "occupée" and c["to"] == "ukrainienne"
                                                 and not c["reverted"] for c in changes),
                              "changes": changes})
            prev2, prev = prev, cur
        current = {st: int((prev == k).sum()) if prev is not None else 0 for k, st in enumerate(STATUS)}
        self.data_date = snaps[-1][1] if snaps else None
        path = ctx.data_dir / "front" / "localities.json"
        write_json_atomic(path, {
            "updated": ctx.today.isoformat(), "snapshot": self.data_date,
            "gazetteer": {"fetched": gaz["fetched"], "count": len(items), "license": gaz["license"]},
            "current": current, "weeks": list(reversed(weeks))})
        return [path]
