"""HTTP exceptions are Responses (WebOb semantics): raise or return, both protocols."""
import pytest
from conftest import emit_response, make_request
from webevel import Response
from webevel import exc


def test_exception_is_a_response():
    e = exc.HTTPNotFound()
    assert isinstance(e, Response)
    assert e.status_code == 404
    assert e.status_int == 404


def test_exception_emits_on_both_protocols(proto):
    _, ctx = make_request(proto)
    out = emit_response(ctx, exc.HTTPNotFound())
    assert out["status_code"] == 404
    assert out["body"]  # an error body is present


def test_redirect_carries_location(proto):
    _, ctx = make_request(proto)
    resp = exc.HTTPFound(location="/new")
    assert resp.status_code == 302
    assert resp.location == "/new"
    out = emit_response(ctx, resp)
    assert out["status_code"] == 302
    assert ("location", "/new") in [(k.lower(), v) for k, v in out["headers"]]


def test_exception_can_be_raised_and_caught(proto):
    _, ctx = make_request(proto)
    with pytest.raises(exc.HTTPForbidden) as err:
        raise exc.HTTPForbidden()
    out = emit_response(ctx, err.value)
    assert out["status_code"] == 403


def test_common_status_exceptions_exist():
    for name, code in [("HTTPBadRequest", 400), ("HTTPUnauthorized", 401),
                       ("HTTPForbidden", 403), ("HTTPNotFound", 404),
                       ("HTTPMethodNotAllowed", 405),
                       ("HTTPInternalServerError", 500)]:
        e = getattr(exc, name)()
        assert e.status_code == code


def test_redirect_status_class_family():
    for name, code in [("HTTPMovedPermanently", 301), ("HTTPFound", 302),
                       ("HTTPSeeOther", 303), ("HTTPTemporaryRedirect", 307),
                       ("HTTPPermanentRedirect", 308)]:
        e = getattr(exc, name)(location="/x")
        assert e.status_code == code
        assert e.location == "/x"


def test_exception_with_custom_headers_and_detail(proto):
    _, ctx = make_request(proto)
    e = exc.HTTPNotFound(detail="gone fishing", headers={"X-Error": "yes"})
    out = emit_response(ctx, e)
    assert out["status_code"] == 404
    assert ("x-error", "yes") in [(k.lower(), v) for k, v in out["headers"]]
    assert b"gone fishing" in out["body"]


def test_non_standard_status_code():
    e = exc.HTTPException(status_code=499, detail="custom")
    assert e.status_code == 499
    assert b"custom" in e.body


def test_default_exception_body_mentions_reason():
    assert b"Not Found" in exc.HTTPNotFound().body
