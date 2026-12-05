import json
import shutil
from datetime import date
from pathlib import Path

import yaml

from pipeline.collectors.forces import ForcesCollector, find_units
from pipeline.core import Context
from pipeline.validate import validate_files

ROOT = Path(__file__).parents[2]


def test_find_units_patterns():
    assert find_units("Бійці 47 ОМБр відбили штурм") == [("47 ОМБр", "UA")]
    assert find_units("the Russian 76th Guards Air Assault Division attacked") == [("76th Guards Air Assault Division", "RU")]
    assert find_units("Ukraine's 3rd Separate Assault Brigade") == [("3rd Separate Assault Brigade", "UA")]
    assert find_units("подразделения 35-й мотострелковой бригады ВС РФ")[0][0] == "35-й мотострелковой бригады"
    assert find_units("в 2024 году") == []


def _item(date_, sectors, title, tags=("combat",)):
    return {"id": "x", "source_key": "k", "source": {"name": "S", "url": "https://s"}, "declared_by": "UA",
            "date": date_, "title": title, "text": "", "url": "https://s/1", "tags": list(tags), "places": [],
            "sectors": sectors, "confidence": "non confirmé"}


def test_collector_aggregates_by_sector(tmp_path):
    (tmp_path / "forces").mkdir()
    (tmp_path / "osint").mkdir()
    shutil.copy(ROOT / "data" / "forces" / "sectors.geojson", tmp_path / "forces")
    (tmp_path / "forces" / "units.yaml").write_text(yaml.safe_dump({"items": [
        {"unit": "47 ОМБр", "side": "UA", "sector": "Pokrovsk", "as_of": date(2026, 11, 30),
         "source": {"name": "x", "url": "https://example.org"}}]}, allow_unicode=True))
    (tmp_path / "osint" / "feed.json").write_text(json.dumps({"items": [
        _item("2026-12-05T10:00:00+00:00", ["Pokrovsk"], "47 ОМБр near Pokrovsk"),
        _item("2026-12-01T10:00:00+00:00", ["Pokrovsk", "Koupiansk"], "93 ОМБр moved", ["frappe"]),
        _item("2026-11-20T10:00:00+00:00", ["Pokrovsk"], "older"),
        _item("2026-10-01T10:00:00+00:00", ["Pokrovsk"], "too old"),
    ]}))
    c = ForcesCollector()
    paths = c.collect(Context(data_dir=tmp_path, today=date(2026, 12, 5), sources={}, fetch=None))
    out = json.loads(paths[0].read_text())["sectors"]
    p = out["Pokrovsk"]
    assert (p["osint_7d"], p["osint_30d"]) == (2, 3)
    assert p["by_tag"] == {"combat": 2, "frappe": 1}
    assert [u["name"] for u in p["units_cited"]] == ["47 ОМБр"]  # « 93 ОМБр » : item multi-secteurs
    assert p["units_manual"][0]["as_of"] == "2026-11-30"
    assert out["Koupiansk"]["osint_30d"] == 1
    assert validate_files(tmp_path, [str(paths[0].relative_to(tmp_path))]) == []
