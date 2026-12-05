import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from pipeline.collectors.firms import FirmsCollector, parse_csv
from pipeline.core import Context
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parents[2]
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))


def test_parse_filters_bbox_and_low_confidence():
    pts = parse_csv((FIX / "firms_europe_48h.csv").read_bytes())
    assert len(pts) == 4  # Italie hors cadre, confiance basse écartée
    assert pts[0] == {"lat": 48.5301, "lon": 37.7012, "frp": 12.3, "date": "2026-12-04", "time": "1012", "sat": "N"}
    with pytest.raises(ValueError):
        parse_csv(b"a,b\n1,2\n")


def test_collector_aggregates_and_dedups(tmp_path):
    (tmp_path / "forces").mkdir()
    (tmp_path / "forces" / "sectors.geojson").write_text((ROOT / "data/forces/sectors.geojson").read_text())
    body = (FIX / "firms_europe_48h.csv").read_bytes()

    def fetch(url):
        if "J1_VIIRS" in url:
            raise RuntimeError("404")
        return body if "Europe" in url else b"latitude,longitude,acq_date,acq_time,frp,confidence,satellite\n"
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch)
    FirmsCollector().collect(ctx)
    paths = FirmsCollector().collect(ctx)  # 2e passage : mêmes points, pas de double compte
    out = json.loads(paths[0].read_text())
    d4, d5 = out["days"]["2026-12-04"], out["days"]["2026-12-05"]
    assert sum(d4["sectors"].values()) == 2 and d4["oblasts"] == {"UA-14": 2}
    assert d5["oblasts"] == {"UA-32": 1} and d5["outside_ua"] == 1 and d5["outside_ua_high_frp"] == 1
    assert {p["frp"] for p in out["points"]} == {12.3, 25.0, 180.5}  # front + forte puissance, pas Kyiv (3 MW)
    assert set(out["source_errors"]) == {"n20_europe", "n20_russia"}
    assert validate_files(tmp_path, ["firms/fires.json"]) == []
