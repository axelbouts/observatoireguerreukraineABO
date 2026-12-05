import gzip
import json
from datetime import date
from pathlib import Path

import h3
import pytest
import yaml

from pipeline.collectors import gnss
from pipeline.collectors.gnss import GnssJammingCollector, aggregate, classify, latest_cells, parse_day, parse_manifest
from pipeline.core import Context
from pipeline.validate import validate_files

SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))
SRC = SOURCES["gpsjam"]

KALININGRAD = h3.latlng_to_cell(54.7, 20.5, 4)
WARSAW = h3.latlng_to_cell(52.2, 21.0, 4)
BUCHAREST = h3.latlng_to_cell(44.4, 26.1, 4)
ROVANIEMI = h3.latlng_to_cell(66.5, 25.7, 4)
NICOSIA = h3.latlng_to_cell(35.17, 33.36, 4)
BEIRUT = h3.latlng_to_cell(33.9, 35.5, 4)
LISBON = h3.latlng_to_cell(38.7, -9.1, 4)
NEW_YORK = h3.latlng_to_cell(40.7, -74.0, 4)


def day_csv(rows, gz=True):
    body = "hex,count_good_aircraft,count_bad_aircraft\n" + "".join(f"{h},{g},{b}\n" for h, g, b in rows)
    return gzip.compress(body.encode()) if gz else body.encode()


def test_parse_manifest_and_day():
    raw = b"date,suspect,num_bad_aircraft_hexes,source\r\n2022-02-14,true,89,adsbexchange\r\n2026-12-03,false,569,merged\r\n"
    assert parse_manifest(raw) == {"2022-02-14": True, "2026-12-03": False}
    assert parse_manifest(gzip.compress(raw)) == parse_manifest(raw)
    rows = [(WARSAW, 10, 3), (LISBON, 1, 0)]
    assert parse_day(day_csv(rows)) == rows
    assert parse_day(day_csv(rows, gz=False)) == rows


@pytest.mark.parametrize("good,bad,level", [
    (99, 1, "low"), (98, 2, "medium"), (9, 1, "medium"), (90, 10, "medium"), (8, 2, "high"),
    (0, 5, "high"), (3, 1, None), (0, 0, None)])
def test_classify(good, bad, level):
    assert classify(good, bad) == level


def test_aggregate_by_zone():
    cells = [
        (KALININGRAD, 2, 8),   # fort
        (WARSAW, 95, 5),       # moyen
        (WARSAW, 3, 1),        # ignorée (4 avions)
        (BUCHAREST, 50, 0),    # faible, observée
        (BUCHAREST, 1, 9),     # forte
        (ROVANIEMI, 5, 5),
        (NICOSIA, 10, 10),     # Méditerranée orientale ET Europe (lat > 34)
        (BEIRUT, 10, 10),      # Méditerranée orientale seulement
        (LISBON, 20, 20),      # Europe seulement
        (NEW_YORK, 0, 50),     # hors de toute zone
    ]
    z = aggregate(cells)
    assert z["baltic"] == [1, 0, 1.0]
    assert z["poland"] == [0, 1, 0.0]
    assert z["black_sea"] == [1, 0, 0.5]
    assert z["north"] == [1, 0, 1.0]
    assert z["east_med"] == [2, 0, 1.0]
    assert z["europe"] == [5, 1, round(5 / 7, 4)]


def test_latest_cells_filters_and_rounds():
    out = latest_cells([(KALININGRAD, 2, 8), (WARSAW, 95, 5), (BUCHAREST, 99, 1), (NEW_YORK, 0, 50), (BEIRUT, 0, 50)])
    assert [c["level"] for c in out] == ["high", "medium"]  # faible, hors emprise et Levant (< 34° N) exclus
    assert out[0]["bad_share"] == 0.8 and out[0]["aircraft"] == 10
    ring = out[0]["ring"]
    assert len(ring) == 6 and all(round(v, 3) == v for pt in ring for v in pt)
    assert 19 < ring[0][0] < 22 and 54 < ring[0][1] < 56  # (lon, lat)


