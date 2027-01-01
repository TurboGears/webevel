"""Pinned public request parameter examples; see step09-params.md for source nodes.

WebOb examples: Copyright (c) 2007 Ian Bicking and Contributors (MIT).
Starlette examples: Copyright © 2018 Encode OSS Ltd (BSD 3-Clause).
Full notices: reference/webob/LICENSE.txt and reference/starlette/LICENSE.md.
"""

import math

import pytest

from conftest import http_test, make_request, starlette_request, webob_request
from test_request_body_params import _body_reads, form_acquisition
from webevel import exc


FORM = "application/x-www-form-urlencoded"
FORM_BODY = b"var1=value1&var2=value2&rep=1&rep=2"
FORM_PAIRS = [("var1", "value1"), ("var2", "value2"), ("rep", "1"), ("rep", "2")]
CHECK_QUERY = "check=a&check=b&name=Bob"
CHECK_PAIRS = [("check", "a"), ("check", "b"), ("name", "Bob")]
LITERAL_ESCAPES = "name%=100%&n%ZZ=%ZZ&v%2=%2"
LITERAL_PAIRS = [("name%", "100%"), ("n%ZZ", "%ZZ"), ("v%2", "%2")]


@pytest.mark.parametrize("reference, path, query, expected", [
    pytest.param("webob", "/", "", [], id="empty"),
    pytest.param("webob", "/", "name=george", [("name", "george")], id="george"),
    pytest.param("webob", "/", "%E1%80%80=x", [("က", "x")], id="unicode-key"),
    pytest.param("webob", "/test", CHECK_QUERY, CHECK_PAIRS, id="repeats"),
    pytest.param("starlette", "/", "a=123&b=456", [("a", "123"), ("b", "456")], id="starlette-pairs"),
    pytest.param("starlette", "/", LITERAL_ESCAPES, LITERAL_PAIRS, id="literal-escapes"),
])
@http_test
async def test_shared_query_pairs(proto, pytestconfig, reference, path, query, expected):
    upstream = pytestconfig.getoption("--upstream")
    async with _request(proto, upstream, reference, path=path, query_string=query) as (req, _):
        if upstream and reference == "starlette":
            pairs = req.query_params.multi_items()
        else:
            pairs = list(req.GET.items())
        assert pairs == expected
        if query == CHECK_QUERY:
            assert req.GET["check"] == "b"
            assert list(req.POST.items()) == []
        if not query:
            assert list(req.POST.items()) == []


@http_test
async def test_shared_query_reflects_query_string(proto, pytestconfig):
    async with _request(proto, pytestconfig.getoption("--upstream"), "webob", query_string="foo=123") as (req, _):
        assert dict(req.GET) == {"foo": "123"}
        req.query_string = "foo=456"
        assert dict(req.GET) == {"foo": "456"}
        req.query_string = ""
        assert dict(req.GET) == {}


@http_test
async def test_shared_query_assignment_and_deletion(proto, pytestconfig):
    async with _request(proto, pytestconfig.getoption("--upstream"), "webob") as (req, _):
        assert req.query_string == ""
        req.GET["foo"] = "123"
        assert req.query_string == "foo=123"
        del req.GET["foo"]
        assert req.query_string == ""


