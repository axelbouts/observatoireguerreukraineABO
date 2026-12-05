"""Grandes batailles : contrôle territorial dans chaque zone, sort des localités clés, activité OSINT.

Ne télécharge rien : croise data/battles/battles.yaml avec les instantanés hebdomadaires du front
(data/front/daily) et le fil OSINT. Le rythme = variation nette de la surface occupée (km²/semaine).
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from shapely.geometry import Point, Polygon, shape
from shapely.ops import unary_union

from pipeline.core import Context, write_json_atomic
from pipeline.geo.normalize import clean
from pipeline.geo.weekly import GEOD, _week_snapshots, km2

LAYERS = ("occupied", "contested")


def circle(lon: float, lat: float, radius_km: float, n: int = 64) -> Polygon:
    pts = [GEOD.fwd(lon, lat, 360 * i / n, radius_km * 1000)[:2] for i in range(n)]
    return Polygon(pts)


def _layers(path: Path) -> dict[str, Any]:
    fc = json.loads(path.read_text(encoding="utf-8"))
    return {k: unary_union([clean(shape(f["geometry"])) for f in fc["features"] if f["properties"]["layer"] == k])
            for k in LAYERS}


def status_at(layers: dict[str, Any], lon: float, lat: float) -> str:
    pt = Point(lon, lat)
    if layers["occupied"].contains(pt):
        return "occupée"
    if layers["contested"].contains(pt):
        return "contestée"
    return "ukrainienne"


def _dist_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    return GEOD.inv(lon1, lat1, lon2, lat2)[2] / 1000


def tempo(series: list[dict[str, Any]], weeks: int = 4) -> float | None:
    """Variation nette moyenne de la surface occupée sur les `weeks` dernières semaines (km²/semaine)."""
    if len(series) <= weeks:
        return None
    return round((series[-1]["occupied_km2"] - series[-1 - weeks]["occupied_km2"]) / weeks, 1)


class BattlesCollector:
    name = "battles"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        cfg = yaml.safe_load((ctx.data_dir / "battles" / "battles.yaml").read_text(encoding="utf-8"))["items"]
        daily = ctx.data_dir / "front" / "daily"
        zones = {b["id"]: circle(*b["center"], b["radius_km"]) for b in cfg}
        out = {b["id"]: {**{k: b[k] for k in ("id", "name", "since", "center", "radius_km", "summary")},
                         "area_km2": km2(zones[b["id"]]), "series": [],
                         "localities": [{**loc, "history": []} for loc in b.get("localities", [])]} for b in cfg}
        snaps = _week_snapshots(daily)
        starts = {b["id"]: (datetime.fromisoformat(b["since"]) - timedelta(days=365)).date().isoformat() for b in cfg}
        for week, day in snaps:
            layers = _layers(daily / f"{day}.geojson")
            for b in cfg:
                o, z = out[b["id"]], zones[b["id"]]
                if day < starts[b["id"]]:
                    continue  # plus d'un an avant la bataille : hors champ
                o["series"].append({"week": week, "snapshot": day,
                                    "occupied_km2": km2(layers["occupied"].intersection(z)),
                                    "contested_km2": km2(layers["contested"].intersection(z))})
                for loc in o["localities"]:
                    st = status_at(layers, loc["lon"], loc["lat"])
                    if not loc["history"] or loc["history"][-1]["status"] != st:
                        loc["history"].append({"since": day, "status": st})
        # activité OSINT dans la zone (30 jours)
        osint_path = ctx.data_dir / "osint" / "feed.json"
        feed = json.loads(osint_path.read_text(encoding="utf-8")) if osint_path.exists() else {}
        places, items = feed.get("places", {}), feed.get("items", [])
        d30 = (datetime.combine(ctx.today, datetime.min.time(), UTC) - timedelta(days=30)).isoformat()
        for b in cfg:
            o = out[b["id"]]
            o["osint"] = [
                {k: it[k] for k in ("date", "title", "url", "declared_by", "confidence")}
                | {"source": it["source"]["name"]}
                for it in items if it["date"] >= d30 and any(
                    p in places and _dist_km(places[p]["lon"], places[p]["lat"], *b["center"]) <= b["radius_km"] * 1.5
                    for p in it["places"])][:10]
            s = o["series"]
            o["tempo_4w"] = tempo(s)
            o["share_occupied"] = round(s[-1]["occupied_km2"] / o["area_km2"], 3) if s and o["area_km2"] else None
            for loc in o["localities"]:
                loc["status"] = loc["history"][-1]["status"] if loc["history"] else None
        self.data_date = snaps[-1][1] if snaps else None
        path = ctx.data_dir / "battles" / "battles.json"
        write_json_atomic(path, {"updated": ctx.today.isoformat(), "snapshot": self.data_date,
                                 "battles": [out[b["id"]] for b in cfg]})
        return [path]
