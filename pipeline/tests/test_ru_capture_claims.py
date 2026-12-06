"""Revendications russes de prise de localités (@mod_russia) confrontées à la carte DeepStateMap. Aucun réseau."""
import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest
import yaml

from pipeline.collectors.ru_capture_claims import (
    Gazetteer,
    RuCaptureClaimsCollector,
    evaluate,
    latin,
    merge_mentions,
    parse_names,
    parse_post,
    skeleton,
)
from pipeline.core import Context
from pipeline.telegram import parse_channel_page
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parents[2]
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))
PAGE = FIX / "modru_captures.html"  # messages réels de @mod_russia (janvier 2025 – décembre 2026)


def parsed():
    return {p["id"]: parse_post(p) for p in parse_channel_page(PAGE.read_text(encoding="utf-8"), "mod_russia")}


def names(r):
    return [(m["name"], m["oblast"]) for m in r["mentions"]] if r else None


def test_parse_real_posts():
    r = parsed()
    assert names(r[69584]) == [("Петровское", "UA-14")]  # « освободили населенный пункт Петровское ДНР »
    assert r[69584]["date"] == "2026-12-04" and r[69584]["mentions"][0]["group"] == "Центр"
    assert names(r[69594]) == [("Петровское", "UA-14")]  # « Главное за день » : fusionné ensuite
    assert names(r[69531]) == [("Великая Рыбица", "UA-59")]  # « взяли под контроль … в Сумской области »
    assert names(r[47981]) == [("Шевченко", "UA-14"), ("Песчаное", "UA-14"), ("Украинка", "UA-14"),
                               ("Славянка", "UA-14"), ("Нескучное", "UA-14")]
    assert names(r[47980]) == [("Калиново", "UA-63"), ("Терны", "UA-14"), ("Янтарное", "UA-14")]
    assert names(r[56996]) == [("Березовое", "UA-12"), ("Калиновское", "UA-12")]  # oblast commun à la liste
    assert names(r[62982]) == [("Ильичовка", "UA-14")]  # « Также освобождена Ильичовка »
    assert names(r[66612]) == [("Петровка", None)]  # « освобожден еще один населенный пункт — Петровка »
    assert ("Леонидово", "RU") in names(r[47982])  # oblast de Koursk : territoire russe
    # récit rétrospectif, opération « en cours », anniversaire historique : rien
    assert r[69543] is None and r[56981] is None and r[66582] is None


def test_parse_names_cases():
    assert parse_names("Зеленую Диброву Запорожской области.") == [("Зеленая Диброва", "UA-23", False)]
    assert parse_names("города Доброполье (ДНР).") == [("Доброполье", "UA-14", True)]
    assert parse_names("Луганской Народной Республики.") == []
    assert parse_names("Переездное Донецкой народной Республики.") == [("Переездное", "UA-14", False)]
    assert parse_names("более 4 714 квадратных километров") == []


def test_names_ru_ua():
    assert skeleton("Петровское") == skeleton("Петрівське") == "ptrvsk"
    assert skeleton("Доброполье") == skeleton("Добропілля")
    assert skeleton("Николаевка") == skeleton("Миколаївка")
    gaz = Gazetteer([
        {"id": 1, "name": "Мар’ївка", "lat": 48.3, "lon": 37.1, "place": "village"},
        {"id": 2, "name": "Муравка", "lat": 48.2, "lon": 37.0, "place": "village"},
        {"id": 3, "name": "Покровськ", "lat": 48.28, "lon": 37.18, "place": "town"},
        {"id": 4, "name": "Іллінівка", "name_ru": "Ильиновка", "lat": 48.5, "lon": 37.6, "place": "village"},
    ], json.loads((ROOT / "data/geo/oblasts.geojson").read_text(encoding="utf-8")))
    assert gaz.candidates("Марьевка", None) == ([0], "exact")  # même squelette que Муравка, mais voyelles éloignées
    assert gaz.candidates("Красноармейск", "UA-14") == ([2], "alias")
    assert gaz.candidates("Ильиновка", "UA-14") == ([3], "ru")  # nom russe OSM
    assert gaz.candidates("Ильиновка", "UA-63")[0] == []  # oblast indiqué respecté
    assert gaz.candidates("Неизвестное", None)[0] == []
    assert latin("Марьевка") == latin("Мар’ївка") == "marivka"