@pytest.mark.parametrize("reference, method, content_type, body, expected", [
    pytest.param("webob", "POST", None, FORM_BODY, FORM_PAIRS, id="post-absent"),
    *(pytest.param("webob", method, None, b"input", [], id=f"{method.lower()}-absent")
      for method in ("PUT", "PATCH", "DELETE")),
    *(pytest.param("webob", method, "text/plain", b"input", [], id=f"{method.lower()}-plain")
      for method in ("POST", "PUT", "PATCH", "DELETE")),
    *(pytest.param("webob", method, FORM, FORM_BODY, FORM_PAIRS, id=f"{method.lower()}-form")
      for method in ("POST", "PUT", "PATCH", "DELETE")),
    pytest.param("webob", "PROPFIND", FORM, FORM_BODY, FORM_PAIRS, id="propfind-form"),
    pytest.param("starlette", "POST", FORM, b"abc=123+%40", [("abc", "123 @")], id="starlette-form"),
    pytest.param("webob", "POST", FORM, LITERAL_ESCAPES.encode(), LITERAL_PAIRS, id="literal-escapes"),
])
@http_test
async def test_shared_urlencoded_submission(proto, pytestconfig, reference, method, content_type, body, expected):
    upstream = pytestconfig.getoption("--upstream")
    headers = {"Content-Length": str(len(body))} if expected else {}
    if content_type is not None:
        headers["Content-Type"] = content_type
    for fill_only in ((True,) if upstream and reference == "webob" else (True, False)):
        async with _submission(proto, upstream, reference, fill_only, method=method, body=body,
                               headers=headers, form=expected) as (req, _):
            if upstream and reference == "starlette":
                if fill_only:
                    pairs = (await req.form()).multi_items()
                else:
                    async with req.form() as form:
                        pairs = form.multi_items()
            else:
                pairs = list(req.POST.items())
            assert pairs == expected


@pytest.mark.parametrize("method", ["PUT", "PATCH"])
@http_test
async def test_shared_urlencoded_with_query(proto, pytestconfig, method):
    upstream = pytestconfig.getoption("--upstream")
    for fill_only in ((True,) if upstream else (True, False)):
        async with _submission(proto, upstream, "webob", fill_only, method=method, path="/test",
                               query_string=CHECK_QUERY, body=FORM_BODY,
                               headers={"Content-Type": FORM, "Content-Length": str(len(FORM_BODY))},
                               query=CHECK_PAIRS, form=FORM_PAIRS) as (req, _):
            assert list(req.GET.items()) == CHECK_PAIRS
            assert list(req.POST.items()) == FORM_PAIRS
            if method == "PUT":
                req.charset = "utf8"
                assert list(req.GET.items()) == CHECK_PAIRS


@pytest.mark.parametrize("path, query, body, get_pairs, form_pairs, key, value", [
    pytest.param("/", "a=1&b=2", b"b=3", [("a", "1"), ("b", "2")], [("b", "3")], "b", "2", id="params"),
    pytest.param("/test", CHECK_QUERY, b"name=Joe&email=joe@example.com", CHECK_PAIRS,
                 [("name", "Joe"), ("email", "joe@example.com")], "name", "Bob", id="query-and-post"),
])
@http_test
async def test_shared_combined_query_and_form(proto, pytestconfig, path, query, body,
                                              get_pairs, form_pairs, key, value):
    upstream = pytestconfig.getoption("--upstream")
    for fill_only in ((True,) if upstream else (True, False)):
        async with _submission(proto, upstream, "webob", fill_only, method="POST", path=path,
                               query_string=query, body=body, headers={"Content-Length": str(len(body))},
                               query=get_pairs, form=form_pairs) as (req, _):
            assert list(req.GET.items()) == get_pairs
            assert list(req.POST.items()) == form_pairs
            assert list(req.params.items()) == get_pairs + form_pairs
            assert req.params[key] == value


@http_test
async def test_shared_charset_on_non_form(proto, pytestconfig):
    async with _request(proto, pytestconfig.getoption("--upstream"), "webob", method="POST", query_string="a=b",
                        headers={"Content-Type": "text/html;charset=ascii"}) as (req, _):
        assert req.charset == "ascii"
        assert dict(req.GET) == {"a": "b"}
        assert dict(req.POST) == {}
        req.charset = "ascii"


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
@http_test
async def test_shared_missing_media_preserves_json_bytes(proto, pytestconfig, method):
    upstream = pytestconfig.getoption("--upstream")
    body = b'{"password": "last centurion", "email": "rory@wiggy.net"}'
    async with _request(proto, upstream, "webob", method=method, body=body,
                        headers={"Content-Length": str(len(body))}) as (req, _):
        if not upstream:
            await _fill(proto, req)
        assert req.body == body
        _ = req.POST
        assert req.body == body


