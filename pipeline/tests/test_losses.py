import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from pipeline.collectors.losses import (
    DronesProductionCollector,
    MediazonaCollector,
    OryxCollector,
    StatementsCollector,
    UaGsCollector,
    UaLossesCollector,
    parse_mediazona,
    parse_oryx,
    parse_ualosses,
    upsert,
)
from pipeline.core import Context
from pipeline.net import FetchError
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))


def ctx(tmp_path, fetch, today=date(2026, 12, 5)):
    return Context(data_dir=tmp_path, today=today, sources=SOURCES, fetch=fetch)


def assert_valid(tmp_path, paths):
    rels = [str(p.relative_to(tmp_path)) for p in paths]
    assert validate_files(tmp_path, rels) == []


def test_upsert_replaces_same_date_and_sorts():
    hist = [{"date": "2026-12-01", "a": 1}, {"date": "2026-12-03", "a": 3}]
    out = upsert(hist, {"date": "2026-12-02", "a": 2})
    out = upsert(out, {"date": "2026-12-03", "a": 4})
    assert [(h["date"], h["a"]) for h in out] == [("2026-12-01", 1), ("2026-12-02", 2), ("2026-12-03", 4)]


# --- État-major UA ---------------------------------------------------------

def uags_fetch(pages):
    calls = []

    def fetch(url):
        calls.append(url)
        offset = int(url.split("offset=")[1].split("&")[0])
        return pages.get(offset, json.dumps({"data": {"records": [], "paging": {"next_url": None}}}).encode())
    fetch.calls = calls
    return fetch


def test_uags_paginates_and_stores_cumulative_stats(tmp_path, monkeypatch):
    monkeypatch.setattr("pipeline.collectors.losses.UAGS_PAGE", 3)
    p0 = (FIX / "uags_page0.json").read_bytes()
    p1 = json.loads((FIX / "uags_page1.json").read_text())
    p1["data"]["paging"]["next_url"] = None
    c = UaGsCollector()
    paths = c.collect(ctx(tmp_path, uags_fetch({0: p0, 3: json.dumps(p1).encode()})))
    out = json.loads(paths[0].read_text())
    assert out["declared_by"] == "UA" and out["subject"] == "RU"
    assert len(out["records"]) == 6
    first = out["records"][0]
    assert first["date"] == "2022-02-25" and first["personnel_units"] == 2800 and first["tanks"] == 80
    assert c.data_date == out["records"][-1]["date"]
    assert_valid(tmp_path, paths)


def test_uags_resumes_near_end_of_stored_history(tmp_path):
    stored = {"records": [{"date": f"2022-03-{d:02d}", "personnel_units": d} for d in range(1, 11)]}
    (tmp_path / "losses").mkdir()
    (tmp_path / "losses" / "ua_gs.json").write_text(json.dumps(stored))
    fetch = uags_fetch({})
    with pytest.raises(ValueError):  # aucune donnée renvoyée : rien à publier
        UaGsCollector().collect(ctx(tmp_path, fetch))
    assert "offset=8&" in fetch.calls[0]


def test_uags_stops_when_api_refuses_offset_past_end(tmp_path):
    page = {"data": {"records": [{"date": f"2022-03-{d:02d}", "stats": {"tanks": d}} for d in range(1, 31)]
                     + [{"date": f"2022-04-{d:02d}", "stats": {"tanks": d}} for d in range(1, 21)],
                     "paging": {"next_url": "https://russianwarship.rip/api/v2/statistics?offset=50&limit=50"}}}

    def fetch(url):
        if "offset=0&" in url:
            return json.dumps(page).encode()
        raise FetchError("HTTP 422")
    paths = UaGsCollector().collect(ctx(tmp_path, fetch))
    assert len(json.loads(paths[0].read_text())["records"]) == 50


# --- Oryx -------------------------------------------------------------------

def test_parse_oryx_totals_and_categories():
    ru = parse_oryx((FIX / "oryx_russia.html").read_text(encoding="utf-8"))
    assert ru["totals"] == {"total": 24341, "destroyed": 19294, "damaged": 1012, "abandoned": 1193, "captured": 2842}
    tanks = next(c for c in ru["categories"] if c["name"] == "Tanks")
    assert tanks == {"name": "Tanks", "total": 4461, "destroyed": 3366, "damaged": 165, "abandoned": 391, "captured": 539}
    aircraft = next(c for c in ru["categories"] if c["name"] == "Aircraft")
    assert aircraft["abandoned"] == 0 and aircraft["captured"] == 0
    assert not any(c["name"].startswith("Losses of") for c in ru["categories"])
    ua = parse_oryx((FIX / "oryx_ukraine.html").read_text(encoding="utf-8"))
    assert ua["totals"]["total"] == 12416 and len(ua["categories"]) >= 20


