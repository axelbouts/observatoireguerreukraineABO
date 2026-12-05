"""Localités changeant de mains, semaine après semaine.

1) Répertoire : villes, bourgs et villages d'OpenStreetMap dans la zone du front (requête Overpass),
   mis en cache dans data/geo/settlements.json et rafraîchi tous les 90 jours (licence ODbL).
   Overpass injoignable (surchargé, ou hôte non autorisé dans l'environnement de collecte) : les mêmes données
   OpenStreetMap sont lues dans la couche `place` des tuiles vectorielles OpenFreeMap (zoom 10 ; quelques petits
   villages peuvent manquer). Sans ce repli, aucun répertoire n'existait et front/localities.json n'était jamais écrit.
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
from pipeline.geo.mvt import tile_points, tiles_for_bbox
from pipeline.geo.normalize import clean
from pipeline.geo.weekly import _week_snapshots

log = logging.getLogger(__name__)

BBOX = (46.0, 33.0, 51.5, 40.3)  # sud, ouest, nord, est (ordre Overpass) : zone du front et frontière nord
REFRESH_DAYS = 90
KEEP_WEEKS = 104
STATUS = ("ukrainienne", "contestée", "occupée")
PLACES = ("city", "town", "village")
OFM_ZOOM = 10  # ≈ 550 tuiles pour l'emprise ; le zoom 11 en demanderait 4 fois plus pour ≈ 10 % de villages en plus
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


def parse_ofm_tiles(fetch: Any, tilejson_url: str, bbox: tuple[float, float, float, float],
                    zoom: int) -> list[dict[str, Any]]:
    """Localités de la couche `place` des tuiles OpenFreeMap couvrant l'emprise (sud, ouest, nord, est)."""
    template = json.loads(fetch(tilejson_url))["tiles"][0]
    south, west, north, east = bbox
    seen: dict[int, dict[str, Any]] = {}
    for x, y in tiles_for_bbox(south, west, north, east, zoom):
        url = template.replace("{z}", str(zoom)).replace("{x}", str(x)).replace("{y}", str(y))
        for p in tile_points(fetch(url), "place", zoom, x, y):
            name = p.get("name:uk") or p.get("name")
            if p.get("class") not in PLACES or not name or not isinstance(p.get("id"), int):
                continue
            if not (south <= p["lat"] <= north and west <= p["lon"] <= east):
                continue  # marge de la tuile ou hors emprise
            osm_id = p["id"] // 10  # OpenMapTiles : identifiant OSM × 10 + type (1 = nœud)
            seen.setdefault(osm_id, {
                "id": osm_id, "name": name,
                "name_en": p.get("name:en") or p.get("name:fr") or p.get("name_int") or p.get("name:latin") or "",
                "place": p["class"], "lat": round(p["lat"], 5), "lon": round(p["lon"], 5), "population": None})
    if not seen:
        raise ValueError("OpenFreeMap : aucune localité dans les tuiles")
    return sorted(seen.values(), key=lambda s: s["id"])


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
        attempts: list[tuple[dict[str, Any], Any]] = []
        if s := ctx.sources.get("overpass"):
            attempts.append((s, lambda s: parse_overpass(ctx.fetch(f"{s['urls']['api']}?data={quote(QUERY)}"))))
        if s := ctx.sources.get("openfreemap_places"):
            attempts.append((s, lambda s: parse_ofm_tiles(ctx.fetch, s["urls"]["tilejson"], BBOX, OFM_ZOOM)))
        items, src, errors = None, None, []
        for s, get in attempts:
            try:
                items, src = get(s), s
                break
            except Exception as e:  # source suivante, puis répertoire en cache
                log.warning("répertoire des localités : %s indisponible (%s)", s.get("name"), e)
                errors.append(e)
        if items is None or src is None:
            if cached:  # un échec de rafraîchissement n'empêche pas le calcul avec l'ancien répertoire
                log.warning("répertoire des localités en cache conservé")
                return cached
            if errors:
                raise errors[-1]
            raise RuntimeError("répertoire des localités absent et aucune source configurée")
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
