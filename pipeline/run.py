"""Point d'entrée : python -m pipeline.run [--only NAME] [--data-dir data]."""
from __future__ import annotations

import argparse
import logging
from datetime import UTC, datetime
from pathlib import Path

from pipeline.collectors.aid import KielAidCollector
from pipeline.collectors.battle_forces import BattleForcesCollector
from pipeline.collectors.battles import BattlesCollector
from pipeline.collectors.energy import RussianOilStrikesCollector, UkrenergoCollector
from pipeline.collectors.firms import FirmsCollector
from pipeline.collectors.forces import ForcesCollector
from pipeline.collectors.fortifications import FortificationsCollector
from pipeline.collectors.front_deepstate import DeepStateCollector
from pipeline.collectors.front_frames import FrontFramesCollector
from pipeline.collectors.front_isw import IswCollector
from pipeline.collectors.geopolitics import GeopoliticsCollector
from pipeline.collectors.gnss import GnssJammingCollector
from pipeline.collectors.hybrid import HybridCollector
from pipeline.collectors.localities import LocalitiesCollector
from pipeline.collectors.logistics import LogisticsStrikesCollector
from pipeline.collectors.losses import (
    DronesProductionCollector,
    GeoHighlightsCollector,
    MediazonaCollector,
    OryxCollector,
    StatementsCollector,
    UaGsCollector,
    UaLossesCollector,
)
from pipeline.collectors.osint import OsintCollector
from pipeline.collectors.ru_capture_claims import RuCaptureClaimsCollector
from pipeline.collectors.ru_mod_claims import RuModUaClaimsCollector
from pipeline.collectors.strikes_airforce import AirforceCollector
from pipeline.collectors.strikes_ru_mod import RuModDronesCollector
from pipeline.collectors.ua_general_staff import UaGeneralStaffCollector
from pipeline.core import Collector, Context, load_sources, run_all
from pipeline.geo.weekly import WeeklyFront
from pipeline.net import allowed_hosts_from, make_fetch

SOURCES_PATH = Path(__file__).with_name("sources.yaml")


REGISTRY: list[tuple[str, type]] = [
    ("deepstate", DeepStateCollector),
    ("isw", IswCollector),
    ("airforce_ua", AirforceCollector),
    ("ru_mod", RuModDronesCollector),
    ("firms", FirmsCollector),
    ("ukrenergo", UkrenergoCollector),
    ("kiel", KielAidCollector),
    ("ua_gs", UaGsCollector),
    ("oryx", OryxCollector),
    ("mediazona", MediazonaCollector),
    ("ualosses", UaLossesCollector),
    ("gpsjam", GnssJammingCollector),
]


def build_collectors(sources: dict) -> list[Collector]:
    collectors: list[Collector] = [cls() for key, cls in REGISTRY if key in sources]
    return collectors + [WeeklyFront(), LocalitiesCollector(), StatementsCollector(), DronesProductionCollector(),
                         OsintCollector(), GeopoliticsCollector(), GeoHighlightsCollector(), ForcesCollector(),
                         BattlesCollector(), BattleForcesCollector(), FrontFramesCollector(),
                         HybridCollector(), RussianOilStrikesCollector(), LogisticsStrikesCollector()] + \
        ([FortificationsCollector()] if "fortifications" in sources else []) + \
        ([UaGeneralStaffCollector()] if "general_staff_ua" in sources else []) + \
        ([RuModUaClaimsCollector()] if "ru_mod" in sources else []) + \
        ([RuCaptureClaimsCollector()] if "ru_mod" in sources else [])  # après localités, batailles et fil OSINT


def make_context(data_dir: Path, sources: dict) -> Context:
    fetch = make_fetch(allowed_hosts_from(sources))
    return Context(data_dir=data_dir, today=datetime.now(UTC).date(), sources=sources, fetch=fetch)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--data-dir", default="data")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    sources = load_sources(SOURCES_PATH)
    collectors = [c for c in build_collectors(sources) if not args.only or c.name == args.only]
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    run_all(collectors, make_context(data_dir, sources))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