def _manifest(days):
    return ("date,suspect,num_bad_aircraft_hexes,source\n" + "".join(f"{d},{str(s).lower()},1,merged\n" for d, s in days)).encode()


def test_collector_backfill_limit_merge_and_suspect(tmp_path, monkeypatch):
    monkeypatch.setattr(gnss, "MAX_DAYS_PER_RUN", 2)
    manifest = _manifest([("2022-02-20", False), ("2022-02-24", False), ("2022-02-25", True), ("2022-02-26", False),
                          ("2022-02-27", False), ("2022-02-28", False)])
    calls: list[str] = []
    failing = {"2022-02-24"}

    def fetch(url):
        calls.append(url)
        if url == SRC["urls"]["manifest"]:
            return manifest
        d = url.rsplit("/", 1)[1][:10]
        if d in failing:
            raise RuntimeError("HTTP 500")
        n = int(d[-2:])  # cellules fortes au-dessus de Kaliningrad, autant que le quantième
        return day_csv([(KALININGRAD, 0, n), (WARSAW, 95, 5)])

    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch)
    c = GnssJammingCollector()
    paths = c.collect(ctx)
    days = [u.rsplit("/", 1)[1][:10] for u in calls[1:]]
    assert days == ["2022-02-28", "2022-02-27"]  # dernier jour + plus récent manquant, limite respectée
    out = json.loads((tmp_path / "hybrid" / "gnss_daily.json").read_text())
    assert out["dates"] == ["2022-02-27", "2022-02-28"] and out["pending_days"] == 2 and not out["backfill_complete"]
    baltic = next(z for z in out["zones"] if z["id"] == "baltic")
    assert baltic["high"] == [1, 1] and baltic["share_high"] == [1.0, 1.0]
    latest = json.loads((tmp_path / "hybrid" / "gnss_latest.json").read_text())
    assert latest["date"] == "2022-02-28" and latest["declared_by"] == "independent" and "attribution" in latest["note"]
    assert c.data_date == "2022-02-28"
    assert validate_files(tmp_path, [str(p.relative_to(tmp_path)) for p in paths]) == []

    calls.clear()
    c.collect(ctx)
    days = [u.rsplit("/", 1)[1][:10] for u in calls[1:]]
    assert days == ["2022-02-28", "2022-02-26"]  # jour suspect (25) et antérieur au 24 jamais demandés
    calls.clear()
    c.collect(ctx)
    out = json.loads((tmp_path / "hybrid" / "gnss_daily.json").read_text())
    assert out["dates"] == ["2022-02-26", "2022-02-27", "2022-02-28"]  # anciens jours conservés
    assert "2022-02-24" in out["fetch_errors"] and out["pending_days"] == 1

    failing.clear()
    c.collect(ctx)
    out = json.loads((tmp_path / "hybrid" / "gnss_daily.json").read_text())
    assert out["dates"][0] == "2022-02-24" and out["backfill_complete"] and out["fetch_errors"] == {}
    assert len(out["zones"][0]["high"]) == 4


def test_collector_drops_days_now_flagged_suspect(tmp_path):
    first = _manifest([("2022-03-01", False), ("2022-03-02", False)])
    second = _manifest([("2022-03-01", True), ("2022-03-02", False)])
    manifests = [first, second]

    def fetch(url):
        if url == SRC["urls"]["manifest"]:
            return manifests[0]
        return day_csv([(WARSAW, 0, 10)])

    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch)
    GnssJammingCollector().collect(ctx)
    manifests.pop(0)
    GnssJammingCollector().collect(ctx)
    out = json.loads((tmp_path / "hybrid" / "gnss_daily.json").read_text())
    assert out["dates"] == ["2022-03-02"]


def test_collector_fails_without_manifest(tmp_path):
    def fetch(url):
        raise RuntimeError("hors ligne")
    with pytest.raises(RuntimeError):
        GnssJammingCollector().collect(Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch))
