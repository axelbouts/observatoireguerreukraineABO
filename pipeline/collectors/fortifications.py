"""Fortifications russes : lignes de défense cartographiées par DeepStateMap, classées par profondeur.

Source : `simple_trenches.geojson` de DeepStateMap (projet OSINT ukrainien indépendant, déjà notre source du front),
un MultiLineString unique et non typé (tranchées, fossés antichars, dents de dragon confondus).

Règle de sécurité (impérative) : on ne cartographie jamais de positions ukrainiennes. Ne sont gardés que les
morceaux situés en territoire occupé (ou à moins de `UA_TOLERANCE_M` de lui, imprécision des tracés) et en Russie
(hors de l'Ukraine élargie de `BORDER_MARGIN_M`, contours d'oblasts grossiers) ; tout le reste est retiré.

Classement par profondeur depuis la ligne de contact (`frontline` de la dernière image du théâtre) : première ligne
(< 5 km), deuxième ligne (5–25 km), arrière (> 25 km). Mesures en mètres dans une projection métrique (LAEA Europe).

- front/fortifications.json : lignes par bande (MultiLineString simplifiés ≈ 20 m, 5 décimales), km par bande et
  par secteur ;
- front/fortifications_history.json : km par bande à chaque changement de la source (empreinte SHA-256).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon, box, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pipeline.core import Context, write_json_atomic
from pipeline.geo.normalize import clean
from pipeline.geo.weekly import GEOD

BANDS = ("first", "second", "rear")
FIRST_KM, SECOND_KM = 5, 25
UA_TOLERANCE_M = 500      # au-delà, un morceau en territoire tenu par l'Ukraine est retiré
BORDER_MARGIN_M = 3000    # la « Russie » commence à 3 km hors des contours (grossiers) de l'Ukraine
SIMPLIFY_M = 20
DECIMALS = 5
MIN_PIECE_M = 25          # éclats de découpe

_TO_M = Transformer.from_crs(4326, 3035, always_xy=True)
_TO_DEG = Transformer.from_crs(3035, 4326, always_xy=True)


def to_m(g: BaseGeometry) -> BaseGeometry:
    return shapely.transform(g, lambda c: _stack(*_TO_M.transform(c[:, 0], c[:, 1])))


def to_deg(g: BaseGeometry) -> BaseGeometry:
    return shapely.transform(g, lambda c: _stack(*_TO_DEG.transform(c[:, 0], c[:, 1])))


def _stack(x: Any, y: Any) -> Any:
    return np.column_stack([x, y])


def _polys(mp: list) -> BaseGeometry:
    return shapely.make_valid(MultiPolygon([Polygon(p[0], p[1:]) for p in mp])) if mp else Polygon()


def ukraine_area(oblasts_path: Path) -> BaseGeometry | None:
    """Territoire de l'Ukraine (oblasts réunis, interstices et trous bouchés) ; None si le fichier manque."""
    if not oblasts_path.exists():
        return None
    fc = json.loads(oblasts_path.read_text(encoding="utf-8"))
    union = unary_union([clean(shape(f["geometry"])) for f in fc["features"]]).buffer(0.02).buffer(-0.02)
    return MultiPolygon([Polygon(p.exterior) for p in getattr(union, "geoms", [union]) if isinstance(p, Polygon)])


def _lines(g: BaseGeometry) -> list[LineString]:
    """Morceaux linéaires d'une géométrie quelconque (résultat d'intersection)."""
    if g.is_empty:
        return []
    if isinstance(g, LineString):
        return [g]
    return [x for part in getattr(g, "geoms", []) for x in _lines(part)]


def safe_lines(lines_m: BaseGeometry, occupied_m: BaseGeometry, ukraine_m: BaseGeometry | None) -> BaseGeometry:
    """Règle de sécurité : ne garde que le territoire occupé (± `UA_TOLERANCE_M`) et la Russie."""
    allowed = occupied_m.buffer(UA_TOLERANCE_M)
    if ukraine_m is not None:
        x0, y0, x1, y1 = lines_m.bounds
        outside = box(x0 - 1e5, y0 - 1e5, x1 + 1e5, y1 + 1e5).difference(ukraine_m.buffer(BORDER_MARGIN_M))
        allowed = allowed.union(outside)
    return MultiLineString([x for x in _lines(lines_m.intersection(allowed)) if x.length >= MIN_PIECE_M])


