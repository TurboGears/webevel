"""Standalone HTTP exceptions and redirects on the WSGI and ASGI wires.

WebOb examples: Copyright (c) 2007 Ian Bicking and Contributors (MIT).
Full notice: reference/webob/LICENSE.txt.
"""

import pytest

from conftest import (asgi_http_scope, asgi_receive, assert_asgi_start, emit_response,
                      http_test, wsgi_environ)
from test_step11_emission import capture_wsgi_response
from webevel import Response, exc


# REQUIREMENTS.md#webevel-exc-001 is the oracle, not the installed reference.
STATUS_NAMES = {
    300: "HTTPMultipleChoices",
    301: "HTTPMovedPermanently",
    302: "HTTPFound",
    303: "HTTPSeeOther",
    304: "HTTPNotModified",
    305: "HTTPUseProxy",
    307: "HTTPTemporaryRedirect",
    308: "HTTPPermanentRedirect",
    400: "HTTPBadRequest",
    401: "HTTPUnauthorized",
    402: "HTTPPaymentRequired",
    403: "HTTPForbidden",
    404: "HTTPNotFound",
    405: "HTTPMethodNotAllowed",
    406: "HTTPNotAcceptable",
    407: "HTTPProxyAuthenticationRequired",
    408: "HTTPRequestTimeout",
    409: "HTTPConflict",
    410: "HTTPGone",
    411: "HTTPLengthRequired",
    412: "HTTPPreconditionFailed",
    413: "HTTPRequestEntityTooLarge",
    414: "HTTPRequestURITooLong",
    415: "HTTPUnsupportedMediaType",
    416: "HTTPRequestRangeNotSatisfiable",
    417: "HTTPExpectationFailed",
    422: "HTTPUnprocessableEntity",
    423: "HTTPLocked",
    424: "HTTPFailedDependency",
    428: "HTTPPreconditionRequired",
    429: "HTTPTooManyRequests",
    431: "HTTPRequestHeaderFieldsTooLarge",
    451: "HTTPUnavailableForLegalReasons",
    500: "HTTPInternalServerError",
    501: "HTTPNotImplemented",
    502: "HTTPBadGateway",
    503: "HTTPServiceUnavailable",
    504: "HTTPGatewayTimeout",
    505: "HTTPVersionNotSupported",
    507: "HTTPInsufficientStorage",
    511: "HTTPNetworkAuthenticationRequired",
}
REDIRECT_STATUSES = {
    301: "301 Moved Permanently",
    302: "302 Found",
    303: "303 See Other",
    305: "305 Use Proxy",
    307: "307 Temporary Redirect",
    308: "308 Permanent Redirect",
}


def test_exact_exception_status_map():
    assert {code: cls.__name__ for code, cls in exc.status_map.items()} == STATUS_NAMES
    # WEBEVEL-EXC-001: WebOb exports named successful exceptions; webevel does not.
    for name in ("HTTPOk", "HTTPCreated", "HTTPAccepted", "HTTPNonAuthoritativeInformation",
                 "HTTPNoContent", "HTTPResetContent", "HTTPPartialContent"):
        assert not hasattr(exc, name), name


@pytest.mark.parametrize("code", STATUS_NAMES)
def test_mapped_exception_is_a_response(code):
    cls = getattr(exc, STATUS_NAMES[code])
    assert exc.status_map[code] is cls
    error = cls(location="/target") if code in REDIRECT_STATUSES else cls()
    assert isinstance(error, Response)
    assert isinstance(error, exc.HTTPException)
    assert error.status_int == error.status_code == code


def test_shared_webob_status_map_is_deterministic(pytestconfig):
    """WebOb tests/test_exc.py::test_status_map_is_deterministic (common rows)."""
    exceptions = exc
    if pytestconfig.getoption("--upstream"):
        from webob import exc as exceptions

    for code, name in STATUS_NAMES.items():
        if code != 507:  # Present in the reference release, but not in the source test.
            assert exceptions.status_map[code] == getattr(exceptions, name)


def test_shared_webob_WSGIHTTPException___str__(pytestconfig):
    """WebOb tests/test_exc.py::test_WSGIHTTPException___str__ (public named class)."""
    cls = exc.HTTPNotFound
    if pytestconfig.getoption("--upstream"):
        from webob.exc import HTTPNotFound as cls

    assert str(cls(detail="Detail")) == "Detail"
    assert str(cls()) == "The resource could not be found."
    assert str(cls(detail="")) == "The resource could not be found."


