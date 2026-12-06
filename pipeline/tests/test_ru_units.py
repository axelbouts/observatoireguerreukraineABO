import json
from datetime import date
from pathlib import Path

import jsonschema
import pytest

from pipeline.collectors.ru_units import (
    build_tracks,
    classify,
    parse_parent,
    parse_unit,
    parse_units,
    split_name,
    units_file,
    write_units_outputs,
)
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SCHEMAS = Path(__file__).parent.parent / "schemas"
SRC = {"name": "DeepStateMap", "declared_by": "independent",
       "urls": {"site": "https://deepstatemap.live", "snapshot": "https://deepstatemap.live/api/history/{id}/geojson"}}


def feat(name, desc="{icon=enemy}", lon=37.7, lat=48.5):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat, 0]},
            "properties": {"name": name, "description": desc}}


@pytest.mark.parametrize("name,expected", [
    ("385-та артилерійська бригада /// 385th Artillery Brigade\xa0/// geoJSON.units.brigade.385-artillery",
     {"id": "brigade-385-artillery", "echelon": "brigade", "kind": "artillerie", "number": 385, "parent": None,
      "label": "385e brigade d'artillerie", "token": "brigade.385-artillery"}),
    ("103-й мотострілковий полк зі складу 150 мсд///103rd Motorized Rifle Regiment\xa0(from the composition of "
     "150 MRD)\xa0/// geoJSON.units.regiment.103-motorized-rifle",
     {"id": "regiment-103-motorized", "echelon": "régiment", "kind": "motorisé", "number": 103, "parent": "150 MRD",
      "label": "103e régiment de fusiliers motorisés"}),
    ("БАРС-13 /// 13nd squad BARS /// geoJSON.units.bars-13\xa0/// geoJSON.units.bars.13",
     {"id": "detachment-13-bars", "echelon": "détachement", "kind": "BARS (volontaires)", "number": 13,
      "label": "BARS-13", "token": "bars.13", "name_uk": "БАРС-13", "name_en": "13nd squad BARS"}),
    ("41-ша загальновійськова армія ///\xa041st Combined Arms Army\xa0/// geoJSON.units.army.41-combined-arms",
     {"id": "army-41-combined-arms", "echelon": "armée", "kind": "interarmes", "label": "41e armée interarmes"}),
    ("2-й армійський корпус /// 2nd Army Corps\xa0 /// geoJSON.units.army.2-corps",
     {"id": "corps-2-combined-arms", "echelon": "corps", "kind": "interarmes", "label": "2e corps d'armée"}),
    ("150-та мотострілецька дивізія (в/ч 22265) /// 150th Motorized Rifle Division\xa0/// "
     "geoJSON.units.division.150-motorized-rifle",
     {"echelon": "division", "kind": "motorisé", "label": "150e division de fusiliers motorisés"}),
    ("3-й мотострілецький батальйон зі складу 123-ї омсбр ///\xa0The 3rd motorized rifle battalion from the 123rd "
     "SMRB\xa0/// geoJSON.units.battalion.3-motorized-rifle-123",
     {"id": "battalion-3-motorized-p123", "echelon": "bataillon", "parent": "123rd SMRB", "number": 3}),
    ("153-й танковий полк зі складу 47-ї ТД, 1-ї ТА /// 153rd Tank Regiment from the 47th TD, 1st TA\xa0/// "
     "geoJSON.units.regiment.153-tank\n",
     {"kind": "blindé", "parent": "47th TD, 1st TA", "label": "153e régiment de chars"}),
    ("299-й парашутно-десантний полк (в/ч 62295) зі складу 98-ї ПДД /// 299th Airborne Regiment from the 98th "
     "Airborne Division\xa0/// geoJSON.units.regiment.299-airborne-98\n",
     {"echelon": "régiment", "kind": "aéroporté", "parent": "98th Airborne Division", "label": "299e régiment aéroporté"}),
    ("шойгісти \"шторм-z\" /// shoigists \"storm-z\" /// geoJSON.units.storm-z\n",
     {"id": "detachment-storm-z", "echelon": "détachement", "kind": "Storm-Z", "label": "Storm-Z"}),
    ("Підрозділ росгвардії «Ахмат-Схід» /// Rosguard unit \"Akhmat-East\"\xa0/// geoJSON.units.akhmat.east\n",
     {"id": "detachment-akhmat-east", "kind": "Akhmat", "label": "Akhmat-East (Rosgvardia)"}),
    ("61-а окрема бригада морської піхоти /// 61st Naval Infantry Brigade /// geoJSON.units.brigade.61-marine\n",
     {"kind": "infanterie de marine", "label": "61e brigade d'infanterie de marine"}),
    ("43-а окрема рота спеціального призначення 29 ОА /// 43rd separate special purpose company of the 29th army "
     "/// geoJSON.units.pidors-43", {"echelon": "détachement", "kind": "forces spéciales", "parent": "29th army"}),
    ("1431-й мотострілецький полк територіальних військ /// 1431st motorized rifle regiment of territorial troops"
     "\xa0/// geoJSON.units.regiment.1431-motorised-rifle\n",
     {"id": "regiment-1431-motorized", "kind": "motorisé", "number": 1431, "parent": None}),
    # avant 2024 : pas de jeton, unité reconnue à son icône ; même identifiant que plus tard
    ("429-й мотострілецький полк\n\xa0/// 429th Motorized Rifle Regiment\n",
     {"id": "regiment-429-motorized", "echelon": "régiment", "token": None}),
    ("1-й армійський корпус (Донецьк) ///\xa01st Army Corps (Donetsk)\n", {"id": "corps-1-combined-arms"}),
    # 2022 : nom ukrainien seul
    ("150-а мотострілецька дивізія", {"id": "division-150-motorized", "label": "150e division de fusiliers motorisés"}),
    ("76-а гвардійська десантно-штурмова дивізія", {"id": "division-76-airborne", "kind": "aéroporté"}),
    ("22-й армійський корпус", {"id": "corps-22-combined-arms"}),
    ("PMC Wagner", {"kind": "Wagner", "id": "other-wagner-pmc-wagner"}),
    ("123-й стрілецький полк ДНР ///\xa0123st Regiment (DPR)\xa0/// geoJSON.units.regiment.123-rifle",
     {"id": "regiment-123-rifle", "kind": "infanterie"}),
])
def test_parse_real_names(name, expected):
    u = parse_unit(feat(name))
    assert u is not None
    for k, v in expected.items():
        assert u[k] == v, (k, u)


