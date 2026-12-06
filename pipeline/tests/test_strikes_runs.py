"""Exécutions successives du collecteur sur un faux canal Telegram (pannes, fin de canal, posts anormaux)."""
import json
from datetime import UTC, date, datetime, timedelta

from pipeline.collectors.strikes_airforce import AirforceCollector, parse_report
from pipeline.core import Context, run_all

SRC = {"name": "PS", "declared_by": "UA", "hosts": ["t.me"], "urls": {"site": "https://t.me/kpszsu", "feed": "https://t.me/s/kpszsu"}}
T0 = datetime(2026, 1, 1, 6, 0, tzinfo=UTC)


def report_text(n):
    return f"⚡️ ЗБИТО {n} ВОРОЖИХ БПЛА\nВночі противник атакував {n + 10} ударними БпЛА типу Shahed."


class FakeChannel:
    """Messages 1..N, un bilan tous les 10 ids (un par « jour »)."""

    def __init__(self, first, last, texts=None):
        self.first, self.last, self.texts = first, last, texts or {}

    def text(self, i):
        return self.texts.get(i, report_text(i) if i % 10 == 0 else "Загроза БпЛА")

    def page(self, before=None):
        top = self.last if before is None else before - 1
        ids = [i for i in range(max(self.first, top - 19), top + 1)]
        body = "".join(
            f'<div data-post="kpszsu/{i}"><div class="tgme_widget_message_text js-message_text">{self.text(i)}</div>'
            f'<time datetime="{(T0 + timedelta(days=i // 10)).isoformat()}"></time></div>' for i in ids)
        return f"<html><body>{body}</body></html>".encode()

    def fetch(self, url):
        return self.page(int(url.split("before=")[1]) if "before=" in url else None)


def run(tmp_path, ch, pages):
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources={"airforce_ua": SRC}, fetch=ch.fetch)
    meta = run_all([AirforceCollector(max_pages=pages, delay=0)], ctx)
    return meta["collectors"]["strikes_airforce"], json.loads((tmp_path / "strikes/daily.json").read_text())


def ids(out):
    return {d["post_id"] for d in out["days"]}


def test_outage_longer_than_budget_leaves_no_permanent_gap(tmp_path):
    ch = FakeChannel(1, 400)
    for _ in range(30):
        run(tmp_path, ch, 3)
    ch.last = 1200  # 800 nouveaux messages = 40 pages, budget 3 pages/run
    for _ in range(40):
        status, out = run(tmp_path, ch, 3)
    assert status["status"] == "ok"
    assert ids(out) == set(range(10, 1201, 10))


def test_channel_start_without_old_posts_ends_backfill(tmp_path):
    ch = FakeChannel(3, 100)  # le premier message existant n'est pas 1, aucun avant 2022
    for _ in range(8):
        status, out = run(tmp_path, ch, 2)
    assert status["status"] == "ok"
    assert out["backfill_complete"] is True
    assert ids(out) == set(range(10, 101, 10))


def test_impossible_date_post_does_not_block_collector(tmp_path):
    bad = "⚡️ ЗБИТО 5 ВОРОЖИХ БПЛА\nУ ніч на 31 лютого противник атакував 9 ударними БпЛА типу Shahed."
    ch = FakeChannel(1, 60, {50: bad})
    for _ in range(4):
        status, out = run(tmp_path, ch, 2)
    assert status["status"] == "ok"
    assert {10, 20, 30, 40, 60} <= ids(out)


def test_lost_ew_decoys_counted_as_neutralised():
    text = ("⚡️ ЗБИТО 68 ВОРОЖИХ БПЛА, 43 БЕЗПІЛОТНИКИ-ІМІТАТОРИ – НЕ ДОСЯГЛИ ЦІЛЕЙ (ЛОКАЦІЙНО ВТРАЧЕНІ)\n"
            "У ніч на 6 березня 2025 року противник атакував 112-ма ударними БпЛА типу Shahed.\n"
            "💥 Станом на 09.00 підтверджено збиття 68-ми ударних БпЛА.\n"
            "43 ворожі безпілотники-імітатори — локаційно втрачені  (без негативних наслідків).")
    r = parse_report({"id": 1, "datetime": "2025-03-06T07:00:00+00:00", "url": "https://t.me/kpszsu/1", "text": text})
    assert r["destroyed"]["drones"] == 68
    assert r["lost_ew"] == 43


def test_crawler_retries_transient_network_errors(monkeypatch):
    from pipeline import telegram
    monkeypatch.setattr(telegram.time, "sleep", lambda s: None)
    calls = []

    def flaky(url):
        calls.append(url)
        if len(calls) == 1:
            raise OSError("Connection reset by peer")
        return b"ok"
    assert telegram._fetch_retry(flaky, "https://t.me/s/x") == b"ok" and len(calls) == 2


class HoleChannel(FakeChannel):
    """Messages 181..200 supprimés ; comme sur @mod_russia, la page juste au-dessus du trou revient vide."""

    def page(self, before=None):
        if before == 201:
            return b"<html><body></body></html>"
        if before is not None and 181 <= before - 1 <= 200:
            before = 181
        return super().page(before)


def test_empty_page_above_deleted_posts_is_not_channel_start(tmp_path):
    ch = HoleChannel(1, 400)
    for _ in range(10):
        status, out = run(tmp_path, ch, 5)
    assert status["status"] == "ok"
    assert ids(out) == set(range(10, 401, 10)) - {190, 200}  # 190 et 200 supprimés, rien d'autre ne manque
    assert out["backfill_complete"] is True
