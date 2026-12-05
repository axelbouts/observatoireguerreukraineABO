import json
from datetime import date
from pathlib import Path

from pipeline.core import Context, load_sources, run_all


class OkCollector:
    name = "ok"

    def collect(self, ctx):
        p = ctx.data_dir / "ok.json"
        p.write_text("{}")
        return [p]


class BoomCollector:
    name = "boom"

    def collect(self, ctx):
        raise RuntimeError("format inattendu")


def make_ctx(tmp_path: Path) -> Context:
    return Context(data_dir=tmp_path, today=date(2026, 12, 5), sources={}, fetch=lambda url: b"")


def test_run_all_writes_meta_ok(tmp_path):
    meta = run_all([OkCollector()], make_ctx(tmp_path))
    on_disk = json.loads((tmp_path / "meta.json").read_text())
    assert on_disk == meta
    c = meta["collectors"]["ok"]
    assert c["status"] == "ok"
    assert c["error"] is None
    assert c["last_success"] == c["last_attempt"]
    assert c["files"] == ["ok.json"]


def test_failing_collector_isolated(tmp_path):
    (tmp_path / "meta.json").write_text(json.dumps({
        "generated_at": "2026-12-04T05:00:00+00:00",
        "collectors": {"boom": {"status": "ok", "last_success": "2026-12-04T05:00:00+00:00",
                                "last_attempt": "2026-12-04T05:00:00+00:00", "error": None, "files": ["b.json"]}},
    }))
    meta = run_all([BoomCollector(), OkCollector()], make_ctx(tmp_path))
    boom = meta["collectors"]["boom"]
    assert boom["status"] == "error"
    assert "format inattendu" in boom["error"]
    assert boom["last_success"] == "2026-12-04T05:00:00+00:00"
    assert boom["files"] == ["b.json"]
    assert meta["collectors"]["ok"]["status"] == "ok"


def test_load_sources_skips_disabled(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("a:\n  enabled: true\n  hosts: [x.org]\nb:\n  enabled: false\n  hosts: [y.org]\n")
    assert list(load_sources(p)) == ["a"]


class DatedCollector(OkCollector):
    name = "dated"
    data_date = "2026-12-04"


def test_meta_records_data_date(tmp_path):
    meta = run_all([DatedCollector(), OkCollector()], make_ctx(tmp_path))
    assert meta["collectors"]["dated"]["data_date"] == "2026-12-04"
    assert meta["collectors"]["ok"]["data_date"] is None


class InvalidCollector:
    name = "invalid"

    def collect(self, ctx):
        p = ctx.data_dir / "front" / "weekly.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('{"weeks": [{"week": "bad"}]}')
        return [p]


def test_invalid_output_marks_collector_error_others_ok(tmp_path):
    meta = run_all([InvalidCollector(), OkCollector()], make_ctx(tmp_path))
    assert meta["collectors"]["invalid"]["status"] == "error"
    assert "schéma" in meta["collectors"]["invalid"]["error"]
    assert meta["collectors"]["invalid"]["invalid_files"] == ["front/weekly.json"]
    assert meta["collectors"]["ok"]["status"] == "ok"
