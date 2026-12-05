import json
from datetime import date
from pathlib import Path

import jsonschema
import pytest

from pipeline.collectors.strikes_airforce import (
    AirforceCollector,
    merge_days,
    parse_report,
)
from pipeline.core import Context
from pipeline.telegram import parse_channel_page

FIX = Path(__file__).parent / "fixtures"
SCHEMAS = Path(__file__).parents[1] / "schemas"
SRC = {"name": "Повітряні сили ЗСУ", "declared_by": "UA", "hosts": ["t.me"],
       "urls": {"site": "https://t.me/kpszsu", "feed": "https://t.me/s/kpszsu"}}


def post(fixture, pid):
    posts = parse_channel_page((FIX / fixture).read_text(encoding="utf-8"), "kpszsu")
    return next(p for p in posts if p["id"] == pid)


def test_parse_channel_page_extracts_plain_text_posts():
    posts = parse_channel_page((FIX / "kpszsu_2026-12-05.html").read_text(encoding="utf-8"), "kpszsu")
    assert len(posts) == 20
    p = next(p for p in posts if p["id"] == 102213)
    assert p["datetime"] == "2026-12-05T08:15:23+00:00"
    assert p["url"] == "https://t.me/kpszsu/102213"
    assert "<" not in p["text"] and "У ніч на 05 грудня" in p["text"]


def test_report_2026_12_05_sentence_format():
    r = parse_report(post("kpszsu_2026-12-05.html", 102213))
    assert r["date"] == "2026-12-05"
    assert r["launched"] == {"missiles": 25, "drones": 123}
    assert r["destroyed"] == {"missiles": 25, "drones": 92}
    assert r["hits_locations"] == 36
    assert r["partial"] is True  # balistiques sans nombre
    assert r["by_model"]["Х-101"] == 25


def test_report_2026_02_07_list_format():
    r = parse_report(post("kpszsu_2026-02.html", 54980))
    assert r["date"] == "2026-02-07"
    assert r["launched"] == {"missiles": 39, "drones": 408}
    assert r["destroyed"] == {"missiles": 24, "drones": 382}
    assert r["by_model"] == {"Циркон": 2, "Х-101": 21, "Калібр": 16}
    assert r["partial"] is False


def test_report_2025_03_06_number_words():
    r = parse_report(post("kpszsu_2025-03.html", 29980))
    assert r["date"] == "2025-03-06"
    assert r["launched"] == {"missiles": 2, "drones": 112}
    assert r["destroyed"] == {"missiles": None, "drones": 68}


def test_day_report_with_extra_adjective():
    r = parse_report(post("kpszsu_2026-12-02.html", 101434))
    assert r["date"] == "2026-12-02"
    assert r["period"] == "day"
    assert r["launched"] == {"missiles": 0, "drones": 35}
    assert r["destroyed"] == {"missiles": None, "drones": None}  # non publié


def test_generic_headline_falls_back_to_body():
    r = parse_report(post("kpszsu_2026-12-03.html", 101499))
    assert r["period"] == "night"
    assert r["launched"] == {"missiles": 0, "drones": 88}
    assert r["destroyed"] == {"missiles": None, "drones": 76}


def test_non_report_post_ignored():
    assert parse_report({"id": 1, "datetime": "2026-12-05T08:00:00+00:00", "url": "https://t.me/kpszsu/1",
                         "text": "Загроза застосування ударних БпЛА на Харківщині"}) is None


def test_merge_days_keeps_largest_report_per_day_and_period():
    a = {"date": "2026-12-05", "period": "night", "launched": {"missiles": 0, "drones": 50}, "post_id": 1}
    b = {"date": "2026-12-05", "period": "night", "launched": {"missiles": 2, "drones": 120}, "post_id": 2}
    c = {"date": "2026-12-04", "period": "night", "launched": {"missiles": 0, "drones": 10}, "post_id": 3}
    e = {"date": "2026-12-05", "period": "day", "launched": {"missiles": 0, "drones": 35}, "post_id": 4}
    assert [d["post_id"] for d in merge_days([a], [b, c, e])] == [3, 2, 4]  # chronologique : la nuit précède le jour


def test_parse_rejects_unexpected_shape():
    with pytest.raises(ValueError):
        parse_channel_page("<html><body>rien</body></html>", "kpszsu")


def test_collect_writes_valid_file(tmp_path):
    page = (FIX / "kpszsu_2026-12-05.html").read_bytes()
    routes = {"https://t.me/s/kpszsu": page}

    def fetch(url):
        return routes.get(url, b"<html></html>")
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources={"airforce_ua": SRC}, fetch=fetch)
    files = AirforceCollector(max_pages=1).collect(ctx)
    out = json.loads((tmp_path / "strikes/daily.json").read_text())
    assert files == [tmp_path / "strikes/daily.json", tmp_path / "strikes/alerts_by_oblast.json"]
    alerts = json.loads((tmp_path / "strikes/alerts_by_oblast.json").read_text())
    assert alerts["days"] and alerts["declared_by"] == "UA"
    jsonschema.validate(alerts, json.loads((SCHEMAS / "strikes_alerts.schema.json").read_text()))
    assert out["declared_by"] == "UA"
    assert any(d["date"] == "2026-12-05" for d in out["days"])
    jsonschema.validate(out, json.loads((SCHEMAS / "strikes.schema.json").read_text()))
