"""Bilan hebdomadaire : surface occupée et gains/pertes (km²), global et par secteur."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from pyproj import Geod
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pipeline.core import Context, write_json_atomic
from pipeline.geo.normalize import clean

GEOD = Geod(ellps="WGS84")


def km2(geom: BaseGeometry) -> float:
    if geom.is_empty:
        return 0.0
    return round(abs(GEOD.geometry_area_perimeter(geom)[0]) / 1e6, 1)


def _occupied(path: Path) -> BaseGeometry:
    fc = json.loads(path.read_text(encoding="utf-8"))
    geoms = [clean(shape(f["geometry"])) for f in fc["features"] if f["properties"]["layer"] == "occupied"]
    return unary_union(geoms)


def _week_snapshots(daily_dir: Path) -> list[tuple[str, str]]:
    last: dict[str, str] = {}
    for p in sorted(daily_dir.glob("*.geojson")):
        y, w, _ = date.fromisoformat(p.stem).isocalendar()
        last[f"{y}-W{w:02d}"] = p.stem
    return sorted(last.items())


def compute_weekly(daily_dir: Path, sectors_path: Path) -> dict[str, Any]:
    sectors_fc = json.loads(sectors_path.read_text(encoding="utf-8")) if sectors_path.exists() else {"features": []}
    sectors = {f["properties"]["name"]: clean(shape(f["geometry"])) for f in sectors_fc["features"]}
    weeks, prev = [], None
    for week, day in _week_snapshots(daily_dir):
        occ = _occupied(daily_dir / f"{day}.geojson")
        entry: dict[str, Any] = {"week": week, "snapshot": day, "occupied_km2": km2(occ), "delta_km2": None,
                                 "sectors": {}}
        gain = loss = None
        if prev is not None:
            gain, loss = occ.difference(prev), prev.difference(occ)
            entry["delta_km2"] = {"ru_gain": km2(gain), "ua_gain": km2(loss)}
        for name, sec in sectors.items():
            entry["sectors"][name] = {
                "occupied_km2": km2(occ.intersection(sec)),
                "ru_gain": km2(gain.intersection(sec)) if gain is not None else None,
                "ua_gain": km2(loss.intersection(sec)) if loss is not None else None,
            }
        weeks.append(entry)
        prev = occ
    return {"weeks": weeks}


class WeeklyFront:
    """Pseudo-collecteur : ne télécharge rien, recalcule data/front/weekly.json."""

    name = "front_weekly"

    def collect(self, ctx: Context) -> list[Path]:
        out = compute_weekly(ctx.data_dir / "front" / "daily", ctx.data_dir / "forces" / "sectors.geojson")
        path = ctx.data_dir / "front" / "weekly.json"
        write_json_atomic(path, out)
        return [path]