def test_storm_v_distinct_from_storm_z():
    u = parse_unit(feat("шойгісти \"шторм-v\" /// shoigists \"storm-v\" /// geoJSON.units.storm-v\n"))
    assert u["kind"] == "Storm-Z" and u["label"] == "Storm-V" and u["id"] == "detachment-storm-z-storm-v"


def test_belarus_flagged_and_non_units_ignored():
    by = parse_unit(feat("38-ма окрема десантно-штурмова бригада ///\xa038th Separate Guards Air Assault Brigade /// "
                         "geoJSON.units.brigade.38-air-assault", "{icon=iblorussia}"))
    assert by["belarus"] is True and by["kind"] == "forces biélorusses"
    assert parse_unit(feat("Напрямок удару /// Direction of attack /// geoJSON.status.attack_direction",
                           "{icon=arrow_4}")) is None
    assert parse_unit(feat("Аеродром Сакі /// Saki airfield", "{icon=airport}")) is None


def test_split_and_parent_helpers():
    assert split_name("A ///B/// geoJSON.units.bars-13 /// geoJSON.units.bars.13") == ("A", "B", "bars.13")
    assert parse_parent("26th Tank Regiment from the 47th TD") == ("26th Tank Regiment", "47th TD")
    assert parse_parent("10th artillery brigade of the LPR") == ("10th artillery brigade of the LPR", None)
    assert parse_parent("9th regiment", "9-й полк зі складу 18-ї МСД") == ("9th regiment", "18-ї МСД")
    assert classify("45th Engineer battalion", "regiment.45-engineer") == ("régiment", "génie")  # le jeton prime


def test_fixture_snapshot_only_enemy_units():
    raw = json.loads((FIX / "deepstate_units.geojson").read_text())
    units = parse_units(raw)
    names = " ".join(u["name_en"] for u in units)
    assert "Direction of attack" not in names and "airfield" not in names
    assert len(units) == len(raw["features"]) - 2  # une flèche, un aérodrome
    out, meta = units_file(raw, SRC, date(2026, 12, 5), 1796507524)
    jsonschema.validate(out, json.loads((SCHEMAS / "ru_units_day.schema.json").read_text()))
    assert out["declared_by"] == "independent" and "indicative" in out["note"]
    assert out["snapshot_url"] == "https://deepstatemap.live/api/history/1796507524/geojson"
    assert meta["brigade-385-artillery"]["named_on"] == "2026-12-05"


