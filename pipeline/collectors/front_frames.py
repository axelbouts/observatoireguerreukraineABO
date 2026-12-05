"""Images du front pour l'animation du jumeau 3D (ne télécharge rien).

- front/frames/w/<date>.json : une image par semaine pour le théâtre, géométrie simplifiée (≈ 1 km) et arrondie
  (3 décimales), avec les gains (`gained`, avancée russe) et pertes (`lost`) par rapport à la semaine précédente ;
- front/frames/b/<id>.json : par bataille, toutes les semaines depuis `since` − 26 semaines, découpées au cercle de
  2× le rayon de la zone, plus fines (≈ 50 m, 4 décimales) ;
- front/frames/index.json : dates disponibles et fichiers par bataille.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import shapely
import yaml
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from pipeline.collectors.battles import _layers, circle
from pipeline.core import Context, write_json_atomic
from pipeline.geo.weekly import _week_snapshots

OVERVIEW = (0.01, 3)      # tolérance de simplification (degrés), décimales
BATTLE = (0.0005, 4)
LEAD_WEEKS = 26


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
        written: list[Path] = []
        prev = None
        for day in snaps:
            layers = _layers(daily / f"{day}.geojson")
            occ = layers["occupied"]
            gained = occ.difference(prev) if prev is not None else Polygon()
            lost = prev.difference(occ) if prev is not None else Polygon()
            tol, dec = OVERVIEW
            path = out_dir / "w" / f"{day}.json"
            write_json_atomic(path, {"date": day, "layers": {
                "occupied": simplify_layer(occ, tol, dec), "contested": simplify_layer(layers["contested"], tol, dec),
                "gained": simplify_layer(gained, tol, dec), "lost": simplify_layer(lost, tol, dec)}})
            written.append(path)
            tol, dec = BATTLE
            for b in cfg:
                if day < starts[b["id"]]:
                    continue
                z = zones[b["id"]]
                battle_frames[b["id"]].append({"date": day,
                                               "occupied": simplify_layer(occ.intersection(z), tol, dec),
                                               "contested": simplify_layer(layers["contested"].intersection(z),
                                                                           tol, dec)})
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
