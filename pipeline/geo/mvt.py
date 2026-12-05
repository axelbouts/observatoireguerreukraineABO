"""Lecture minimale des tuiles vectorielles Mapbox (MVT, protobuf) : points d'une couche et leurs attributs.

Juste ce qu'il faut pour le répertoire des localités (couche `place` des tuiles OpenMapTiles d'OpenFreeMap),
sans dépendance protobuf. Spécification : https://github.com/mapbox/vector-tile-spec (version 2).
"""
from __future__ import annotations

import gzip
import math
import struct
from collections.abc import Iterator
from typing import Any


def _varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = result = 0
    while True:
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, i
        shift += 7


def _fields(buf: bytes) -> Iterator[tuple[int, int, Any]]:
    """(numéro de champ, type filaire, valeur : entier ou octets)."""
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(buf, i)
        elif wire == 1:
            v, i = buf[i:i + 8], i + 8
        elif wire == 2:
            n, i = _varint(buf, i)
            v, i = buf[i:i + n], i + n
        elif wire == 5:
            v, i = buf[i:i + 4], i + 4
        else:
            raise ValueError(f"MVT : type filaire {wire} non pris en charge")
        yield num, wire, v


def _packed(buf: bytes) -> list[int]:
    out, i = [], 0
    while i < len(buf):
        v, i = _varint(buf, i)
        out.append(v)
    return out


def _value(buf: bytes) -> Any:
    for num, _, v in _fields(buf):
        if num == 1:
            return v.decode("utf-8")
        if num == 2:
            return struct.unpack("<f", v)[0]
        if num == 3:
            return struct.unpack("<d", v)[0]
        if num in (4, 5):
            return v
        if num == 6:
            return (v >> 1) ^ -(v & 1)
        if num == 7:
            return bool(v)
    return None


def tile_points(data: bytes, layer: str, z: int, x: int, y: int) -> list[dict[str, Any]]:
    """Points (premier point de chaque entité) de la couche `layer` : attributs + `lon`, `lat`, `id` (WGS 84)."""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    out: list[dict[str, Any]] = []
    for num, _, lbuf in _fields(data):
        if num != 3:
            continue
        name, keys, values, feats, extent = None, [], [], [], 4096
        for n, _, v in _fields(lbuf):
            if n == 1:
                name = v.decode("utf-8")
            elif n == 2:
                feats.append(v)
            elif n == 3:
                keys.append(v.decode("utf-8"))
            elif n == 4:
                values.append(_value(v))
            elif n == 5:
                extent = v
        if name != layer:
            continue
        for fbuf in feats:
            fid, tags, gtype, geom = None, [], 0, []
            for n, _, v in _fields(fbuf):
                if n == 1:
                    fid = v
                elif n == 2:
                    tags = _packed(v)
                elif n == 3:
                    gtype = v
                elif n == 4:
                    geom = _packed(v)
            if gtype != 1 or len(geom) < 3 or geom[0] & 7 != 1:  # POINT, commande MoveTo
                continue
            px = (geom[1] >> 1) ^ -(geom[1] & 1)
            py = (geom[2] >> 1) ^ -(geom[2] & 1)
            n2 = 2 ** z
            lon = (x + px / extent) / n2 * 360 - 180
            lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / extent) / n2))))
            props = {keys[tags[k]]: values[tags[k + 1]] for k in range(0, len(tags) - 1, 2)}
            out.append({**props, "id": fid, "lon": lon, "lat": lat})
    return out


def tiles_for_bbox(south: float, west: float, north: float, east: float, z: int) -> list[tuple[int, int]]:
    """(x, y) des tuiles du niveau z qui couvrent l'emprise."""
    n = 2 ** z

    def tx(lon: float) -> int:
        return min(n - 1, int((lon + 180) / 360 * n))

    def ty(lat: float) -> int:
        r = math.radians(lat)
        return min(n - 1, int((1 - math.asinh(math.tan(r)) / math.pi) / 2 * n))

    return [(x, y) for x in range(tx(west), tx(east) + 1) for y in range(ty(north), ty(south) + 1)]