def test_merge_mentions_dedupes_repeats_within_window():
    m = [{"date": "2026-12-04", "post_id": 2, "name": "Петровское", "oblast": "UA-14", "group": "Центр"},
         {"date": "2026-12-04", "post_id": 1, "name": "Петровское", "oblast": None, "group": None},
         {"date": "2026-12-10", "post_id": 3, "name": "Петровское", "oblast": "UA-14", "group": None},
         {"date": "2026-12-10", "post_id": 3, "name": "Петровское", "oblast": "UA-14", "group": None},  # doublon
         {"date": "2026-12-05", "post_id": 4, "name": "Петровское", "oblast": "UA-63", "group": None},  # autre oblast
         {"date": "2027-03-01", "post_id": 5, "name": "Петровское", "oblast": "UA-14", "group": None}]  # trop tard
    c = merge_mentions(m)
    assert [(x["date"], x["oblast"], x["n_posts"]) for x in c] == [("2026-12-04", "UA-14", 3), ("2026-12-05", "UA-63", 1),
                                                                   ("2027-03-01", "UA-14", 1)]
    assert c[0]["group"] == "Центр" and [p["post_id"] for p in c[0]["posts"]] == [1, 2, 3]


DAYS = ["2026-10-04", "2026-10-11", "2026-10-18", "2026-11-29", "2026-12-05"]


@pytest.mark.parametrize("series,claim,today,expected", [
    ([0, 0, 2, 2, 2], "2026-10-12", "2026-12-06", ("confirmee", 6, 7)),
    ([0, 2, 2, 2, 2], "2026-10-12", "2026-12-06", ("occupee_avant", -1, 7)),
    ([0, 0, 0, 2, 2], "2026-10-05", "2026-12-06", ("confirmee_tardive", 55, 42)),
    ([0, 0, 1, 1, 1], "2026-10-05", "2026-12-06", ("contestee", None, None)),
    ([0, 0, 0, 0, 0], "2026-10-05", "2026-12-06", ("non_confirmee", None, None)),
    ([0, 0, 0, 0, 0], "2026-12-01", "2026-12-06", ("en_attente", None, None)),
])
def test_evaluate(series, claim, today, expected):
    e = evaluate(claim, DAYS, np.array(series, dtype=np.int8), today)
    assert (e["status"], e["lag_days"], e["lag_precision_days"]) == expected


def square(lon, lat, d):
    return {"type": "Polygon", "coordinates": [[[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d],
                                                [lon - d, lat + d], [lon - d, lat - d]]]}


def snap(path, occupied, contested=()):
    feats = [{"type": "Feature", "properties": {"layer": "occupied"}, "geometry": g} for g in occupied]
    feats += [{"type": "Feature", "properties": {"layer": "contested"}, "geometry": g} for g in contested]
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


def place(i, uk, ru, lon, lat, kind="village"):
    return {"id": i, "name": uk, "name_ru": ru, "name_en": "", "place": kind, "lat": lat, "lon": lon}


def setup_data(tmp_path):
    (tmp_path / "geo").mkdir()
    (tmp_path / "forces").mkdir()
    (tmp_path / "battles").mkdir()
    daily = tmp_path / "front" / "daily"
    daily.mkdir(parents=True)
    (tmp_path / "geo" / "oblasts.geojson").write_text((ROOT / "data/geo/oblasts.geojson").read_text())
    (tmp_path / "forces" / "sectors.geojson").write_text((ROOT / "data/forces/sectors.geojson").read_text())
    (tmp_path / "battles" / "battles.json").write_text(json.dumps(
        {"battles": [{"id": "pokrovsk", "center": [37.3, 48.4], "radius_km": 20}]}))
    (tmp_path / "geo" / "settlements.json").write_text(json.dumps({"items": [
        {"id": 90, "name": "Янтарне", "name_en": "Yantarne", "place": "village", "lat": 47.85, "lon": 37.2,
         "population": None}]}))
    (tmp_path / "geo" / "places_front.json").write_text(json.dumps({
        "fetched": "2026-12-01", "source": {"name": "OSM", "url": "https://openfreemap.org"}, "license": "ODbL",
        "zoom": 11, "tiles": 1, "items": [
            place(1, "Петрівське", "Петровское", 37.30, 48.40),
            place(2, "Велика Рибиця", "Великая Рыбица", 35.00, 50.75),
            place(3, "Терни", "Терны", 37.95, 49.05),
            place(4, "Піщане", "Песчаное", 37.60, 48.70),
            place(5, "Шевченко", "Шевченко", 37.10, 48.30),
            place(6, "Шевченко", "Шевченко", 37.13, 48.33),
            place(7, "Украинка", "Украинка", 37.9, 47.25),  # homonyme loin du front
        ]}))
    near = [square(37.30, 48.30, 0.05), square(37.2, 47.95, 0.05), square(35.0, 50.6, 0.05), square(37.0, 48.2, 0.05)]
    snap(daily / "2024-12-29.geojson", near)
    snap(daily / "2025-01-12.geojson", near + [square(37.95, 49.05, 0.03)], [square(37.60, 48.70, 0.02)])
    snap(daily / "2025-01-19.geojson", near + [square(37.95, 49.05, 0.03)], [square(37.60, 48.70, 0.02)])
    snap(daily / "2026-11-29.geojson", near + [square(37.95, 49.05, 0.03)], [square(37.60, 48.70, 0.02)])
    snap(daily / "2026-12-05.geojson", near + [square(37.95, 49.05, 0.03), square(37.30, 48.40, 0.02)],
         [square(37.60, 48.70, 0.02)])
    return tmp_path


