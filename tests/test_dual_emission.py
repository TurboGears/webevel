"""Shared HTTP emission and the distinct WSGI and ASGI wire contracts."""
from collections import Counter

from conftest import assert_asgi_start, emit_response, http_test, logical_response, make_request
from webevel import Response


@http_test
async def test_emit_roundtrip(proto):
    async with make_request(proto, method="GET", path="/hello", query_string="a=1") as (_, wire):
        response = Response(body="hi", status=200, content_type="text/plain")
        status, headers, body = logical_response(proto, await emit_response(proto, response, wire))
        assert status == 200
        assert ("content-type", "text/plain; charset=UTF-8") in headers
        assert body == b"hi"


@http_test
async def test_echo_request_body_roundtrip(proto):
    async with make_request(proto, method="POST", body=b'{"x": 1}',
                            headers={"Content-Type": "application/json", "Content-Length": "8"}) as (req, wire):
        if proto == "wsgi":
            req.body_io.fill()
        else:
            await req.body_io.fill()
        assert req.json_body == {"x": 1}
        response = Response(body=req.body, content_type="application/json")
        status, _, body = logical_response(proto, await emit_response(proto, response, wire))
        assert status == 200
        assert body == b'{"x": 1}'


@http_test
async def test_status_and_custom_headers_emit(proto):
    response = Response(body="nope", status=418, headers=[("X-Tea", "yes")])
    status, headers, _ = logical_response(proto, await emit_response(proto, response))
    assert status == 418
    assert ("x-tea", "yes") in headers


@http_test
async def test_multiple_set_cookie_headers_survive_both_protocols(proto):
    response = Response(body="x")
    response.set_cookie("a", "1")
    response.set_cookie("b", "2")
    out = await emit_response(proto, response)
    if proto == "wsgi":
        [(_, headers)], _ = out
        cookies = [value.split(";", 1)[0] for name, value in headers if name.lower() == "set-cookie"]
        assert cookies == ["a=1", "b=2"]
    else:
        start = out[0]
        assert_asgi_start(start)
        cookies = [value.split(b";", 1)[0] for name, value in start["headers"] if name == b"set-cookie"]
        assert cookies == [b"a=1", b"b=2"]


@http_test
async def test_wsgi_and_asgi_share_logical_emission():
    def build():
        return Response(body='{"ok": true}', status=202, content_type="application/json",
                        headers=[("X-A", "1"), ("X-B", "2")])

    wsgi = await emit_response("wsgi", build())
    asgi = await emit_response("asgi", build())
    [(status, headers)], _ = wsgi
    assert status == "202 Accepted"
    assert [(k.lower(), v) for k, v in headers if k.lower() in {"x-a", "x-b"}] == [
        ("x-a", "1"), ("x-b", "2")]
    assert [(k, v) for k, v in asgi[0]["headers"] if k in {b"x-a", b"x-b"}] == [
        (b"x-a", b"1"), (b"x-b", b"2")]

    wsgi_code, wsgi_headers, wsgi_body = logical_response("wsgi", wsgi)
    asgi_code, asgi_headers, asgi_body = logical_response("asgi", asgi)
    assert wsgi_code == asgi_code == 202
    assert wsgi_body == asgi_body == b'{"ok": true}'
    # Header order is transport-specific; the shared comparison keeps multiplicity.
    assert Counter(wsgi_headers) == Counter(asgi_headers)


@http_test
async def test_content_length_header_emitted(proto):
    response = Response(body="hello", content_type="text/plain")
    _, headers, _ = logical_response(proto, await emit_response(proto, response))
    assert ("content-length", "5") in headers


@http_test
async def test_reason_phrase_is_wsgi_only(proto):
    out = await emit_response(proto, Response(body="x", status=418))
    if proto == "wsgi":
        [(status, _)], _ = out
        assert status == "418 I'm a teapot"
    else:
        start = out[0]
        assert_asgi_start(start)
        assert start["status"] == 418


@http_test
async def test_materialized_chunk_list_emits_all_bytes(proto):
    response = Response(content_type="text/plain")
    response.body_io.stream = [b"a", b"b", b"c"]
    status, _, body = logical_response(proto, await emit_response(proto, response))
    assert status == 200
    assert body == b"abc"
