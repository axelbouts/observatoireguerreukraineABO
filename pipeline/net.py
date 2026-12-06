"""Fetch HTTPS sécurisé : liste blanche d'hôtes (y compris après redirection), taille et durée bornées."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

USER_AGENT = "observatoire-ukraine/0.1"
MAX_REDIRECTS = 5


class FetchError(Exception):
    pass


class Fetched(bytes):
    """Corps de la réponse (des `bytes` ordinaires) qui garde aussi ses en-têtes (`Last-Modified`…)."""

    headers: dict[str, str]

    def __new__(cls, body: bytes, headers: dict[str, str] | None = None) -> Fetched:
        obj = super().__new__(cls, body)
        obj.headers = {k.lower(): v for k, v in (headers or {}).items()}
        return obj


def allowed_hosts_from(sources: dict[str, Any]) -> set[str]:
    return {h for s in sources.values() for h in s.get("hosts", [])}


def _check(url: str, allowed: set[str]) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise FetchError(f"schéma refusé (https obligatoire) : {url}")
    if parts.hostname not in allowed:
        raise FetchError(f"hôte hors liste blanche : {parts.hostname}")


def make_fetch(
    allowed_hosts: set[str], timeout: float = 30, max_bytes: int = 50_000_000, transport: Any = None
) -> Callable[[str], bytes]:
    client = httpx.Client(
        follow_redirects=False, timeout=timeout, transport=transport, headers={"User-Agent": USER_AGENT}
    )

    def fetch(url: str) -> bytes:
        for _ in range(MAX_REDIRECTS + 1):
            _check(url, allowed_hosts)
            with client.stream("GET", url) as resp:
                if resp.is_redirect:
                    url = urljoin(url, resp.headers["location"])
                    continue
                if resp.status_code >= 400:
                    raise FetchError(f"HTTP {resp.status_code} pour {url}")
                chunks, size = [], 0
                for chunk in resp.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise FetchError(f"taille maximale dépassée ({max_bytes} octets) : {url}")
                    chunks.append(chunk)
                return Fetched(b"".join(chunks), dict(resp.headers))
        raise FetchError(f"trop de redirections : {url}")

    return fetch
