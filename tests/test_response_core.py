"""Response object public API (WebOb naming) — protocol-independent construction."""
from webevel import Response


def test_status_variants():
    r = Response(body="x", status=201)
    assert r.status_code == 201
    assert r.status_int == 201
    assert r.status.startswith("201")


def test_default_status_is_200():
    r = Response(body="x")
    assert r.status_code == 200
    assert r.status == "200 OK"


def test_headerlist_and_headers():
    r = Response(body="x", content_type="text/plain", headers=[("X-A", "1")])
    lowered = [(k.lower(), v) for k, v in r.headerlist]
    assert ("content-type", "text/plain") in lowered
    assert ("x-a", "1") in lowered
    assert r.headers["x-a"] == "1"
    assert r.content_type == "text/plain"


def test_body_app_iter_text():
    r = Response(body="hello", content_type="text/plain")
    assert r.body == b"hello"
    assert b"".join(r.app_iter) == b"hello"
    assert r.text == "hello"


def test_body_accepts_bytes():
    r = Response(body=b"\x00\x01")
    assert r.body == b"\x00\x01"


def test_content_length_reflects_body():
    r = Response(body="hello")
    assert int(r.content_length) == 5


def test_json_body_roundtrip():
    r = Response(content_type="application/json")
    r.json_body = {"a": 1}
    assert r.json_body == {"a": 1}
    assert r.body == b'{"a": 1}'


def test_set_cookie_preserves_multiple():
    r = Response(body="x")
    r.set_cookie("a", "1")
    r.set_cookie("b", "2")
    cookies = [v for k, v in r.headerlist if k.lower() == "set-cookie"]
    assert len(cookies) == 2
    assert any("a=1" in c for c in cookies)
    assert any("b=2" in c for c in cookies)


def test_delete_cookie():
    r = Response(body="x")
    r.delete_cookie("a")
    cookies = [v for k, v in r.headerlist if k.lower() == "set-cookie"]
    assert len(cookies) == 1 and "a=" in cookies[0]


def test_location():
    r = Response(status=302)
    r.location = "/new-place"
    assert r.location == "/new-place"
    assert ("location", "/new-place") in [(k.lower(), v) for k, v in r.headerlist]


def test_etag_settable():
    r = Response(body="x")
    r.etag = '"abc123"'
    assert r.headers["etag"] == '"abc123"'


def test_status_set_as_full_string():
    r = Response(body="x")
    r.status = "404 Not Found"
    assert r.status_code == 404
    assert r.status == "404 Not Found"


def test_status_string_without_reason_gets_default():
    r = Response(body="x")
    r.status = "299"
    assert r.status_code == 299
    assert r.status == "299 Success"


def test_status_code_setter_updates_status():
    r = Response(body="x")
    r.status_code = 201
    assert r.status == "201 Created"


def test_invalid_status_raises_value_error():
    import pytest
    r = Response(body="x")
    with pytest.raises(ValueError):
        r.status = "ThisShouldFail"


def test_unknown_status_code_gets_generic_reason():
    r = Response(body="x", status=599)
    assert r.status_code == 599
    assert r.status.startswith("599")


def test_headerlist_setter_replaces_headers():
    r = Response(body="x", headers=[("X-Old", "1")])
    r.headerlist = [("X-A", "1"), ("Content-Type", "text/plain")]
    assert r.headers["x-a"] == "1"
    assert r.content_type == "text/plain"
    assert "x-old" not in r.headers


def test_headers_setter_replaces_all():
    r = Response(body="x", headers=[("X-A", "1")])
    r.headers = {"X-B": "2"}
    assert r.headers["x-b"] == "2"
    assert "x-a" not in r.headers


def test_md5_etag_is_deterministic():
    r1 = Response(body=b"same body")
    r2 = Response(body=b"same body")
    r3 = Response(body=b"different")
    r1.md5_etag()
    r2.md5_etag()
    r3.md5_etag()
    assert r1.etag
    assert r1.etag == r2.etag
    assert r1.etag != r3.etag


def test_app_iter_accepts_chunk_list():
    r = Response(app_iter=[b"a", b"b", b"c"], content_type="text/plain")
    assert b"".join(r.app_iter) == b"abc"
    assert r.body == b"abc"


def test_body_accepts_memoryview():
    r = Response(body=memoryview(b"xyz"))
    assert r.body == b"xyz"


def test_set_cookie_with_options():
    r = Response(body="x")
    r.set_cookie("sess", "abc", path="/", max_age=60, httponly=True,
                 secure=True, samesite="lax")
    cookie = [v for k, v in r.headerlist if k.lower() == "set-cookie"][0]
    assert "sess=abc" in cookie
    assert "Path=/" in cookie
    assert "Max-Age=60" in cookie
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=lax" in cookie


def test_default_content_type_is_set():
    r = Response(body="hello")
    assert r.content_type
    assert any(k.lower() == "content-type" for k, _ in r.headerlist)


def test_text_setter_encodes_body_with_charset():
    r = Response(content_type="text/plain; charset=utf-8")
    r.text = "héllo"
    assert r.body == "héllo".encode("utf-8")
    assert r.text == "héllo"
