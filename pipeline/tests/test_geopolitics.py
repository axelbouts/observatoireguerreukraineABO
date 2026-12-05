import json
from datetime import date
from pathlib import Path

import yaml

from pipeline.collectors.geopolitics import GeopoliticsCollector, actors_in, parse_feed, parse_gdelt, themes_in
from pipeline.core import Context
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))


def test_actor_detection_multilingual():
    assert actors_in("Kremlin says talks with Kyiv stalled") == ["RU"]
    assert set(actors_in("Macron and Merz meet Zelensky in Berlin")) == {"UA", "FR", "DE"}
    assert actors_in("Пєсков: Кремль не бачить прогресу") == ["RU"]
    assert actors_in("NATO chief Rutte visits Kyiv") == ["NATO"]
    assert actors_in("Weather in Lviv") == []


def test_themes():
    assert "sanctions" in themes_in("EU adopts new sanctions package against shadow fleet")
    assert "négociations" in themes_in("Ceasefire talks resume")
    assert "aide militaire" in themes_in("New Patriot air defense package")
    assert "aide militaire" not in themes_in("Zakharova on US statement on weapons testing in outer space")
    assert "négociations" in themes_in("Ukraine Peace and Security Consultation")
    assert "escalade" in themes_in("Moscow warns of nuclear escalation")


def test_parse_atom_and_rss_feeds():
    mid = parse_feed((FIX / "atom_midru.xml").read_bytes(), ["mid.ru"])
    assert len(mid) == 10 and all(i["url"].startswith("https://mid.ru/") for i in mid)  # http -> https
    assert mid[0]["date"] == "2026-12-05T12:05:37+00:00"
    eu = parse_feed((FIX / "rss_consilium.xml").read_bytes(), ["www.consilium.europa.eu"])
    assert len(eu) == 20
    uk = parse_feed((FIX / "atom_govuk.xml").read_bytes(), ["www.gov.uk"])
    assert len(uk) == 20 and "<" not in uk[0]["summary"]


def test_parse_feed_rejects_foreign_hosts():
    xml = b"<rss><channel><item><title>x</title><link>https://evil.example/a</link><pubDate>Sat, 05 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"
    assert parse_feed(xml, ["mid.ru"]) == []


def test_parse_gdelt_and_rate_limit_message():
    arts = parse_gdelt((FIX / "gdelt_us.json").read_bytes())
    assert arts and arts[0]["date"] == "2026-12-04T04:30:00+00:00" and arts[0]["url"].startswith("https://")
    try:
        parse_gdelt(b"Please limit requests to one every 5 seconds")
    except ValueError as exc:
        assert "non JSON" in str(exc)
    else:
        raise AssertionError("ValueError attendue")


def test_collector_official_osint_and_gdelt_down(tmp_path):
    (tmp_path / "osint").mkdir()
    (tmp_path / "osint" / "feed.json").write_text(json.dumps({"items": [{
        "id": "aaaaaaaaaaaa", "source_key": "osint_kyivindependent",
        "source": {"name": "The Kyiv Independent", "url": "https://kyivindependent.com"},
        "declared_by": "UA", "date": "2026-12-05T10:00:00+00:00", "title": "Kremlin rejects ceasefire proposal",
        "text": "", "url": "https://kyivindependent.com/x", "tags": ["diplomatie"], "places": [], "sectors": [],
        "confidence": "non confirmé"}]}))
    pages = {SOURCES["geo_midru"]["urls"]["feed"]: FIX / "atom_midru.xml",
             SOURCES["geo_consilium"]["urls"]["feed"]: FIX / "rss_consilium.xml",
             SOURCES["geo_govuk"]["urls"]["feed"]: FIX / "atom_govuk.xml"}

    def fetch(url):
        if url in pages:
            return pages[url].read_bytes()
        return b"Please limit requests to one every 5 seconds"
    c = GeopoliticsCollector()
    paths = c.collect(Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch))
    out = json.loads(paths[0].read_text())
    origins = {i["origin"] for i in out["items"]}
    assert origins == {"official", "press_osint"}
    assert "gdelt" in out["source_errors"]
    mid = [i for i in out["items"] if i["origin"] == "official" and i["actor"] == "RU"]
    assert mid and all(i["declared_by"] == "RU" for i in mid)
    assert len(mid) < 10  # filtre de pertinence
    ki = next(i for i in out["items"] if i["origin"] == "press_osint")
    assert ki["actor"] == "RU" and ki["declared_by"] == "independent" and "négociations" in ki["themes"]
    assert validate_files(tmp_path, [str(paths[0].relative_to(tmp_path))]) == []
