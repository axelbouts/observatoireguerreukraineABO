import json
from datetime import date
from pathlib import Path

import yaml

from pipeline.collectors.hybrid import HybridCollector, classify
from pipeline.core import Context
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))


def test_classify():
    c = classify("Lithuania reports balloons from Belarus violating airspace", "")
    assert c["countries"] == ["LT"] and "drones / espace aérien" in c["categories"]
    assert classify("Baltic cable damaged, Finland suspects anchor drag by shadow fleet tanker", "Russia denies")["attribution"] == "Russie évoquée"
    assert classify("Weather in Warsaw", "") is None
    assert classify("Russian drones hit Kharkiv", "") is None  # pas de pays européen ciblé
    many = "Poland, Latvia, Estonia, Germany, France and Romania signed"
    assert classify("Conference on the shadow fleet", many) is None


def test_collector(tmp_path):
    (tmp_path / "hybrid").mkdir()
    (tmp_path / "hybrid" / "incidents.yaml").write_text("""items:
  - {date: 2026-11-15, title: Cyberattaque contre un hôpital, url: "https://example.org/a",
     source: {name: Ex, url: "https://example.org"}, categories: [cyber], countries: [CZ], attribution: non attribuée}
""")
    feed = SOURCES["hybrid_notesfrompoland"]["urls"]["feed"]

    def fetch(url):
        if url == feed:
            return (FIX / "rss_hybrid.xml").read_bytes()
        raise RuntimeError("hors ligne")
    paths = HybridCollector().collect(Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch))
    out = json.loads(paths[0].read_text())
    titles = [i["title"] for i in out["items"]]
    assert len(out["items"]) == 3 and "Warsaw opens new metro line" not in titles
    sab = next(i for i in out["items"] if "railway" in i["title"])
    assert sab["countries"] == ["PL"] and sab["categories"] == ["sabotage"] and sab["attribution"] == "Russie évoquée"
    assert any(i["origin"] == "manual" for i in out["items"])
    assert "hybrid_therecord" in out["source_errors"]
    assert validate_files(tmp_path, ["hybrid/incidents.json"]) == []
