import json
from datetime import date

import pytest
import yaml

from pipeline.collectors.battle_forces import BattleForcesCollector, load_manual
from pipeline.core import Context
from pipeline.validate import validate_files

BATTLES = {"items": [{"id": "kostiantynivka", "name": "K", "since": "2024-10-01", "center": [37.68, 48.53],
                      "radius_km": 16, "summary": "s",
                      "localities": [{"name": "Kostiantynivka", "lon": 37.71, "lat": 48.53,
                                      "aliases": ["Костянтинівк", "Константиновк", "Kostiantynivk", "Kostyantynivk"]}]}]}


def entry(**kw):
    e = {"battle": "kostiantynivka", "side": "UA", "unit": "93e brigade mécanisée", "kind": "mécanisé",
         "echelon": "brigade", "anchor": [37.70, 48.56], "anchor_label": "nord de Kostiantynivka",
         "start": "2025-03-01", "end": None, "confidence": "confirmée", "declared_by": "UA",
         "source": {"name": "93 ОМБр (Telegram)", "url": "https://t.me/brigade93/1"}}
    return e | kw


def setup(tmp_path, manual, items=()):
    (tmp_path / "battles").mkdir()
    (tmp_path / "osint").mkdir()
    (tmp_path / "battles" / "battles.yaml").write_text(yaml.safe_dump(BATTLES, allow_unicode=True))
    (tmp_path / "battles" / "forces.yaml").write_text(yaml.safe_dump({"items": manual}, allow_unicode=True))
    (tmp_path / "osint" / "feed.json").write_text(json.dumps({"items": list(items)}))
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources={}, fetch=None)
    return json.loads(BattleForcesCollector().collect(ctx)[0].read_text())


def item(title, d="2026-12-01T10:00:00+00:00", declared_by="UA"):
    return {"id": "x", "source_key": "k", "source": {"name": "DeepState (Telegram)", "url": "https://t.me/x"},
            "declared_by": declared_by, "date": d, "title": title, "text": "", "url": "https://t.me/x/1",
            "tags": ["combat"], "places": [], "sectors": [], "confidence": "non confirmé"}


def test_manual_entry_validated_and_kept(tmp_path):
    out = setup(tmp_path, [entry()])
    [u] = out["battles"]["kostiantynivka"]
    assert u["origin"] == "saisie" and u["end"] is None and u["anchor"] == [37.70, 48.56]


def test_entry_outside_battle_circle_rejected():
    with pytest.raises(ValueError, match="hors de la zone"):
        load_manual([entry(anchor=[38.5, 48.53])], BATTLES["items"])


def test_end_before_start_rejected():
    with pytest.raises(ValueError, match="fin avant le début"):
        load_manual([entry(end="2025-01-01")], BATTLES["items"])


def test_bad_enum_or_url_rejected():
    for bad in (entry(confidence="sûre"), entry(kind="cavalerie"), entry(source={"name": "x", "url": "http://x"})):
        with pytest.raises(ValueError):
            load_manual([bad], BATTLES["items"])


def test_osint_unit_attached_to_battle_by_locality(tmp_path):
    out = setup(tmp_path, [], [item("Бійці 28 ОМБр відбили штурм під Костянтинівкою"),
                               item("47 ОМБр біля Покровська"),
                               item("28 ОМБр под Константиновкой", d="2026-10-01T10:00:00+00:00")])  # > 30 j
    [u] = out["battles"]["kostiantynivka"]
    assert (u["unit"], u["side"], u["origin"], u["confidence"]) == ("28 ОМБр", "UA", "osint", "signalée")
    assert (u["kind"], u["echelon"]) == ("mécanisé", "brigade")
    assert u["anchor"] == [37.71, 48.53] and u["start"] == u["end"] == "2026-12-01"


def test_russian_unit_side_inferred(tmp_path):
    out = setup(tmp_path, [], [item("подразделения 150-й мотострелковой дивизии у Константиновки",
                                    declared_by="RU")])
    [u] = out["battles"]["kostiantynivka"]
    assert (u["side"], u["kind"], u["echelon"], u["declared_by"]) == ("RU", "motorisé", "division", "RU")


def test_manual_wins_over_osint_duplicate(tmp_path):
    out = setup(tmp_path, [entry(unit="28e brigade mécanisée")],
                [item("28 ОМБр під Костянтинівкою")])
    assert [u["origin"] for u in out["battles"]["kostiantynivka"]] == ["saisie"]


def test_forces_json_matches_schema(tmp_path):
    setup(tmp_path, [entry()], [item("28 ОМБр під Костянтинівкою")])
    assert validate_files(tmp_path, ["battles/forces.json"]) == []