def split_bands(lines_m: BaseGeometry, frontline_m: BaseGeometry) -> dict[str, BaseGeometry]:
    """Découpe en bandes de profondeur depuis la ligne de contact ; tout à l'arrière s'il n'y a pas de ligne."""
    if frontline_m.is_empty:
        return {"first": MultiLineString(), "second": MultiLineString(), "rear": lines_m}
    b1 = frontline_m.buffer(FIRST_KM * 1000)
    b2 = frontline_m.buffer(SECOND_KM * 1000)
    out = {"first": lines_m.intersection(b1), "second": lines_m.intersection(b2.difference(b1)),
           "rear": lines_m.difference(b2)}
    return {k: MultiLineString([x for x in _lines(v) if x.length >= MIN_PIECE_M]) for k, v in out.items()}


def simplify_m(lines_m: BaseGeometry, tolerance_m: float = SIMPLIFY_M, decimals: int = DECIMALS) -> list:
    """Simplifie en mètres, repasse en degrés, arrondit ; coordonnées MultiLineString GeoJSON."""
    if lines_m.is_empty:
        return []
    g = to_deg(shapely.simplify(lines_m, tolerance_m))
    out = []
    for line in _lines(g):
        pts: list[list[float]] = []
        for x, y in line.coords:
            p = [round(x, decimals), round(y, decimals)]
            if not pts or pts[-1] != p:
                pts.append(p)
        if len(pts) >= 2:
            out.append(pts)
    return out


def km(coords: list) -> float:
    return GEOD.geometry_length(MultiLineString(coords)) / 1000 if coords else 0.0


def append_history(history: dict[str, Any], day: str, digest: str, kms: dict[str, float]) -> dict[str, Any]:
    """Ajoute un point quand la source change ; même empreinte : rien ; même jour : le point est remplacé."""
    points = list(history.get("points", []))
    if points and points[-1]["source_sha256"] == digest:
        return {"points": points}
    point = {"date": day, "source_sha256": digest, "km": kms}
    if points and points[-1]["date"] == day:
        points[-1] = point
    else:
        points.append(point)
    return {"points": points}


class FortificationsCollector:
    name = "fortifications"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["fortifications"]
        raw = ctx.fetch(src["urls"]["data"])
        digest = hashlib.sha256(raw).hexdigest()
        fc = json.loads(raw)
        parts = [shape(f["geometry"]) for f in fc["features"] if f.get("geometry")]
        lines = MultiLineString([x for g in parts for x in _lines(g)])
        if lines.is_empty:
            raise ValueError("aucune ligne dans la source des fortifications")

        idx = json.loads((ctx.data_dir / "front" / "frames" / "index.json").read_text(encoding="utf-8"))
        front_date = idx["dates"][-1]
        frame = json.loads((ctx.data_dir / "front" / "frames" / "w" / f"{front_date}.json").read_text(encoding="utf-8"))
        occupied = _polys(frame["layers"]["occupied"])
        if occupied.is_empty:
            raise ValueError("pas de territoire occupé dans la dernière image du front")
        frontline = MultiLineString(frame.get("frontline", []))
        ukraine = ukraine_area(ctx.data_dir / "geo" / "oblasts.geojson")

        kept = safe_lines(to_m(lines), to_m(occupied), to_m(ukraine) if ukraine is not None else None)
        bands = {k: simplify_m(v) for k, v in split_bands(kept, to_m(frontline)).items()}
        kms = {k: round(km(bands[k]), 1) for k in BANDS}
        kms["total"] = round(sum(kms[k] for k in BANDS), 1)

        sectors: dict[str, dict[str, float]] = {}
        sec_path = ctx.data_dir / "forces" / "sectors.geojson"
        if sec_path.exists():
            for f in json.loads(sec_path.read_text(encoding="utf-8"))["features"]:
                poly = clean(shape(f["geometry"]))
                row = {k: round(km(_coords(MultiLineString(bands[k]).intersection(poly))), 1) if bands[k] else 0.0
                       for k in BANDS}
                row["total"] = round(sum(row.values()), 1)
                sectors[f["properties"]["name"]] = row

        out_path = ctx.data_dir / "front" / "fortifications.json"
        write_json_atomic(out_path, {
            "updated": ctx.today.isoformat(), "front_date": front_date,
            "source": {"name": src["name"], "url": src["urls"]["site"], "declared_by": src["declared_by"]},
            "bands_km": {"first": [0, FIRST_KM], "second": [FIRST_KM, SECOND_KM], "rear": [SECOND_KM, None]},
            "lines": {k: {"type": "MultiLineString", "coordinates": bands[k]} for k in BANDS},
            "stats": {"km": kms, "sectors": sectors},
        })
        hist_path = ctx.data_dir / "front" / "fortifications_history.json"
        history = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else {"points": []}
        write_json_atomic(hist_path, append_history(history, ctx.today.isoformat(), digest, kms))
        self.data_date = front_date
        return [out_path, hist_path]


def _coords(g: BaseGeometry) -> list:
    return [list(x.coords) for x in _lines(g)]
