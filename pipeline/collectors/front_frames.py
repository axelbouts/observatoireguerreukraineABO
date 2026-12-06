"""Images du front pour l'animation du jumeau 3D (ne télécharge rien).

- front/frames/w/<date>.json : une image par semaine pour le théâtre, géométrie simplifiée (≈ 200 m) et arrondie
  (4 décimales), avec les gains (`gained`, avancée russe) et pertes (`lost`) par rapport à la semaine précédente ;
- front/frames/b/<id>.json : par bataille, toutes les semaines depuis `since` − 26 semaines, découpées au cercle de
  2× le rayon de la zone, plus fines (≈ 50 m, 4 décimales), avec les gains et pertes de la semaine dans la zone ;
- front/frames/index.json : dates disponibles et fichiers par bataille.

Chaque image porte aussi `frontline` : la ligne de contact seule, c'est-à-dire le contour du territoire occupé moins
ce qui longe la frontière extérieure de l'Ukraine (frontière russe, côtes) et, en bataille, moins le cercle de découpe.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import shapely
import yaml
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pipeline.collectors.battles import _layers, circle
from pipeline.core import Context, write_json_atomic
from pipeline.geo.weekly import GEOD, _week_snapshots

OVERVIEW = (0.002, 4)     # tolérance de simplification (degrés), décimales ; repli (0.005, 4) si > 60 Ko gzip
BATTLE = (0.0005, 4)
LEAD_WEEKS = 26
BORDER_GAP = 0.03         # ≈ 2-3 km : écart toléré entre contour du front et frontière (contours d'oblasts grossiers)
MIN_FRONT_KM = 28         # en deçà, un morceau collé à la frontière est un artefact de tracé (flèches littorales)…
MIN_FRONT_DEPTH = 0.16    # … sauf s'il s'en éloigne de plus de ≈ 13 km (poche réelle)
MIN_RING_KM = 10          # trous minuscules dans le territoire occupé : pas une ligne de front
MIN_PART_KM = 2           # éclats de tracé isolés


def simplify_layer(geom: BaseGeometry, tolerance: float, decimals: int) -> list:
    """Coordonnées MultiPolygon GeoJSON simplifiées et arrondies ([] si vide)."""
    if geom.is_empty:
        return []
    g = shapely.make_valid(shapely.set_precision(shapely.simplify(geom, tolerance), 10 ** -decimals))
    polys = [p for p in getattr(g, "geoms", [g]) if isinstance(p, Polygon | MultiPolygon)]
    flat = [q for p in polys for q in getattr(p, "geoms", [p]) if not q.is_empty]

    def ring(r: Any) -> list:
        return [[round(x, decimals), round(y, decimals)] for x, y in r.coords]

    return [[ring(p.exterior), *[ring(i) for i in p.interiors]] for p in flat]


def ukraine_border(oblasts_path: Path) -> BaseGeometry | None:
    """Frontière extérieure de l'Ukraine (contours des oblasts réunis, interstices bouchés) ; None si absente."""
    if not oblasts_path.exists():
        return None
    fc = json.loads(oblasts_path.read_text(encoding="utf-8"))
    union = unary_union([shape(f["geometry"]).buffer(0) for f in fc["features"]]).buffer(0.02).buffer(-0.02)
    return MultiPolygon([Polygon(p.exterior) for p in getattr(union, "geoms", [union])]).boundary


def frontline(occ: BaseGeometry, border: BaseGeometry | None) -> BaseGeometry:
    """Ligne de contact : contour du territoire occupé moins ce qui longe la frontière extérieure.

    Sens de parcours fixé : le territoire occupé est toujours à gauche (anneaux extérieurs anti-horaires, trous
    horaires), pour que la scène puisse dessiner un dégradé du seul côté occupé (décalage de ligne)."""
    if occ.is_empty:
        return MultiLineString()
    line = shapely.orient_polygons(occ, exterior_cw=False).boundary
    if border is not None:
        line = line.difference(border.buffer(BORDER_GAP))
    parts = [g for g in getattr(line, "geoms", [line]) if isinstance(g, LineString) and not g.is_empty]
    if not parts:
        return MultiLineString()
    merged = shapely.line_merge(MultiLineString(parts), directed=True)
    keep = []
    for g in getattr(merged, "geoms", [merged]):
        km = GEOD.geometry_length(g) / 1000
        if km < MIN_PART_KM or (g.is_ring and km < MIN_RING_KM):
            continue
        if border is not None and km < MIN_FRONT_KM and \
                max(border.distance(Point(c)) for c in g.coords) <= MIN_FRONT_DEPTH:
            continue
        keep.append(g)
    return MultiLineString(keep)