def test_shared_webob_WSGIHTTPException_headers(pytestconfig):
    """WebOb tests/test_exc.py::test_WSGIHTTPException_headers (ordered values)."""
    cls = exc.HTTPInternalServerError
    if pytestconfig.getoption("--upstream"):
        from webob.exc import WSGIHTTPException as cls

    error = cls(headers=[("Set-Cookie", "a=1"), ("Set-Cookie", "a=2")])
    assert error.headers.getall("set-cookie") == ["a=1", "a=2"]


def test_shared_webob_WSGIHTTPException_call_w_body(pytestconfig):
    """WebOb tests/test_exc.py::test_WSGIHTTPException_call_w_body (PUT)."""
    if pytestconfig.getoption("--upstream"):
        from webob.exc import WSGIHTTPException

        error = WSGIHTTPException()
    else:
        error = exc.HTTPInternalServerError()
    error.body = b"test"
    _, chunks = capture_wsgi_response(error, wsgi_environ(method="PUT"))
    assert b"".join(chunks) == b"test"


@pytest.mark.parametrize("raised", [False, True], ids=["returned", "raised"])
@http_test
async def test_named_exception_returned_or_caught_then_emitted(proto, raised):
    error = exc.HTTPMethodNotAllowed(headers={"Allow": "GET"})

    def reject_post():
        if raised:
            raise error
        return error

    if raised:
        with pytest.raises(exc.HTTPException) as caught:
            reject_post()
        response = caught.value
    else:
        response = reject_post()
    assert response is error
    assert isinstance(response, Response)
    await _assert_wire(proto, response, "405 Method Not Allowed", method="POST",
                       headers={"allow": ("GET",)}, body=b"405 Method Not Allowed")


@pytest.mark.parametrize("kwargs, body, diagnostic", [
    pytest.param({"detail": "custom"}, b"499 Unknown Client Error\ncustom", "custom", id="with-detail"),
    pytest.param({}, b"499 Unknown Client Error", "499 Unknown Client Error", id="without-detail"),
])
@http_test
async def test_unlisted_499_exception(proto, kwargs, body, diagnostic):
    # WEBEVEL-EXC-001/002: generic 499 is itself a response with a status-based body.
    error = exc.HTTPException(status_code=499, **kwargs)
    assert type(error) is exc.HTTPException
    assert isinstance(error, Response)
    assert error.status_int == error.status_code == 499
    assert str(error) == diagnostic
    await _assert_wire(proto, error, "499 Unknown Client Error", body=body)


@pytest.mark.parametrize("accept", ["application/json", "text/html", "text/plain"])
@pytest.mark.parametrize("detail, body, diagnostic", [
    pytest.param("gone", b"404 Not Found\ngone", "gone", id="with-detail"),
    pytest.param("", b"404 Not Found", "The resource could not be found.", id="empty-detail"),
])
@http_test
async def test_default_error_ignores_wire_accept(proto, accept, detail, body, diagnostic):
    # WEBEVEL-EXC-001/002: neither WebOb's explanation nor negotiated rendering is the wire body.
    comment = "internal-diagnostic"
    error = exc.HTTPNotFound(detail=detail, comment=comment, headers=[
        ("X-Error", "missing"), ("Set-Cookie", "a=1"), ("Set-Cookie", "a=2"),
    ])
    assert error.detail == detail
    assert error.comment == comment
    assert str(error) == diagnostic
    await _assert_wire(proto, error, "404 Not Found", body=body, accept=accept, omit=comment, headers={
        "content-type": ("text/plain; charset=UTF-8",), "x-error": ("missing",),
        "set-cookie": ("a=1", "a=2"),
    })


@pytest.mark.parametrize("representation, body, media_type", [
    pytest.param({"body": b""}, b"", None, id="empty-body"),
    pytest.param({"json_body": {"error": "gone"}}, b'{"error": "gone"}', "application/json", id="json"),
    pytest.param({"json_body": None}, b"null", "application/json", id="json-null"),
])
@http_test
async def test_explicit_error_representation_replaces_default(proto, representation, body, media_type):
    # WEBEVEL-EXC-002: an explicit representation takes precedence over default rendering.
    error = exc.HTTPNotFound(detail="not the response body", **representation)
    assert error.body == body
    headers = {"content-length": (str(len(body)),)}
    if media_type is not None:
        assert error.content_type == media_type
        headers["content-type"] = (media_type,)
    await _assert_wire(proto, error, "404 Not Found", body=body, accept="text/html", headers=headers)


