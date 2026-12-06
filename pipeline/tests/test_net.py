import gzip

import httpx
import pytest

from pipeline.net import FetchError, allowed_hosts_from, make_fetch


def transport(routes):
    def handler(request: httpx.Request):
        key = str(request.url)
        status, headers, body = routes[key]
        return httpx.Response(status, headers=headers, content=body)
    return httpx.MockTransport(handler)


def test_ok_returns_bytes():
    f = make_fetch({"a.org"}, transport=transport({"https://a.org/x": (200, {}, b"hello")}))
    assert f("https://a.org/x") == b"hello"


def test_response_keeps_headers():
    lm = "Thu, 03 Dec 2026 02:00:02 GMT"
    f = make_fetch({"a.org"}, transport=transport({"https://a.org/x": (200, {"Last-Modified": lm}, b"hi")}))
    body = f("https://a.org/x")
    assert isinstance(body, bytes) and body == b"hi" and body.headers["last-modified"] == lm


def test_http_scheme_rejected():
    f = make_fetch({"a.org"}, transport=transport({}))
    with pytest.raises(FetchError, match="https"):
        f("http://a.org/x")


def test_host_not_allowlisted_rejected():
    f = make_fetch({"a.org"}, transport=transport({}))
    with pytest.raises(FetchError, match="liste blanche"):
        f("https://evil.org/x")


def test_redirect_off_allowlist_rejected():
    routes = {"https://a.org/x": (302, {"location": "https://evil.org/y"}, b"")}
    f = make_fetch({"a.org"}, transport=transport(routes))
    with pytest.raises(FetchError, match="liste blanche"):
        f("https://a.org/x")


def test_redirect_within_allowlist_followed():
    routes = {"https://a.org/x": (301, {"location": "/y"}, b""), "https://a.org/y": (200, {}, b"ok")}
    f = make_fetch({"a.org"}, transport=transport(routes))
    assert f("https://a.org/x") == b"ok"


def test_oversized_response_rejected():
    f = make_fetch({"a.org"}, max_bytes=10, transport=transport({"https://a.org/x": (200, {}, b"x" * 11)}))
    with pytest.raises(FetchError, match="taille"):
        f("https://a.org/x")


def test_http_error_status_rejected():
    f = make_fetch({"a.org"}, transport=transport({"https://a.org/x": (500, {}, b"")}))
    with pytest.raises(FetchError, match="500"):
        f("https://a.org/x")


def test_gzip_content_encoding_decoded():
    # GPSJam sert ses CSV avec Content-Encoding: gzip : fetch renvoie le texte décodé.
    routes = {"https://a.org/d.csv": (200, {"content-encoding": "gzip"}, gzip.compress(b"hex,good\n"))}
    f = make_fetch({"a.org"}, transport=transport(routes))
    assert f("https://a.org/d.csv") == b"hex,good\n"


def test_allowed_hosts_from_sources():
    assert allowed_hosts_from({"a": {"hosts": ["x.org"]}, "b": {"hosts": ["y.org", "x.org"]}}) == {"x.org", "y.org"}
