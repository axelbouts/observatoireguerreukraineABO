"""Socle du pipeline : contexte, protocole des collecteurs, exécution isolée et meta.json."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol, TypedDict

import yaml

from pipeline.validate import validate_files

log = logging.getLogger("pipeline")


class SourceRef(TypedDict):
    name: str
    url: str


@dataclass
class Context:
    data_dir: Path
    today: date
    sources: dict[str, Any]
    fetch: Callable[[str], bytes]


class Collector(Protocol):
    name: str

    def collect(self, ctx: Context) -> list[Path]: ...


def load_sources(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return {k: v for k, v in raw.items() if v.get("enabled", False)}


def source_ref(src: dict[str, Any]) -> SourceRef:
    return {"name": src["name"], "url": src["urls"]["site"]}


def write_json_atomic(path: Path, obj: Any) -> None:
    """Écrit via un fichier temporaire puis rename : jamais de fichier à moitié écrit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


class InvalidOutput(Exception):
    """Fichiers produits non conformes à leur schéma (le workflow les restaure depuis git)."""

    def __init__(self, invalid: list[tuple[str, str]]):
        self.invalid = invalid
        super().__init__("schéma invalide : " + " ; ".join(f"{r}: {m}" for r, m in invalid))


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def run_all(collectors: list[Collector], ctx: Context) -> dict:
    meta_path = ctx.data_dir / "meta.json"
    previous = json.loads(meta_path.read_text()) if meta_path.exists() else {"collectors": {}}
    entries = dict(previous.get("collectors", {}))
    for c in collectors:
        prev = entries.get(c.name, {})
        attempt = _now()
        try:
            files = c.collect(ctx)
            rels = [str(Path(f).relative_to(ctx.data_dir)) for f in files]
            invalid = validate_files(ctx.data_dir, rels)
            if invalid:
                raise InvalidOutput(invalid)
            entries[c.name] = {
                "status": "ok", "last_success": attempt, "last_attempt": attempt, "error": None,
                "files": sorted(str(Path(f).relative_to(ctx.data_dir)) for f in files),
                "data_date": getattr(c, "data_date", None),  # date de la donnée la plus récente
            }
        except Exception as exc:  # isolation : un collecteur ne casse pas les autres
            log.exception("collecteur %s en échec", c.name)
            entries[c.name] = {
                **({"invalid_files": [r for r, _ in exc.invalid]} if isinstance(exc, InvalidOutput) else {}),
                "status": "error", "last_success": prev.get("last_success"), "last_attempt": attempt,
                "error": f"{type(exc).__name__}: {exc}"[:500], "files": prev.get("files", []),
                "data_date": prev.get("data_date"),
            }
    meta = {"generated_at": _now(), "collectors": entries}
    write_json_atomic(meta_path, meta)
    return meta