def test_collector_end_to_end(tmp_path):
    data = setup_data(tmp_path)
    page = PAGE.read_bytes()
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://t.me/s/mod_russia":
            return page
        if "t.me/s/mod_russia?before=" in url:
            return b"<html></html>"  # début du canal
        raise AssertionError(f"réseau inattendu : {url}")
    ctx = Context(data_dir=data, today=date(2026, 12, 6), sources=SOURCES, fetch=fetch)
    c = RuCaptureClaimsCollector(delay=0)
    out = json.loads(c.collect(ctx)[0].read_text())
    assert c.data_date == "2026-12-04" and out["declared_by"] == "RU" and out["map_source"]["name"] == "DeepStateMap"
    by = {(x["name_ru"], x["date"]): x for x in out["claims"]}
    p = by[("Петровское", "2026-12-04")]
    assert p["n_posts"] == 2
    assert p["status"] == "confirmee" and p["lag_days"] == 1 and p["map_date"] == "2026-12-05"
    assert p["match"]["name"] == "Петрівське" and p["match"]["method"] == "ru" and p["battle"] == "pokrovsk"
    assert p["posts"][0]["url"] == "https://t.me/mod_russia/69584"
    assert by[("Великая Рыбица", "2026-12-01")]["status"] == "en_attente"
    t = by[("Терны", "2025-01-17")]
    assert t["status"] == "occupee_avant" and t["lag_days"] == -5 and t["sector"] == "Lyman–Siversk"
    assert by[("Янтарное", "2025-01-17")]["status"] == "non_confirmee"
    assert by[("Янтарное", "2025-01-17")]["match"]["method"] == "exact"  # répertoire général, nom ukrainien
    assert by[("Песчаное", "2025-01-17")]["status"] == "contestee"
    sh = by[("Шевченко", "2025-01-17")]
    assert sh["status"] == "non_localisee" and sh["match"] is None and "homonymes" in sh["reason"]
    assert "30 km" in by[("Украинка", "2025-01-17")]["reason"]
    assert by[("Калиново", "2025-01-17")]["reason"] == "nom absent du répertoire pour cet oblast"
    assert by[("Леонидово", "2025-01-17")]["status"] == "hors_ukraine"
    tot = out["totals"]
    assert tot["confirmed"] == 2 and tot["evaluated"] == 4 and tot["pct_confirmed"] == 50.0
    assert tot["median_lag_days"] == -2  # (-5 + 1) / 2
    assert out["by_battle"]["pokrovsk"]["claims"] == 1
    assert {m["month"] for m in out["by_month"]} >= {"2025-01", "2026-12"}
    assert out["state"]["done"] is True
    assert validate_files(data, ["front/ru_capture_claims.json", "geo/places_front.json"]) == []
    # 2e exécution : rien de nouveau sur le canal, les revendications sont conservées (pas de double comptage)
    out2 = json.loads(RuCaptureClaimsCollector(delay=0).collect(ctx)[0].read_text())
    assert len(out2["claims"]) == len(out["claims"])
    assert next(x for x in out2["claims"] if x["name_ru"] == "Петровское")["n_posts"] == 2


def test_no_ukrainian_units_or_text_stored(tmp_path):
    data = setup_data(tmp_path)
    page = PAGE.read_bytes()
    ctx = Context(data_dir=data, today=date(2026, 12, 6), sources=SOURCES,
                  fetch=lambda u: page if u.endswith("mod_russia") else b"<html></html>")
    raw = RuCaptureClaimsCollector(delay=0).collect(ctx)[0].read_text()
    assert "бригад" not in raw and "ВСУ" not in raw and "полк" not in raw
