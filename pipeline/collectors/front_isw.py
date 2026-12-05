"""Collecteur ISW/CTP (ArcGIS) : état courant des couches revendications et infiltrations."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.geo.normalize import dissolve, simplify, to_geojson

QUERY = "/query?where=1%3D1&outFields=OBJECTID&outSR=4326&f=geojson"


class IswCollector:
    name = "front_isw"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["isw"]
        features = []
        for layer, url in src["urls"]["layers"].items():
            info = json.loads(ctx.fetch(f"{url}?f=json"))
            if "error" in info:
                raise ValueError(f"couche ISW {layer} : {info['error']}")
            edited_ms = (info.get("editingInfo") or {}).get("dataLastEditDate")
            edited = datetime.fromtimestamp(edited_ms / 1000, UTC).isoformat() if edited_ms else ""
            raw = json.loads(ctx.fetch(url + QUERY))
            if raw.get("type") != "FeatureCollection":
                raise ValueError(f"couche ISW {layer} : FeatureCollection attendue")
            geoms = [f["geometry"] for f in raw["features"] if f.get("geometry")]
            geom = simplify(dissolve(geoms))
            if geom.is_empty:
                continue
            features.append({"type": "Feature", "geometry": to_geojson(geom), "properties": {
                "layer": layer, "source": source_ref(src), "declared_by": src["declared_by"],
                "date": ctx.today.isoformat(), "source_updated": edited}})
        edits = [f["properties"]["source_updated"] for f in features if f["properties"]["source_updated"]]
        self.data_date = max(edits)[:10] if edits else None
        path = ctx.data_dir / "front" / "isw.geojson"
        write_json_atomic(path, {"type": "FeatureCollection", "features": features})
        return [path]
