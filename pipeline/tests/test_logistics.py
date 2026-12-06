import json
from datetime import date

import pytest

from pipeline.collectors.logistics import (
    OIL_TYPES,
    LogisticsStrikesCollector,
    classify,
    fire_near,
    from_oil,
    from_osint,
)
from pipeline.collectors.osint import Gazetteer
from pipeline.core import Context
from pipeline.validate import validate_files

GAZ = Gazetteer({"Pavlohrad": {"lat": 48.53, "lon": 35.87, "stems": ["Pavlohrad", "Павлоград"]},
                 "Kyiv": {"lat": 50.45, "lon": 30.52, "stems": ["Kyiv", "Київ", "Киев"]}}, None)
PLACES = {"Pavlohrad": {"lat": 48.53, "lon": 35.87}, "Kyiv": {"lat": 50.45, "lon": 30.52}}


@pytest.mark.parametrize(("text", "kind"), [
    ("Уражено Новошахтинський НПЗ", "raffinerie"),
    ("Drones hit the Ryazan oil refinery", "raffinerie"),
    ("уразили НПС «Калейкіно»", "terminal_petrolier"),
    ("Пожежа на нафтобазі в Ростовській області", "depot_carburant"),
    ("уражено склад пального", "depot_carburant"),
    ("Знищено склад боєприпасів окупантів", "depot_munitions"),
    ("Explosions at an ammunition depot", "depot_munitions"),
    ("Удар по аеродрому Бельбек", "aerodrome"),
    ("Атака на мост в Черкассах", "pont"),
    ("Strike on the Crimean Bridge", "pont"),
    ("удар по железнодорожной станции", "ferroviaire"),
    ("Росія атакувала залізничну інфраструктуру", "ferroviaire"),
    ("уражено склад з дронами", "entrepot"),
    ("strike on a logistics hub", "entrepot"),
])
def test_classify_keyword_rules(text, kind):
    assert classify(text) == kind


@pytest.mark.parametrize("text", [
    "26-й танковий полк зі складу 47-ї ТД",  # « склад » = composition d'une unité
    "особовий склад бригади",
    "Обстріл у місті Херсон",  # « місті » = dans la ville, pas « міст » (pont)
    "Ракетний удар по енергетиці",
])
def test_classify_avoids_false_positives(text):
    assert classify(text) is None


def test_oil_events_keep_town_and_oil_type_only():
    oil = {"towns": {"azov": {"name": "Azov", "lon": 39.42, "lat": 47.11}}, "events": [
        {"town": "azov", "date": "2026-11-16T10:00:00+00:00", "title": "уражено нафтобазу та аеродром",
         "url": "https://t.me/GeneralStaffZSU/1", "source": "État-major ukrainien", "declared_by": "UA",
         "origin": "claim", "fire": None},
        {"town": "azov", "date": "2026-11-17T10:00:00+00:00", "title": "Уражено аеродром і склад боєприпасів",
         "url": "https://t.me/GeneralStaffZSU/2", "source": "État-major ukrainien", "declared_by": "UA",
         "origin": "claim", "fire": None},
        {"town": "nowhere", "date": "2026-11-17T10:00:00+00:00", "title": "x", "url": "https://t.me/x/3",
         "source": "s", "declared_by": "UA", "origin": "claim", "fire": None}]}
    out = from_oil(oil)
    assert [e["type"] for e in out] == ["depot_carburant", "petrole"]
    assert out[0]["lon"] == 39.42 and out[0]["place"] == "Azov" and out[0]["declared_by"] == "UA"
    assert set(OIL_TYPES) >= {"raffinerie"}


def item(title, text="", declared_by="RU", url="https://t.me/rybar/1"):
    return {"title": title, "text": text, "url": url, "date": "2026-12-04T10:00:00+00:00",
            "source": {"name": "Rybar", "url": "https://t.me/rybar"}, "declared_by": declared_by, "places": []}


def test_osint_needs_target_strike_and_place_in_same_sentence():
    feed = {"places": PLACES, "items": [
        item("Удар по складу боеприпасов в Павлограде."),
        item("Обзор", "В Киеве прошли переговоры. Отдельно: удар по железнодорожной станции.",
             url="https://t.me/rybar/2"),
        item("Итоги 4 декабря", "Удар по мосту в Павлограде.", url="https://t.me/rybar/3"),
    ]}
    out = from_osint(feed, GAZ)
    assert len(out) == 1
    e = out[0]
    assert (e["type"], e["place"], e["declared_by"], e["date"]) == ("depot_munitions", "Pavlohrad", "RU", "2026-12-04")
    assert (e["lon"], e["lat"]) == (35.87, 48.53)  # centre de la localité citée, jamais affiné


def test_fire_near_within_3_km_and_2_days():
    ev = {"date": "2026-11-20", "lon": 39.42, "lat": 47.11}
    pts = [{"frp": 120.0, "lat": 47.12, "lon": 39.43, "date": "2026-11-21", "time": "0100"},  # ≈ 1,3 km
           {"frp": 900.0, "lat": 47.20, "lon": 39.42, "date": "2026-11-20", "time": "0100"},  # 10 km : trop loin
           {"frp": 500.0, "lat": 47.11, "lon": 39.42, "date": "2026-11-25", "time": "0100"},  # 5 jours : trop tard
           {"frp": 10.0, "lat": 47.11, "lon": 39.42, "date": "2026-11-20", "time": "0100"}]  # trop faible
    f = fire_near(ev, pts, 50.0)
    assert f is not None and f["frp"] == 120.0 and f["km"] < 3
    assert fire_near({**ev, "date": "2026-11-10"}, pts, 50.0) is None


def test_collector_merges_and_validates(tmp_path):
    (tmp_path / "energy").mkdir()
    (tmp_path / "energy/ru_oil.json").write_text(json.dumps({
        "towns": {"azov": {"name": "Azov", "lon": 39.42, "lat": 47.11}},
        "events": [{"town": "azov", "date": "2026-11-20T10:00:00+00:00", "title": "Уражено НПЗ",
                    "url": "https://t.me/GeneralStaffZSU/9", "source": "État-major ukrainien", "declared_by": "UA",
                    "origin": "claim", "fire": None}]}))
    (tmp_path / "firms").mkdir()
    (tmp_path / "firms/fires.json").write_text(json.dumps({"high_frp_mw": 50, "points": [
        {"frp": 80.0, "lat": 47.115, "lon": 39.425, "date": "2026-11-21", "time": "0100"}]}))
    c = Context(data_dir=tmp_path, today=date(2026, 12, 6), sources={}, fetch=lambda u: b"")
    files = LogisticsStrikesCollector().collect(c)
    assert validate_files(tmp_path, [str(f.relative_to(tmp_path)) for f in files]) == []
    d = json.loads((tmp_path / "strikes/logistics.json").read_text())
    assert d["firms_available"] is True and len(d["events"]) == 1
    assert d["events"][0]["fire"]["frp"] == 80.0
    # FIRMS ne garde que 7 jours : une confirmation passée est conservée
    (tmp_path / "firms/fires.json").write_text(json.dumps({"high_frp_mw": 50, "points": []}))
    LogisticsStrikesCollector().collect(c)
    assert json.loads((tmp_path / "strikes/logistics.json").read_text())["events"][0]["fire"]["frp"] == 80.0