@pytest.mark.parametrize("reference, method, content_type, body, expected", [
    pytest.param("webob", "GET", None, b'{"a":1}', {"a": 1}, id="object"),
    pytest.param("webob", "GET", None, b'[{"a":1}, {"b":2}]', [{"a": 1}, {"b": 2}], id="array"),
    pytest.param("webob", "GET", None, b'{"a":"1"}', {"a": "1"}, id="string-field"),
    pytest.param("starlette", "POST", "application/json", b'{"a":"123"}', {"a": "123"}, id="starlette-object"),
])
@http_test
async def test_shared_json_decode(proto, pytestconfig, reference, method, content_type, body, expected):
    upstream = pytestconfig.getoption("--upstream")
    headers = {"Content-Length": str(len(body))}
    if content_type is not None:
        headers["Content-Type"] = content_type
    async with _request(proto, upstream, reference, method=method, body=body, headers=headers) as (req, _):
        if upstream and reference == "starlette":
            decoded = await req.json()
        else:
            if not upstream:
                await _fill(proto, req)
            decoded = req.json_body
        assert decoded == expected


@http_test
async def test_shared_parameter_decoding_preserves_utf8_and_blank_fields(proto, pytestconfig):
    upstream = pytestconfig.getoption("--upstream")
    reference = "webob" if proto == "wsgi" else "starlette"
    encoded = "name=caf%C3%A9+au+lait&flag&empty=&=x&caf%C3%A9=v%2B1"
    expected = [("name", "café au lait"), ("flag", ""), ("empty", ""), ("", "x"), ("café", "v+1")]
    headers = {"Content-Type": f"{FORM}; charset=UTF-8", "Content-Length": str(len(encoded))}
    async with _request(proto, upstream, reference, method="POST", query_string=encoded,
                        body=encoded.encode(), headers=headers) as (req, wire):
        starlette = upstream and reference == "starlette"
        query_pairs = req.query_params.multi_items() if starlette else list(req.GET.items())
        assert query_pairs == expected
        if not upstream:
            assert _body_reads(proto, wire) == 0
            await _fill(proto, req)
            reads = _body_reads(proto, wire)
        if starlette:
            async with req.form() as form:
                form_pairs = form.multi_items()
        else:
            form_pairs = list(req.POST.items())
        assert form_pairs == expected
        if not upstream:
            assert _body_reads(proto, wire) == reads


@pytest.mark.parametrize("body, expected", [
    (b"null", None), (b'"caf\\u00e9"', "café"), (b"false", False), (b"9", 9), (b"-1.25", -1.25),
    (b"NaN", math.nan), (b"Infinity", math.inf), (b"-Infinity", -math.inf),
], ids=["null", "string", "false", "integer", "float", "nan", "infinity", "negative-infinity"])
@http_test
async def test_shared_json_scalars_are_explicit_even_with_non_json_media_type(proto, pytestconfig, body, expected):
    upstream = pytestconfig.getoption("--upstream")
    reference = "webob" if proto == "wsgi" else "starlette"
    headers = {"Content-Type": "text/plain", "Content-Length": str(len(body))}
    async with _request(proto, upstream, reference, method="POST", query_string="page=2",
                        body=body, headers=headers) as (req, wire):
        if not upstream:
            with pytest.raises(exc.BodyNotBufferedError):
                _ = req.json_body
            assert _body_reads(proto, wire) == 0
            await _fill(proto, req)
            reads = _body_reads(proto, wire)
        decoded = await req.json() if upstream and reference == "starlette" else req.json_body
        assert type(decoded) is type(expected)
        if body == b"NaN":
            assert math.isnan(decoded)
        else:
            assert decoded == expected
        if not upstream:
            assert list(req.POST.items()) == []
            assert list(req.params.items()) == [("page", "2")]
            assert not hasattr(req, "is_json")
            assert _body_reads(proto, wire) == reads


def _submission(proto, upstream, reference, fill_only, *, form, query=(), **kwargs):
    if upstream:
        return _request(proto, upstream, reference, **kwargs)
    return form_acquisition(proto, fill_only, form=form, query=query, **kwargs)


def _request(proto, upstream, reference, **kwargs):
    if not upstream:
        return make_request(proto, **kwargs)
    return (webob_request if reference == "webob" else starlette_request)(**kwargs)


async def _fill(proto, req):
    if proto == "wsgi":
        req.body_io.fill()
    else:
        await req.body_io.fill()