@pytest.mark.parametrize("representation", [{}, {"body": b"not sent"}], ids=["default", "explicit-body"])
@http_test
async def test_not_modified_has_no_wire_body_length_or_location(proto, representation):
    # WEBEVEL-EXC-002, WEBEVEL-RESP-003 and WEBEVEL-REDIRECT-001: a 304 is not a redirect.
    response = exc.HTTPNotModified(**representation)
    assert response.location is None
    if not representation:
        assert response.body == b""
    await _assert_wire(proto, response, "304 Not Modified", body=b"", headers={
        "content-length": (), "location": (),
    })


@pytest.mark.parametrize("code", REDIRECT_STATUSES)
@pytest.mark.parametrize("keyword, target", [
    pytest.param(False, "next%2Fpage?item=1#part", id="positional-relative"),
    pytest.param(True, "https://example.net/next%2Fpage?item=1#part", id="keyword-absolute"),
])
@http_test
async def test_named_redirect_preserves_exact_target(proto, code, keyword, target):
    # WEBEVEL-REDIRECT-001: no WebOb-style absolutization or automatic rewriting.
    cls = getattr(exc, STATUS_NAMES[code])
    response = cls(location=target) if keyword else cls(target)
    assert response.location == target
    await _assert_wire(proto, response, REDIRECT_STATUSES[code], path="/old", headers={"location": (target,)})


@pytest.mark.parametrize("code", REDIRECT_STATUSES)
@pytest.mark.parametrize("args, kwargs", [
    pytest.param((), {}, id="missing"),
    pytest.param(("",), {}, id="empty-positional"),
    pytest.param((), {"location": ""}, id="empty-keyword"),
])
def test_named_redirect_requires_nonempty_target(code, args, kwargs):
    with pytest.raises(ValueError):
        getattr(exc, STATUS_NAMES[code])(*args, **kwargs)


@pytest.mark.parametrize("code", REDIRECT_STATUSES)
def test_named_redirect_does_not_accept_add_slash(code):
    with pytest.raises(TypeError):
        getattr(exc, STATUS_NAMES[code])("/target", add_slash=True)


@http_test
async def test_plain_302_can_assign_location_later(proto):
    response = Response(status=302)
    assert response.location is None
    response.location = "/later%2Fpage?item=1#part"
    await _assert_wire(proto, response, "302 Found", body=b"", headers={"location": ("/later%2Fpage?item=1#part",)})


async def _assert_wire(proto, response, status_line, *, body=None, headers=None,
                       accept=None, method="GET", path="/", omit=None):
    request_headers = None if accept is None else {"Accept": accept}
    if proto == "wsgi":
        wire = wsgi_environ(method=method, path=path, headers=request_headers)
        [(status, fields)], chunks = capture_wsgi_response(response, wire)
        assert status == status_line
        for name, values in (headers or {}).items():
            assert tuple(v for k, v in fields if k.lower() == name) == values
    else:
        scope = asgi_http_scope(method=method, path=path, headers=request_headers)
        start, *events = await emit_response(proto, response, (scope, asgi_receive([b""])))
        assert_asgi_start(start)
        assert start["status"] == int(status_line.split()[0])
        fields = start["headers"]
        for name, values in (headers or {}).items():
            assert tuple(v for k, v in fields if k == name.encode("ascii")) == tuple(
                v.encode("ascii") for v in values
            )
        assert events
        assert all(event["type"] == "http.response.body" for event in events)
        assert all(event.get("more_body") is True for event in events[:-1])
        assert events[-1].get("more_body", False) is False
        chunks = [event.get("body", b"") for event in events]
    if omit is not None:
        marker = omit if proto == "wsgi" else omit.encode("ascii")
        assert all(marker not in name.lower() and marker not in value for name, value in fields), fields
    assert all(isinstance(chunk, bytes) for chunk in chunks)
    if body is not None:
        assert b"".join(chunks) == body