def simplify_lines(geom: BaseGeometry, tolerance: float, decimals: int) -> list:
    """Coordonnées MultiLineString GeoJSON simplifiées et arrondies ([] si vide)."""
    if geom.is_empty:
        return []
    g = shapely.simplify(geom, tolerance)
    out = []
    for line in getattr(g, "geoms", [g]):
        if not isinstance(line, LineString) or line.is_empty:
            continue
        pts: list[list[float]] = []
        for x, y in line.coords:
            p = [round(x, decimals), round(y, decimals)]
            if not pts or pts[-1] != p:
                pts.append(p)
        if len(pts) >= 2:
            out.append(pts)
    return out


class FrontFramesCollector:
    name = "front_frames"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        daily = ctx.data_dir / "front" / "daily"
        out_dir = ctx.data_dir / "front" / "frames"
        cfg_path = ctx.data_dir / "battles" / "battles.yaml"
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))["items"] if cfg_path.exists() else []
        zones = {b["id"]: circle(*b["center"], 2 * b["radius_km"]) for b in cfg}
        starts = {b["id"]: (date.fromisoformat(b["since"]) - timedelta(weeks=LEAD_WEEKS)).isoformat() for b in cfg}
        battle_frames: dict[str, list[dict[str, Any]]] = {b["id"]: [] for b in cfg}
        snaps = [day for _, day in _week_snapshots(daily)]
        border = ukraine_border(ctx.data_dir / "geo" / "oblasts.geojson")
        written: list[Path] = []
        prev = None
        for day in snaps:
            layers = _layers(daily / f"{day}.geojson")
            occ = layers["occupied"]
            gained = occ.difference(prev) if prev is not None else Polygon()
            lost = prev.difference(occ) if prev is not None else Polygon()
            line = frontline(occ, border)
            tol, dec = OVERVIEW
            path = out_dir / "w" / f"{day}.json"
            write_json_atomic(path, {"date": day, "layers": {
                "occupied": simplify_layer(occ, tol, dec), "contested": simplify_layer(layers["contested"], tol, dec),
                "gained": simplify_layer(gained, tol, dec), "lost": simplify_layer(lost, tol, dec)},
                "frontline": simplify_lines(line, tol, dec)})
            written.append(path)
            tol, dec = BATTLE
            for b in cfg:
                if day < starts[b["id"]]:
                    continue
                z = zones[b["id"]]
                first = not battle_frames[b["id"]]
                battle_frames[b["id"]].append({
                    "date": day,
                    "occupied": simplify_layer(occ.intersection(z), tol, dec),
                    "contested": simplify_layer(layers["contested"].intersection(z), tol, dec),
                    # la découpe au cercle ne crée ni gain, ni perte, ni ligne de front
                    "gained": [] if first else simplify_layer(gained.intersection(z), tol, dec),
                    "lost": [] if first else simplify_layer(lost.intersection(z), tol, dec),
                    "frontline": simplify_lines(line.intersection(z), tol, dec)})
            prev = occ
        keep = {f"{d}.json" for d in snaps}
        for p in (out_dir / "w").glob("*.json") if (out_dir / "w").exists() else []:
            if p.name not in keep:
                p.unlink()
        index: dict[str, Any] = {"updated": ctx.today.isoformat(), "dates": snaps, "battles": {}}
        for b in cfg:
            rel = f"front/frames/b/{b['id']}.json"
            path = ctx.data_dir / rel
            write_json_atomic(path, {"id": b["id"], "bbox": [round(v, 4) for v in zones[b["id"]].bounds],
                                     "frames": battle_frames[b["id"]]})
            written.append(path)
            index["battles"][b["id"]] = {"file": rel, "bytes": path.stat().st_size}
        idx_path = out_dir / "index.json"
        write_json_atomic(idx_path, index)
        self.data_date = snaps[-1] if snaps else None
        return [idx_path, *written]
