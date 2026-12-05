import json
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

from pipeline.collectors.osint import (
    Gazetteer,
    OsintCollector,
    mark_confirmed,
    merge,
    parse_rss,
    plain_text,
    safe_url,
    tags_for,
    telegram_item,
)
from pipeline.core import Context
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parents[2]
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))
OSINT = {k: v for k, v in SOURCES.items() if v.get("kind") == "osint"}


def gaz():
    return Gazetteer.load(ROOT / "data" / "forces" / "sectors.geojson")


def test_plain_text_strips_markup_and_scripts():
    assert plain_text('<p>a <b>b</b><script>alert(1)</script></p><img src=x onerror=y>c &amp; d') == "a b \n c & d"


def test_safe_url_only_https_on_source_host():
    hosts = ["kyivindependent.com"]
    assert safe_url("https://kyivindependent.com/x", hosts) == "https://kyivindependent.com/x"
    for bad in ["javascript:alert(1)", "http://kyivindependent.com/x", "https://evil.com/x", "data:text/html,x", ""]:
        assert safe_url(bad, hosts) is None


def test_parse_rss_real_feeds():
    ki = parse_rss((FIX / "rss_kyivindependent.xml").read_bytes(), ["kyivindependent.com"])
    assert len(ki) >= 10
    assert ki[0]["url"].startswith("https://kyivindependent.com/") and ki[0]["date"].endswith("+00:00")
    assert "<" not in ki[0]["text"]
    up = parse_rss((FIX / "rss_pravda.xml").read_bytes(), ["www.pravda.com.ua"])
    assert len(up) >= 10


def test_parse_rss_drops_items_with_foreign_links():
    xml = b"""<rss><channel><item><title>t</title><link>https://evil.com/a</link>
      <pubDate>Sat, 05 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
    assert parse_rss(xml, ["kyivindependent.com"]) == []


def test_gazetteer_finds_declined_forms_and_sector():
    g = gaz()
    assert g.find("Бої біля Покровська та Мирнограда") == ["Pokrovsk", "Myrnohrad"]
    assert g.find("Russian troops near Kupiansk") == ["Koupiansk"]
    assert g.sector("Pokrovsk") == "Pokrovsk"
    assert g.sector("Moscou") is None


def test_tags():
    assert set(tags_for("Massive drone and missile attack on energy grid, 3 killed")) == {"frappe", "drones", "énergie", "pertes"}
    assert tags_for("Переговори щодо перемир'я") == ["diplomatie"]


def test_telegram_item_title_from_first_line():
    it = telegram_item({"url": "https://t.me/rybar/1", "datetime": "2026-12-05T10:00:00+00:00",
                        "text": "📝Время подтянуть тылы📝\nтекст"})
    assert it["title"] == "Время подтянуть тылы📝" and it["text"] == "текст"


def _item(src, date_, places, tags, title="t"):
    return {"id": f"{src}{date_}{title}", "source_key": src, "date": date_, "title": title,
            "places": places, "tags": tags, "confidence": "non confirmé"}


def test_confirmation_needs_two_sources_same_place_and_theme_within_36h():
    a = _item("ki", "2026-12-05T08:00:00+00:00", ["Pokrovsk"], ["combat"])
    b = _item("rybar", "2026-12-05T20:00:00+00:00", ["Pokrovsk"], ["combat", "drones"])
    c = _item("ki", "2026-12-05T09:00:00+00:00", ["Pokrovsk"], ["combat"])  # même source
    d = _item("up", "2026-12-08T09:00:00+00:00", ["Pokrovsk"], ["combat"])  # trop tard
    mark_confirmed([a, c, d])
    assert {a["confidence"], c["confidence"], d["confidence"]} == {"non confirmé"}
    mark_confirmed([a, b, d])
    assert a["confidence"] == b["confidence"] == "confirmé" and d["confidence"] == "non confirmé"


def test_merge_dedups_and_expires():
    now = datetime(2026, 12, 6, tzinfo=UTC)
    old = _item("ki", "2026-10-01T00:00:00+00:00", [], [])
    x = _item("ki", "2026-12-05T00:00:00+00:00", [], [], "Same Title!")
    y = _item("ki", "2026-12-04T00:00:00+00:00", [], [], "same title")
    out = merge([old, y], [x], now)
    assert [i["id"] for i in out] == [x["id"]]


def test_collector_end_to_end_with_one_source_down(tmp_path):
    (tmp_path / "forces").mkdir()
    (tmp_path / "forces" / "sectors.geojson").write_text((ROOT / "data" / "forces" / "sectors.geojson").read_text())
    pages = {
        OSINT["osint_kyivindependent"]["urls"]["feed"]: FIX / "rss_kyivindependent.xml",
        OSINT["osint_pravda"]["urls"]["feed"]: FIX / "rss_pravda.xml",
        OSINT["osint_meduza"]["urls"]["feed"]: FIX / "rss_meduza.xml",
        OSINT["osint_deepstate"]["urls"]["feed"]: FIX / "tg_deepstate.html",
        OSINT["osint_rybar"]["urls"]["feed"]: FIX / "tg_rybar.html",
    }

    def fetch(url):
        if url in pages:
            return pages[url].read_bytes()
        if "?before=" in url:
            return b"<html></html>"
        raise OSError("hors ligne")
    c = OsintCollector(delay=0)
    paths = c.collect(Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch))
    out = json.loads(paths[0].read_text())
    assert "osint_bellingcat" in out["source_errors"]
    keys = {i["source_key"] for i in out["items"]}
    assert {"osint_kyivindependent", "osint_pravda", "osint_deepstate", "osint_rybar"} <= keys
    meduza = [i for i in out["items"] if i["source_key"] == "osint_meduza"]
    assert len(meduza) < 30  # filtrage de pertinence sur un flux généraliste
    assert out["telegram_state"]["osint_rybar"]["newest"] > 0
    assert c.data_date
    assert validate_files(tmp_path, [str(paths[0].relative_to(tmp_path))]) == []
