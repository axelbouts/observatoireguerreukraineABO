import json
from datetime import date
from pathlib import Path

import yaml

from pipeline.collectors.strikes_ru_mod import RuModDronesCollector, parse_claim
from pipeline.core import Context
from pipeline.telegram import parse_channel_page
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))


def claims(fixture):
    posts = parse_channel_page((FIX / fixture).read_text(encoding="utf-8"), "mod_russia")
    return {c["post_id"]: c for p in posts if (c := parse_claim(p))}


def test_recent_wording_total():
    c = claims("modru_2026-12-05.html")
    assert list(c) == [69619]
    assert c[69619]["drones"] == 92 and c[69619]["period"] == "night" and c[69619]["date"] == "2026-12-05"
    assert c[69619]["post_url"] == "https://t.me/mod_russia/69619"


def test_total_with_regional_list_is_not_double_counted():
    assert claims("modru_2025-03.html")[49984]["drones"] == 21


def test_2024_wordings_number_words_and_listed_counts():
    c = claims("modru_2024-02.html")
    assert c[35980]["drones"] == 2  # « два украинских беспилотных летательных аппарата »
    assert c[35980]["date"] == "2024-02-24"  # 22:10 UTC = 01:10 à Moscou
    assert c[35990]["drones"] == 4  # (1 БПЛА) + (2 БПЛА) + « уничтожен БПЛА »


def test_ignores_weekly_and_frontline_summaries():
    def post(text):
        return {"id": 1, "url": "https://t.me/mod_russia/1", "datetime": "2026-12-01T10:00:00+00:00", "text": text}
    assert parse_claim(post("За неделю дежурными средствами ПВО уничтожены 900 беспилотных летательных аппаратов")) is None
    assert parse_claim(post("Средствами противовоздушной обороны сбиты 300 беспилотных летательных аппаратов")) is None
    assert parse_claim(post("Дежурными средствами ПВО перехвачен и уничтожен украинский беспилотный летательный аппарат"))["drones"] == 1


def test_collector_merges_runs_by_post_id(tmp_path):
    page = (FIX / "modru_2026-12-05.html").read_bytes()

    def fetch(url):
        return page if "before" not in url else b"<html></html>"
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch)
    RuModDronesCollector(delay=0).collect(ctx)
    c = RuModDronesCollector(delay=0)
    paths = c.collect(ctx)
    out = json.loads(paths[0].read_text())
    assert out["declared_by"] == "RU" and [x["post_id"] for x in out["claims"]] == [69619]
    assert out["state"]["done"] is True and c.data_date == "2026-12-05"
    assert validate_files(tmp_path, [str(paths[0].relative_to(tmp_path))]) == []