def test_tracks_two_km_threshold_and_multi():
    days = [("2026-01-01", [["a", 37.0, 48.0], ["z", 37.0, 48.0], ["z", 38.0, 48.0]]),
            ("2026-01-02", [["a", 37.02, 48.0]]),   # ~1,5 km : pas de nouveau point
            ("2026-01-03", [["a", 37.03, 48.0]]),   # ~2,2 km du dernier point retenu : nouveau point
            ("2026-01-05", [["a", 37.03, 48.0], ["z", 37.0, 48.0]])]
    t = build_tracks(days)
    assert [p[0] for p in t["a"]["points"]] == ["2026-01-01", "2026-01-03"]
    assert t["a"]["first_seen"] == "2026-01-01" and t["a"]["last_seen"] == "2026-01-05" and t["a"]["days_seen"] == 4
    assert 2.0 < t["a"]["track_km"] < 2.5
    assert t["z"]["multi"] is True and [p[0] for p in t["z"]["points"]] == ["2026-01-05"]


def test_outputs_pruned_catalog_and_valid(tmp_path):
    raw = json.loads((FIX / "deepstate_units.geojson").read_text())
    (tmp_path / "front/daily").mkdir(parents=True)
    udir = tmp_path / "forces/ru_units"
    udir.mkdir(parents=True)
    meta = {}
    for d in ("2026-12-04", "2026-12-05"):
        (tmp_path / f"front/daily/{d}.geojson").write_text("{}")
        out, m = units_file(raw, SRC, date.fromisoformat(d), 7)
        (udir / f"{d}.json").write_text(json.dumps(out))
        meta |= m
    (udir / "2020-01-01.json").write_text("{}")  # snapshot du front plus stocké : supprimé
    files = write_units_outputs(tmp_path, date(2026, 12, 6), SRC, meta)
    assert not (udir / "2020-01-01.json").exists()
    idx = json.loads((udir / "index.json").read_text())
    assert idx["days"] == ["2026-12-04", "2026-12-05"] and idx["declared_by"] == "independent"
    assert idx["units"]["regiment-103-motorized"]["parent"] == "150 MRD"
    tracks = json.loads((tmp_path / "forces/ru_units_tracks.json").read_text())["tracks"]
    assert tracks["brigade-385-artillery"]["days_seen"] == 2
    rels = [str(p.relative_to(tmp_path)) for p in files] + ["forces/ru_units/2026-12-05.json"]
    assert validate_files(tmp_path, rels) == []
    # deuxième passage sans nouvelles fiches : le catalogue est conservé
    write_units_outputs(tmp_path, date(2026, 12, 7), SRC)
    assert "regiment-103-motorized" in json.loads((udir / "index.json").read_text())["units"]


def test_collector_extracts_units_from_same_fetch_and_backfills_with_limit(tmp_path):
    from pipeline.collectors.front_deepstate import DeepStateCollector, build_snapshot
    from pipeline.tests.test_front import DS_SRC, ctx, hist
    snap = json.loads((FIX / "deepstate_snapshot.geojson").read_text())
    snap["features"] += json.loads((FIX / "deepstate_units.geojson").read_text())["features"]
    body = json.dumps(snap).encode()
    history = hist((5, "2026-12-03T09:00:00.000Z"), (6, "2026-12-04T09:00:00.000Z"), (7, "2026-12-05T09:00:00.000Z"))
    routes = {DS_SRC["urls"]["history"]: json.dumps(history).encode()}
    routes |= {f"https://deepstatemap.live/api/history/{i}/geojson": body for i in (5, 6, 7)}
    (tmp_path / "front/daily").mkdir(parents=True)
    (tmp_path / "front/attack_directions").mkdir(parents=True)
    for d in ("2026-12-03", "2026-12-04"):  # stockés, flèches déjà extraites, unités manquantes
        fc = build_snapshot(snap, DS_SRC, date.fromisoformat(d))
        (tmp_path / f"front/daily/{d}.geojson").write_text(json.dumps(fc))
        (tmp_path / f"front/attack_directions/{d}.json").write_text("{}")
    (tmp_path / "front/index.json").write_text(json.dumps({"days": [], "ids": {"2026-12-03": 5, "2026-12-04": 6}}))
    c = ctx(tmp_path, routes, {"deepstate": DS_SRC})
    DeepStateCollector(max_unit_backfill=1).collect(c)
    udir = tmp_path / "forces/ru_units"
    assert sorted(p.stem for p in udir.glob("????-??-??.json")) == ["2026-12-04", "2026-12-05"]
    assert [sum(f"/{i}/" in u for u in c.calls) for i in (5, 6, 7)] == [0, 1, 1]  # un téléchargement par jour
    idx = json.loads((udir / "index.json").read_text())
    assert idx["snapshot_ids"] == {"2026-12-04": 6, "2026-12-05": 7} and "brigade-385-artillery" in idx["units"]