def test_parse_oryx_rejects_unknown_layout():
    with pytest.raises(ValueError):
        parse_oryx("<html><h3>rien</h3></html>")


def test_oryx_collector_appends_daily_history(tmp_path):
    pages = {SOURCES["oryx"]["urls"]["RU"]: (FIX / "oryx_russia.html").read_bytes(),
             SOURCES["oryx"]["urls"]["UA"]: (FIX / "oryx_ukraine.html").read_bytes()}
    OryxCollector().collect(ctx(tmp_path, pages.__getitem__, date(2026, 12, 4)))
    c = OryxCollector()
    paths = c.collect(ctx(tmp_path, pages.__getitem__))
    out = json.loads(paths[0].read_text())
    assert [h["date"] for h in out["history"]] == ["2026-12-04", "2026-12-05"]
    assert out["history"][-1]["RU"]["total"] == 24341 and out["history"][-1]["UA"]["total"] == 12416
    assert out["current"]["RU"]["categories"][0]["name"] == "Tanks"
    assert c.data_date == "2026-12-05"
    assert_valid(tmp_path, paths)


# --- Mediazona / UALosses ---------------------------------------------------

def test_parse_mediazona_headline_infers_year():
    html = (FIX / "mediazona_casualties.html").read_text(encoding="utf-8")
    assert parse_mediazona(html, date(2026, 12, 5)) == {"date": "2026-11-23", "killed": 289000}
    # en janvier, « December 30 » renvoie à l'année précédente
    jan = '<meta property="og:description" content="1,000 deaths confirmed by December 30">'
    assert parse_mediazona(jan, date(2027, 1, 3))["date"] == "2026-12-30"


def test_parse_mediazona_rejects_changed_layout():
    with pytest.raises(ValueError):
        parse_mediazona("<html></html>", date(2026, 12, 5))


def test_parse_ualosses_status_counts():
    got = parse_ualosses((FIX / "ualosses_soldiers.html").read_text(encoding="utf-8"))
    assert got == {"total": 234573, "dead": 115952, "missing": 105788, "prisoner": 12833, "released": 7205}


def test_counter_collectors_write_valid_history(tmp_path):
    mz = MediazonaCollector()
    p1 = mz.collect(ctx(tmp_path, lambda u: (FIX / "mediazona_casualties.html").read_bytes()))
    ul = UaLossesCollector()
    p2 = ul.collect(ctx(tmp_path, lambda u: (FIX / "ualosses_soldiers.html").read_bytes()))
    assert mz.data_date == "2026-11-23" and ul.data_date == "2026-12-05"
    out = json.loads(p2[0].read_text())
    assert out["subject"] == "UA" and out["history"][0]["dead"] == 115952
    assert_valid(tmp_path, p1 + p2)


# --- Déclarations saisies à la main ------------------------------------------

def test_statements_yaml_to_json(tmp_path):
    (tmp_path / "losses").mkdir()
    (tmp_path / "losses" / "statements.yaml").write_text(yaml.safe_dump({"items": [
        {"date": date(2026, 11, 23), "declared_by": "independent", "subject": "civilians_UA", "killed": 17994,
         "wounded": 57854, "note": "HCDH", "source": {"name": "HRMMU", "url": "https://ukraine.un.org/x"}},
        {"date": date(2025, 2, 16), "declared_by": "UA", "subject": "UA", "killed": 46000,
         "source": {"name": "x", "url": "https://example.org"}},
    ]}, allow_unicode=True))
    c = StatementsCollector()
    paths = c.collect(ctx(tmp_path, None))
    out = json.loads(paths[0].read_text())
    assert [i["date"] for i in out["items"]] == ["2026-11-23", "2025-02-16"]
    assert c.data_date == "2026-11-23"
    assert_valid(tmp_path, paths)


def test_statements_reject_non_https_source(tmp_path):
    (tmp_path / "losses").mkdir()
    (tmp_path / "losses" / "statements.yaml").write_text(yaml.safe_dump({"items": [
        {"date": "2026-01-01", "declared_by": "UA", "subject": "UA", "killed": 1,
         "source": {"name": "x", "url": "javascript:alert(1)"}}]}))
    paths = StatementsCollector().collect(ctx(tmp_path, None))
    assert validate_files(tmp_path, [str(paths[0].relative_to(tmp_path))])


def test_drones_production_yaml_in_repo_is_valid(tmp_path):
    import shutil
    (tmp_path / "drones").mkdir()
    shutil.copy(Path(__file__).parents[2] / "data" / "drones" / "production.yaml", tmp_path / "drones")
    c = DronesProductionCollector()
    paths = c.collect(ctx(tmp_path, None))
    assert c.name == "drones_production" and c.data_date
    assert_valid(tmp_path, paths)
