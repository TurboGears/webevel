"""Requirement 3: every request-consume / response-send test runs on BOTH the
sync (WSGI) and async (ASGI) APIs, and both emissions must be equivalent."""
from conftest import emit_response, make_request
from webevel import Response


def test_emit_roundtrip(proto):
    req, ctx = make_request(proto, method="GET", path="/hello", query_string="a=1")
    resp = Response(body="hi", status=200, content_type="text/plain")
    out = emit_response(ctx, resp)
    assert out["status_code"] == 200
    headers = [(k.lower(), v) for k, v in out["headers"]]
    assert ("content-type", "text/plain") in headers
    assert out["body"] == b"hi"


def test_echo_request_body_roundtrip(proto):
    req, ctx = make_request(proto, method="POST", body=b'{"x": 1}',
                            headers={"Content-Type": "application/json"})
    assert req.json_body == {"x": 1}
    resp = Response(body=req.body, content_type="application/json")
    out = emit_response(ctx, resp)
    assert out["body"] == b'{"x": 1}'
    assert out["status_code"] == 200


def test_status_and_custom_headers_emit(proto):
    _, ctx = make_request(proto)
    resp = Response(body="nope", status=418, headers=[("X-Tea", "yes")])
    out = emit_response(ctx, resp)
    assert out["status_code"] == 418
    assert ("x-tea", "yes") in [(k.lower(), v) for k, v in out["headers"]]


def test_multiple_set_cookie_headers_survive_both_protocols(proto):
    _, ctx = make_request(proto)
    resp = Response(body="x")
    resp.set_cookie("a", "1")
    resp.set_cookie("b", "2")
    out = emit_response(ctx, resp)
    cookies = [v for k, v in out["headers"] if k.lower() == "set-cookie"]
    assert len(cookies) == 2


def test_wsgi_and_asgi_emission_are_equivalent():
    """The same logical response emitted through WSGI and ASGI must normalize
    to the same status, headers and body."""
    def build():
        return Response(body='{"ok": true}', status=202,
                        content_type="application/json",
                        headers=[("X-A", "1"), ("X-B", "2")])

    _, ctx_wsgi = make_request("wsgi")
    _, ctx_asgi = make_request("asgi")
    out_wsgi = emit_response(ctx_wsgi, build())
    out_asgi = emit_response(ctx_asgi, build())
    assert out_wsgi == out_asgi


def test_content_length_header_emitted(proto):
    _, ctx = make_request(proto)
    out = emit_response(ctx, Response(body="hello", content_type="text/plain"))
    headers = [(k.lower(), v) for k, v in out["headers"]]
    assert ("content-length", "5") in headers


def test_reason_phrase_emitted_on_the_wire(proto):
    _, ctx = make_request(proto)
    out = emit_response(ctx, Response(body="x", status=418))
    assert out["status_code"] == 418
    assert "teapot" in out["reason"].lower()


def test_chunked_app_iter_emits_all_chunks(proto):
    _, ctx = make_request(proto)
    resp = Response(app_iter=[b"a", b"b", b"c"], content_type="text/plain")
    out = emit_response(ctx, resp)
    assert out["body"] == b"abc"
    assert out["status_code"] == 200
