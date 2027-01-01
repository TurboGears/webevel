"""HTTP exceptions are Responses: raise or return, on both protocols."""
import pytest
from conftest import assert_asgi_start, emit_response, http_test, logical_response
from webevel import Response, exc


def test_exception_is_a_response():
    e = exc.HTTPNotFound()
    assert isinstance(e, Response)
    assert e.status_code == 404
    assert e.status_int == 404


@http_test
async def test_exception_emits_on_both_protocols(proto):
    raw = await emit_response(proto, exc.HTTPNotFound())
    status, headers, body = logical_response(proto, raw)
    assert status == 404
    assert ("content-type", "text/plain; charset=UTF-8") in headers
    assert body == b"404 Not Found"


@http_test
async def test_redirect_carries_location(proto):
    response = exc.HTTPFound(location="/new")
    assert response.status_code == 302
    assert response.location == "/new"
    out = await emit_response(proto, response)
    if proto == "wsgi":
        [(status, headers)], _ = out
        assert status == "302 Found"
        assert ("location", "/new") in [(name.lower(), value) for name, value in headers]
    else:
        start = out[0]
        assert_asgi_start(start)
        assert start["status"] == 302
        assert (b"location", b"/new") in start["headers"]


@http_test
async def test_exception_can_be_raised_and_caught(proto):
    with pytest.raises(exc.HTTPException) as err:
        raise exc.HTTPForbidden()
    assert isinstance(err.value, exc.HTTPForbidden)
    status, _, _ = logical_response(proto, await emit_response(proto, err.value))
    assert status == 403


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


@http_test
async def test_exception_with_custom_headers_and_detail(proto):
    response = exc.HTTPNotFound(detail="gone fishing", headers={"X-Error": "yes"})
    status, headers, body = logical_response(proto, await emit_response(proto, response))
    assert status == 404
    assert ("x-error", "yes") in headers
    assert body == b"404 Not Found\ngone fishing"


def test_non_standard_status_code():
    e = exc.HTTPException(status_code=499, detail="custom")
    assert e.status_code == 499
    assert e.body == b"499 Unknown Client Error\ncustom"


def test_default_exception_body_is_status_line():
    assert exc.HTTPNotFound().body == b"404 Not Found"
