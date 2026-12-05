import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from pipeline.collectors.aid import KielAidCollector, build, read_csv
from pipeline.collectors.energy import (
    RussianOilStrikesCollector,
    UkrenergoCollector,
    fire_near,
    oil_events,
    parse_ukrenergo,
)
from pipeline.core import Context
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))


def post(text, pid=1, dt="2026-12-04T16:00:00+00:00"):
    return {"id": pid, "datetime": dt, "url": f"https://t.me/Ukrenergo/{pid}", "text": text}


def test_schedule_post_dated_next_day():
    r = parse_ukrenergo(post("❗️Інформація про обмеження споживання\nЗавтра, 5 грудня, у більшості областей цілодобово "
                             "діятимуть планові відключення: • для промисловості — графіки обмеження потужності; • для всіх "
                             "категорій споживачів — графіки погодинних відключень (від 1 до 3,5 черги)"))
    assert r == {"id": 1, "url": "https://t.me/Ukrenergo/1", "date": "2026-12-05", "kind": "schedule", "hourly": True,
                 "industry": True, "scope": "most", "queues_max": 3.5}
    ny = parse_ukrenergo(post("Інформація про обмеження споживання\nЗавтра, 1 січня, у частині областей", dt="2026-12-31T16:00:00+00:00"))
    assert ny["date"] == "2027-01-01"


def test_incident_regions_by_sentence():
    r = parse_ukrenergo(post("СТАН ЕНЕРГОСИСТЕМИ\nВорог продовжує атаки на енергетичну інфраструктуру. Внаслідок обстрілів "
                             "знеструмлена частина споживачів у Сумській та Одеській областях. Станом на цю годину аварійні "
                             "відключення у Харківській області. Графіки діють у Львівській області."))
    assert r["attack"] and r["deenergized_oblasts"] == ["UA-51", "UA-59"] and r["emergency_oblasts"] == ["UA-63"]
    assert parse_ukrenergo(post("Дмитро призначений членом правління")) is None


def test_ukrenergo_collector(tmp_path):
    page = (FIX / "ukrenergo_2026-12-05.html").read_bytes()
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES,
                  fetch=lambda u: page if u == SOURCES["ukrenergo"]["urls"]["feed"] else b"<html></html>")
    paths = UkrenergoCollector(max_pages=2, delay=0).collect(ctx)
    out = json.loads(paths[0].read_text())
    d = out["days"]["2026-12-04"]
    assert d["schedule"]["scope"] == "most" and d["attack"] and "UA-63" in d["deenergized_oblasts"]
    assert validate_files(tmp_path, ["energy/ukrenergo.json"]) == []


def test_oil_strikes_with_fire_confirmation(tmp_path):
    items = [{"date": "2026-12-04T03:00:00+00:00", "title": "Drones hit Ryazan oil refinery, fire reported", "text": "",
              "url": "https://kyivindependent.com/a", "source": {"name": "KI"}, "declared_by": "UA"},
             {"date": "2026-12-04T03:00:00+00:00", "title": "Ryazan football club wins", "text": "",
              "url": "https://kyivindependent.com/b", "source": {"name": "KI"}, "declared_by": "UA"}]
    ev = oil_events(items)
    assert [e["town"] for e in ev] == ["ryazan"]
    pts = [{"lat": 54.60, "lon": 39.70, "frp": 180.0, "date": "2026-12-04", "time": "0130"},
           {"lat": 54.60, "lon": 39.70, "frp": 10.0, "date": "2026-12-04", "time": "0130"}]
    assert fire_near(ev[0], pts, 50)["frp"] == 180.0
    (tmp_path / "osint").mkdir()
    (tmp_path / "osint" / "feed.json").write_text(json.dumps({"items": items}))
    paths = RussianOilStrikesCollector().collect(Context(data_dir=tmp_path, today=date(2026, 12, 5), sources={}, fetch=None))
    out = json.loads(paths[0].read_text())
    assert len(out["events"]) == 1 and out["events"][0]["fire"] is None
    assert validate_files(tmp_path, ["energy/ru_oil.json"]) == []


def test_kiel_build_and_collector(tmp_path):
    tables = {f: read_csv((FIX / f"kiel_{f}.csv").read_bytes()) for f in
              ("release_info", "data_explorer", "total_allocations", "procurement_trends", "weapons")}
    out = build(tables)
    assert out["release"]["number"] == 32 and out["release"]["period"] == "10/2026"
    assert {d["iso"] for d in out["donors"]} == {"DEU", "USA"}
    assert all(abs(d["total"] - (d["military"] + d["financial"] + d["humanitarian"])) < 0.05 for d in out["donors"])
    assert out["monthly"][0]["month"] == "2022-01" and out["weapons"][0]["donor"] == "Australia"
    with pytest.raises(ValueError):
        build({**tables, "data_explorer": [{"x": "1"}]})
    base = SOURCES["kiel"]["urls"]["data"]
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES,
                  fetch=lambda u: (FIX / f"kiel_{u.removeprefix(base)}").read_bytes())
    paths = KielAidCollector().collect(ctx)
    assert validate_files(tmp_path, ["aid/kiel.json"]) == []
    assert json.loads(paths[0].read_text())["declared_by"] == "independent"


def test_general_staff_claims(tmp_path):
    from pipeline.collectors.energy import parse_gs_oil
    from pipeline.telegram import parse_channel_page
    page = (FIX / "generalstaff_2026-11.html").read_bytes()
    found = [e for p in parse_channel_page(page.decode(), "GeneralStaffZSU") if (r := parse_gs_oil(p)) for e in r]
    assert found and found[0]["town"] == "nizhnekamsk" and found[0]["declared_by"] == "UA" and found[0]["origin"] == "claim"
    assert parse_gs_oil({"text": "Уражено пункт управління БпЛА", "datetime": "2026-12-01T00:00:00+00:00", "url": "x"}) is None
    feed = SOURCES["general_staff_ua"]["urls"]["feed"]
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES,
                  fetch=lambda u: page if u == feed else b"<html></html>")
    out = json.loads(RussianOilStrikesCollector(max_pages=2, delay=0).collect(ctx)[0].read_text())
    assert any(e["town"] == "nizhnekamsk" for e in out["events"]) and out["source_errors"] == {}
    assert validate_files(tmp_path, ["energy/ru_oil.json"]) == []


def test_drop_regional_when_site_named():
    from pipeline.collectors.energy import drop_regional
    ev = [{"town": "krasnodar", "url": "a"}, {"town": "ilsky", "url": "a"}, {"town": "krasnodar", "url": "b"}]
    assert drop_regional(ev) == [{"town": "ilsky", "url": "a"}, {"town": "krasnodar", "url": "b"}]
