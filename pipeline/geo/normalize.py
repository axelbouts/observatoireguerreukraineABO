"""Normalisation géométrique : classement DeepState, nettoyage, simplification, sérialisation."""
from __future__ import annotations

from typing import Any

from shapely import force_2d, make_valid, set_precision
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

SIMPLIFY_TOLERANCE = 0.0005  # ~50 m
PRECISION = 0.0001  # ~10 m


def classify_deepstate(props: dict[str, Any], rules: dict[str, list[str]]) -> str | None:
    token = str(props.get("name", "")).split("///")[-1].strip()
    for layer, prefixes in rules.items():
        if any(token == p or token.startswith(p) for p in prefixes):
            return layer
    return None


def polygons_only(geom: BaseGeometry) -> BaseGeometry:
    """Garde uniquement les parties surfaciques (make_valid peut produire des lignes/points)."""
    if isinstance(geom, Polygon | MultiPolygon):
        return geom
    parts = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon | MultiPolygon)]
    return unary_union(parts) if parts else Polygon()


def clean(geom: BaseGeometry) -> BaseGeometry:
    return polygons_only(make_valid(force_2d(geom)))


def simplify(geom: BaseGeometry, tol: float = SIMPLIFY_TOLERANCE) -> BaseGeometry:
    g = clean(geom).simplify(tol, preserve_topology=True)
    return clean(set_precision(g, PRECISION))


def dissolve(geojson_geoms: list[dict[str, Any]]) -> BaseGeometry:
    return unary_union([clean(shape(g)) for g in geojson_geoms])


def to_geojson(geom: BaseGeometry) -> dict[str, Any]:
    return mapping(geom)