def test_osint_mentions_of_same_unit_merged_into_period(tmp_path):
    out = setup(tmp_path, [], [item("28 ОМБр під Костянтинівкою", d="2026-12-03T10:00:00+00:00"),
                               item("28 ОМБр біля Костянтинівки", d="2026-11-20T10:00:00+00:00"),
                               item("28 ОМБр, Костянтинівка", d="2026-11-25T10:00:00+00:00")])
    [u] = out["battles"]["kostiantynivka"]
    assert (u["start"], u["end"]) == ("2026-11-20", "2026-12-03")
    assert u["source"]["url"] == "https://t.me/x/1"


def ru_day(tmp_path, d, positions):
    udir = tmp_path / "forces" / "ru_units"
    udir.mkdir(parents=True, exist_ok=True)
    (udir / f"{d}.json").write_text(json.dumps({
        "date": d, "snapshot_id": 9, "snapshot_url": "https://deepstatemap.live/api/history/9/geojson",
        "source": {"name": "DeepStateMap", "url": "https://deepstatemap.live"}, "declared_by": "independent",
        "note": "Position indicative", "positions": positions}))


def cat(label, echelon, kind, number, **kw):
    return {"label": label, "echelon": echelon, "kind": kind, "number": number, "parent": None, "name_en": label,
            "name_uk": "x", "token": None, "named_on": "2026-12-05"} | kw


RU_CATALOG = {
    "regiment-103-motorized": cat("103e régiment de fusiliers motorisés", "régiment", "motorisé", 103,
                                  parent="150 MRD"),
    "brigade-385-artillery": cat("385e brigade d'artillerie", "brigade", "artillerie", 385),
    "regiment-1431-motorized": cat("1431e régiment de fusiliers motorisés", "régiment", "motorisé", 1431),
    "brigade-38-belarus": cat("38e brigade biélorusse", "brigade", "forces biélorusses", 38, belarus=True),
}


def test_deepstate_units_added_with_period_and_manual_priority(tmp_path):
    near, far = [37.75, 48.45], [36.0, 47.5]  # ~10 km du centre (zone élargie : 32 km) / hors zone
    for d in ["2026-10-04", "2026-10-11", "2026-10-18", "2026-11-29", "2026-12-04", "2026-12-05"]:
        pos = [["regiment-103-motorized", *near], ["brigade-38-belarus", *near], ["regiment-1431-motorized", *near]]
        # 385e : dans la zone, part plus de 21 jours, revient → deux présences ; là au dernier jour → fin ouverte
        pos.append(["brigade-385-artillery", *(near if d in ("2026-10-04", "2026-10-11", "2026-12-05") else far)])
        ru_day(tmp_path, d, pos)
    (tmp_path / "forces/ru_units/index.json").write_text(json.dumps({"units": RU_CATALOG}))
    manual = [entry(side="RU", unit="103e régiment motorisé de la Garde", kind="motorisé", echelon="régiment",
                    declared_by="UA")]
    out = setup(tmp_path, manual)["battles"]["kostiantynivka"]
    assert [u["origin"] for u in out if "103" in u["unit"]] == ["saisie"]  # la saisie l'emporte
    auto = [u for u in out if u["origin"] == "deepstate"]
    assert {u["ru_id"] for u in auto} == {"brigade-385-artillery", "regiment-1431-motorized"}  # pas la Biélorussie
    art = sorted((u for u in auto if u["ru_id"] == "brigade-385-artillery"), key=lambda u: u["start"])
    assert [(u["start"], u["end"]) for u in art] == [("2026-10-04", "2026-10-11"), ("2026-12-05", None)]
    a = art[0]
    assert (a["confidence"], a["declared_by"], a["side"]) == ("probable", "independent", "RU")
    assert a["source"]["url"].startswith("https://deepstatemap.live/") and "DeepStateMap" in a["source"]["name"]
    assert "indicative" in a["anchor_label"]
    assert all(u["side"] == "RU" for u in auto)  # jamais d'unité ukrainienne déduite
    assert validate_files(tmp_path, ["battles/forces.json"]) == []


def test_four_digit_unit_numbers_do_not_collide():
    from pipeline.collectors.battle_forces import unit_key
    a = {"side": "RU", "unit": "1431e régiment de fusiliers motorisés", "echelon": "régiment"}
    b = {"side": "RU", "unit": "143e régiment de fusiliers motorisés", "echelon": "régiment"}
    assert unit_key(a) != unit_key(b)
