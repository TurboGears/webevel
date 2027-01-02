"""Explicit request acquisition and synthetic requests on both transports."""
from contextlib import asynccontextmanager

import pytest

from conftest import (asgi_http_scope, asgi_receive, assert_asgi_start, capture_asgi,
                      capture_wsgi, construct_asgi_request, http_test, make_request, wsgi_environ)
from webevel import Request, exc


FORM = "application/x-www-form-urlencoded"


@http_test
async def test_body_bytes(proto):
    body = b'{"x": 1}'
    async with make_request(proto, method="POST", body=body,
                            headers={"Content-Type": "application/json", "Content-Length": "8"}) as (req, _):
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.body
        if proto == "wsgi":
            assert req.body_io.fill() is None
        else:
            assert await req.body_io.fill() is None
        assert req.body == body


@http_test
async def test_body_io_file_is_file_like(proto):
    async with make_request(proto, method="POST", body=b"hello",
                            headers={"Content-Type": "text/plain", "Content-Length": "5"}) as (req, _):
        if proto == "asgi":
            with pytest.raises(exc.BodyNotBufferedError):
                _ = req.body_io.file
            await req.body_io.fill()
        file = req.body_io.file
        assert file.read(2) == b"he"
        assert file.read() == b"llo"


@http_test
async def test_text_decodes_with_charset(proto):
    async with make_request(proto, method="POST", body="héllo".encode("iso-8859-1"),
                            headers={"Content-Type": "text/plain; charset=iso-8859-1",
                                     "Content-Length": "5"}) as (req, _):
        await _fill(proto, req)
        assert req.text == "héllo"


@http_test
async def test_text_redecodes_with_current_charset_or_raises_bad_request(proto):
    body = b"caf\xe9"
    async with make_request(proto, method="POST", body=body,
                            headers={"Content-Type": "text/plain", "Content-Length": str(len(body))}) as (req, wire):
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.text
        assert _body_reads(proto, wire) == 0
        await _fill(proto, req)
        reads = _body_reads(proto, wire)
        with pytest.raises(exc.HTTPBadRequest):
            _ = req.text
        req.charset = "iso-8859-1"
        assert req.text == "café"
        for parameter in ("charset=not-a-codec", "charset*=utf-8''iso-8859-1"):
            req.headers["Content-Type"] = f"text/plain; {parameter}"
            with pytest.raises(exc.HTTPBadRequest):
                _ = req.text
        assert _body_reads(proto, wire) == reads


@http_test
async def test_json_body(proto):
    async with make_request(proto, method="POST", body=b'{"x": 1}',
                            headers={"Content-Type": "application/json", "Content-Length": "8"}) as (req, wire):
        await _fill(proto, req)
        assert req.json_body == {"x": 1}
        reads = _body_reads(proto, wire)
        if proto == "wsgi":
            assert req.body_io.drop() is None
        else:
            assert await req.body_io.drop() is None
        with pytest.raises(exc.BodyConsumedError):
            _ = req.json_body
        assert _body_reads(proto, wire) == reads


@http_test
async def test_get_params_multi(proto):
    async with make_request(proto, path="/", query_string="a=1&a=2&b=3") as (req, _):
        assert req.GET["a"] == "2"
        assert req.GET.getall("a") == ["1", "2"]
        assert req.GET["b"] == "3"


@http_test
async def test_post_urlencoded_form(proto):
    for fill_only in (True, False):
        async with form_acquisition(proto, fill_only, method="POST", body=b"x=1&y=two",
                                    headers={"Content-Type": FORM, "Content-Length": "9"},
                                    form=[("x", "1"), ("y", "two")]) as (req, _):
            assert req.POST["x"] == "1"
            assert req.POST["y"] == "two"


@http_test
async def test_empty_urlencoded_form_requires_acquisition(proto):
    async with make_request(proto, method="POST", query_string="page=2",
                            headers={"Content-Type": FORM, "Content-Length": "0"}) as (req, wire):
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.POST
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.params["page"]
        assert _body_reads(proto, wire) == 0

        for _ in range(2):
            assert await _read_params(proto, req) is None
            assert req.body == b""
            assert list(req.POST.items()) == []
            assert list(req.params.items()) == [("page", "2")]
            assert _body_reads(proto, wire) == (0 if proto == "wsgi" else 1)


@http_test
async def test_params_merges_get_and_post(proto):
    body = b"b=2&x=p1&x=p2"
    async with make_request(proto, method="POST", path="/", query_string="a=1&x=q1&x=q2",
                            body=body, headers={"Content-Type": FORM,
                                                "Content-Length": str(len(body))}) as (req, wire):
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.params["a"]
        assert (wire["wsgi.input"].reads if proto == "wsgi" else wire[1].calls) == 0
        await _fill(proto, req)
        assert req.params["a"] == "1"
        assert req.params["b"] == "2"
        assert req.GET["x"] == "q2"
        assert req.POST["x"] == "p2"
        assert req.params["x"] == req.params.get("x") == "q2"
        assert req.params.getall("x") == ["q1", "q2", "p1", "p2"]
        assert list(req.params.items()) == [
            ("a", "1"), ("x", "q1"), ("x", "q2"), ("b", "2"), ("x", "p1"), ("x", "p2"),
        ]
        reads = _body_reads(proto, wire)

        req.GET["x"] = ""
        assert req.GET.getall("x") == [""]
        assert req.params["x"] == req.params.get("x") == ""
        assert req.params.getall("x") == ["", "p1", "p2"]
        assert req.query_string == "a=1&x="
        assert req.path_qs == "/?a=1&x="
        assert req.url == "http://localhost/?a=1&x="

        req.GET.add("x", "café au lait")
        assert req.params["x"] == "café au lait"
        assert req.params.getall("x") == ["", "café au lait", "p1", "p2"]
        assert req.query_string == "a=1&x=&x=caf%C3%A9+au+lait"
        assert req.path_qs == "/?a=1&x=&x=caf%C3%A9+au+lait"
        assert req.url == "http://localhost/?a=1&x=&x=caf%C3%A9+au+lait"

        del req.GET["x"]
        assert "x" not in req.GET
        assert req.params["x"] == req.params.get("x") == "p2"
        assert req.params.getall("x") == ["p1", "p2"]
        assert req.query_string == "a=1"
        assert req.path_qs == "/?a=1"
        assert req.url == "http://localhost/?a=1"
        assert _body_reads(proto, wire) == reads


@http_test
async def test_live_stream_is_single_use(proto):
    body_chunks = [b"chunked", b"-", b"body"]
    async with make_request(proto, method="POST", body_chunks=body_chunks,
                            headers={"Content-Type": "text/plain", "Content-Length": "12"}) as (req, wire):
        if proto == "wsgi":
            chunks = list(req.body_io.stream)
            with pytest.raises(exc.BodyConsumedError):
                req.body_io.fill()
        else:
            _, receive = wire
            assert receive.calls == 0
            stream = aiter(req.body_io.stream)
            first = await anext(stream)
            assert first
            # Allow coalesced chunks, but require bytes before the final receive.
            assert 0 < receive.calls < len(body_chunks)
            chunks = [first] + [chunk async for chunk in stream]
            with pytest.raises(exc.BodyConsumedError):
                await req.body_io.fill()
        assert b"".join(chunks) == b"chunked-body"
        with pytest.raises(exc.BodyConsumedError):
            _ = req.body


@http_test
async def test_post_not_parsed_for_get_method(proto):
    for fill_only in (True, False):
        async with form_acquisition(proto, fill_only, method="GET", body=b"x=1",
                                    headers={"Content-Type": FORM, "Content-Length": "3"}, form=[]) as (req, _):
            assert req.POST.getall("x") == []


@http_test
async def test_post_falls_back_to_urlencoded_without_content_type(proto):
    for fill_only in (True, False):
        async with form_acquisition(proto, fill_only, method="POST", body=b"x=1",
                                    headers={"Content-Length": "3"}, form=[("x", "1")]) as (req, _):
            assert req.content_type == ""
            assert req.POST.getall("x") == ["1"]


@http_test
async def test_json_body_array(proto):
    async with make_request(proto, method="POST", body=b"[1, 2, 3]",
                            headers={"Content-Type": "application/json", "Content-Length": "9"}) as (req, _):
        await _fill(proto, req)
        assert req.json_body == [1, 2, 3]


@http_test
async def test_filled_body_can_replay_stream(proto):
    async with make_request(proto, method="POST", body=b"abc",
                            headers={"Content-Type": "text/plain", "Content-Length": "3"}) as (req, wire):
        await _fill(proto, req)
        reads = _body_reads(proto, wire)
        cursor = req.body_io.file
        assert cursor.read(1) == b"a"
        for _ in range(2):
            if proto == "wsgi":
                assert b"".join(req.body_io.stream) == b"abc"
            else:
                assert b"".join([chunk async for chunk in req.body_io.stream]) == b"abc"
        assert cursor.read() == b"bc"
        assert req.body == b"abc"
        assert _body_reads(proto, wire) == reads


@http_test
async def test_chunked_body_messages(proto):
    async with make_request(proto, method="POST", body_chunks=[b"foo", b"", b"bar", b"baz"],
                            headers={"Content-Type": "text/plain", "Content-Length": "9"}) as (req, wire):
        await _fill(proto, req)
        if proto == "asgi":
            assert wire[1].calls == 4
        assert req.body == b"foobarbaz"


@http_test
async def test_params_mixed_combines_get_and_post(proto):
    body = b"b=2&x=p1&x=p2"
    async with make_request(proto, method="POST", path="/", query_string="a=1&x=q1&x=q2", body=body,
                            headers={"Content-Type": FORM, "Content-Length": str(len(body))}) as (req, wire):
        await _read_params(proto, req)
        reads = _body_reads(proto, wire)
        for params in (req.POST, req.params):
            with pytest.raises(TypeError):
                params["b"] = "replacement"
            with pytest.raises(TypeError):
                del params["b"]
        for params, single, expected in (
            (req.GET, "a", {"a": "1", "x": ["q1", "q2"]}),
            (req.POST, "b", {"b": "2", "x": ["p1", "p2"]}),
            (req.params, "b", {"a": "1", "b": "2", "x": ["q1", "q2", "p1", "p2"]}),
        ):
            mixed = params.mixed()
            assert mixed == expected
            mixed["x"].append("extra")
            mixed[single] = "replacement"
            params.getall("x").clear()
            assert params[single] == expected[single]
            assert params.getall("x") == expected["x"]
            assert params.mixed() == expected
        assert _body_reads(proto, wire) == reads


@http_test
async def test_request_copy(proto):
    async with make_request(proto, method="POST", path="/c", query_string="a=1", body=b"x=1",
                            headers={"Content-Type": FORM, "Content-Length": "3"}) as (req, _):
        await _fill(proto, req)
        clone = req.copy()
        try:
            assert clone.method == "POST"
            assert clone.path == "/c"
            assert clone.GET["a"] == "1"
            assert clone.body == b"x=1"
            clone.script_name = "/clone"
            assert clone.path == "/clone/c"
            assert req.path == "/c"
        finally:
            if proto == "wsgi":
                clone.close()
            else:
                await clone.close()


def test_blank_constructor_from_http_components():
    req = Request.blank("/x?a=1", method="POST", body=b"abc", content_type="text/plain")
    try:
        assert req.method == "POST"
        assert req.path == "/x"
        assert req.query_string == "a=1"
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.body
        req.body_io.fill()
        assert req.body == b"abc"
    finally:
        req.close()


@http_test
async def test_malformed_form_is_rejected_at_parse_not_fill(proto):
    for body, content_type in ((b"x=%FF", FORM), (b"%FF=x", FORM), (b"x=y", f"{FORM}; charset=ascii")):
        headers = {"Content-Type": content_type, "Content-Length": str(len(body))}
        async with make_request(proto, method="POST", query_string="name=caf%C3%A9", body=body,
                                headers=headers) as (req, wire):
            assert req.GET["name"] == "café"
            assert _body_reads(proto, wire) == 0
            await _fill(proto, req)
            assert req.body == body
            reads = _body_reads(proto, wire)
            with pytest.raises(exc.HTTPBadRequest):
                _ = req.POST
            with pytest.raises(exc.HTTPBadRequest):
                _ = req.params
            assert _body_reads(proto, wire) == reads

        async with make_request(proto, method="POST", body=body, headers=headers) as (req, wire):
            assert _body_reads(proto, wire) == 0
            with pytest.raises(exc.HTTPBadRequest):
                await _read_params(proto, req)
            assert _body_reads(proto, wire) > 0


@pytest.mark.parametrize("method, content_type", [
    pytest.param("GET", None, id="absent-GET"),
    pytest.param("HEAD", None, id="absent-HEAD"),
    pytest.param("PUT", None, id="absent-PUT"),
    pytest.param("PATCH", "text/plain", id="plain-PATCH"),
    pytest.param("HEAD", FORM, id="form-HEAD"),
    *(pytest.param(method, media, id=f"{kind}-{method}")
      for kind, media in (("json", "application/json"), ("binary", "application/octet-stream"))
      for method in ("GET", "HEAD", "POST", "PATCH")),
])
@http_test
async def test_form_acquisition_by_method_and_media_type(proto, method, content_type):
    body = b'{"page":"body","x":"one"}' if content_type == "application/json" else b"x=one&x=two"
    headers = {"Content-Length": str(len(body))}
    if content_type is not None:
        headers["Content-Type"] = content_type
    for fill_only in (True, False):
        async with form_acquisition(proto, fill_only, method=method, query_string="page=2", headers=headers,
                                    body=body, query=[("page", "2")], form=[]) as (req, _):
            assert req.params["page"] == "2"


@pytest.mark.parametrize("query", ["%FF=x", "x=%FF"], ids=["name", "value"])
@http_test
async def test_invalid_query_encoding_raises_bad_request_without_reads(proto, query):
    async with make_request(proto, method="POST", query_string=query, body=b"x=1",
                            headers={"Content-Type": FORM, "Content-Length": "3"}) as (req, wire):
        with pytest.raises(exc.HTTPBadRequest):
            _ = list(req.GET.items())
        assert _body_reads(proto, wire) == 0


@pytest.mark.parametrize("body", [b"", b"[1,]", b'"\xff"', b"[" * 10_000],
                         ids=["empty", "syntax", "encoding", "depth"])
@http_test
async def test_invalid_http_json_raises_bad_request_after_fill(proto, body):
    headers = {"Content-Type": "application/json", "Content-Length": str(len(body))}
    async with make_request(proto, method="POST", body=body, headers=headers) as (req, wire):
        await _fill(proto, req)
        assert req.body == body
        reads = _body_reads(proto, wire)
        with pytest.raises(exc.HTTPBadRequest):
            _ = req.json_body
        assert _body_reads(proto, wire) == reads


@http_test
async def test_json_uses_body_encoding_instead_of_declared_charset(proto):
    body = '"café"'.encode("utf-16")
    async with make_request(proto, method="POST", body=body,
                            headers={"Content-Type": "text/plain; charset=ascii",
                                     "Content-Length": str(len(body))}) as (req, wire):
        await _fill(proto, req)
        reads = _body_reads(proto, wire)
        assert req.json_body == "café"
        assert _body_reads(proto, wire) == reads


@http_test
async def test_form_copy_and_drop_keep_parameter_acquisition_local(proto):
    body = "item=café&item=tea".encode("utf-8")
    headers = {"Content-Type": f"{FORM}; charset=utf8", "Content-Length": str(len(body))}
    async with make_request(proto, method="POST", body=body, query_string="item=query",
                            headers=headers) as (req, wire):
        await _read_params(proto, req)
        assert req.POST.getall("item") == ["café", "tea"]
        clone = req.copy()
        try:
            clone.charset = "not-a-codec"
            with pytest.raises(exc.HTTPBadRequest):
                await _read_params(proto, clone)
            clone.charset = "UTF-8"
            assert clone.POST.getall("item") == ["café", "tea"]
        finally:
            if proto == "wsgi":
                clone.body_io.drop()
            else:
                await clone.body_io.drop()
        assert clone.GET["item"] == "query"
        with pytest.raises(exc.BodyConsumedError):
            _ = clone.params["item"]
        assert req.params.getall("item") == ["query", "café", "tea"]
        if proto == "wsgi":
            req.close()
        else:
            await req.close()
        with pytest.raises(exc.BodyConsumedError):
            _ = req.POST
        assert _body_reads(proto, wire) == 1


@http_test
async def test_form_content_type_change_reclassifies_retained_bytes(proto):
    body = b"x=p1&x=p2"
    async with make_request(proto, method="POST", query_string="page=2", body=body,
                            headers={"Content-Type": FORM, "Content-Length": str(len(body))}) as (req, wire):
        assert req.content_type == FORM
        await _read_params(proto, req)
        assert req.POST.getall("x") == req.params.getall("x") == ["p1", "p2"]
        reads = _body_reads(proto, wire)

        req.headers["Content-Type"] = "text/plain"
        assert req.content_type == "text/plain"
        assert list(req.POST.items()) == []
        assert list(req.params.items()) == [("page", "2")]

        req.headers["Content-Type"] = f"{FORM}; charset=ascii"
        assert req.content_type == FORM
        with pytest.raises(exc.HTTPBadRequest):
            _ = req.POST

        req.headers["Content-Type"] = f"{FORM}; charset=UTF-8"
        assert req.POST.getall("x") == req.params.getall("x") == ["p1", "p2"]
        assert req.body == body
        assert _body_reads(proto, wire) == reads


@http_test
async def test_buffered_non_form_reclassifies_as_form_without_reads(proto):
    body = b"x=p1&x=p2"
    async with make_request(proto, method="POST", query_string="x=q", body=body,
                            headers={"Content-Type": "text/plain", "Content-Length": str(len(body))}) as (req, wire):
        await _fill(proto, req)
        reads = _body_reads(proto, wire)
        assert list(req.POST.items()) == []
        assert list(req.params.items()) == [("x", "q")]

        req.headers["Content-Type"] = FORM
        assert list(req.POST.items()) == [("x", "p1"), ("x", "p2")]
        assert req.params["x"] == "q"
        assert list(req.params.items()) == [("x", "q"), ("x", "p1"), ("x", "p2")]
        assert _body_reads(proto, wire) == reads


@http_test
async def test_form_content_type_change_without_retained_bytes(proto):
    async with make_request(proto, method="POST", query_string="page=2", body=b"x=1",
                            headers={"Content-Type": "text/plain", "Content-Length": "3"}) as (req, wire):
        assert req.content_type == "text/plain"
        assert list(req.POST.items()) == []
        req.headers["Content-Type"] = FORM
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.POST
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.params["page"]
        assert _body_reads(proto, wire) == 0

        req.headers["Content-Type"] = "text/plain"
        if proto == "wsgi":
            assert b"".join(req.body_io.stream) == b"x=1"
        else:
            assert b"".join([chunk async for chunk in req.body_io.stream]) == b"x=1"
        reads = _body_reads(proto, wire)
        assert list(req.POST.items()) == []
        req.headers["Content-Type"] = FORM
        with pytest.raises(exc.BodyConsumedError):
            _ = req.POST
        with pytest.raises(exc.BodyConsumedError):
            _ = req.params["page"]
        with pytest.raises(exc.BodyConsumedError):
            await _read_params(proto, req)
        assert _body_reads(proto, wire) == reads


@http_test
async def test_form_content_length_change_preserves_transport_boundary(proto):
    async with make_request(proto, method="POST", body_chunks=[b"a=1", b"", b"&tail=2"],
                            headers={"Content-Type": FORM, "Content-Length": "3"}) as (req, wire):
        assert req.content_length == 3
        req.headers["Content-Length"] = "1"
        assert req.content_length == 1
        assert _body_reads(proto, wire) == 0
        await _read_params(proto, req)
        if proto == "wsgi":
            assert req.body == b"a=1"
            assert list(req.POST.items()) == [("a", "1")]
            assert wire["wsgi.input"].read() == b"&tail=2"
        else:
            assert wire[1].calls == 3
            assert req.body == b"a=1&tail=2"
            assert list(req.POST.items()) == [("a", "1"), ("tail", "2")]


@pytest.mark.parametrize("reader", ["file", "stream"])
@http_test
async def test_wsgi_live_read_preserves_original_content_length(reader):
    async with make_request("wsgi", method="POST", body=b"abTAIL",
                            headers={"Content-Length": "2"}) as (req, wire):
        assert req.content_length == 2
        req.headers["Content-Length"] = "1"
        assert req.content_length == 1
        assert wire["wsgi.input"].reads == 0
        if reader == "file":
            assert req.body_io.file.read() == b"ab"
        else:
            assert b"".join(req.body_io.stream) == b"ab"
        assert wire["wsgi.input"].read() == b"TAIL"


@pytest.mark.parametrize("length, expected", [
    pytest.param("2", b"ab", id="overlong"),
    pytest.param("5", None, id="short"),
    pytest.param("3", b"abc", id="exact"),
    pytest.param("0", b"", id="zero"),
    pytest.param(None, b"abc", id="omitted"),
])
def test_blank_framing_matches_wsgi(length, expected):
    headers = {} if length is None else {"Content-Length": length}
    for edit in (False, True):
        blank = Request.blank("/upload", method="POST", body=b"abc", headers=headers)
        try:
            env = wsgi_environ(path="/upload", method="POST", body=b"abc", headers=headers)
            with env["wsgi.input"] as source:
                wsgi = Request.from_wsgi(env)
                try:
                    assert source.reads == 0
                    for req, original, result in (
                        (blank, 3 if length is None else int(length), expected),
                        (wsgi, None if length is None else int(length), b"" if length is None else expected),
                    ):
                        assert req.path == "/upload"
                        assert req.content_length == original
                        if edit:
                            req.headers["Content-Length"] = "1"
                            assert req.content_length == 1
                        with pytest.raises(exc.BodyNotBufferedError):
                            _ = req.body
                        assert req.body_io.is_streaming is True
                        assert source.reads == 0
                        if result is None:
                            with pytest.raises(exc.DisconnectionError):
                                req.body_io.fill()
                            assert req.body_io.is_consumed is True
                            with pytest.raises(exc.BodyConsumedError):
                                _ = req.body
                        else:
                            req.body_io.fill()
                            assert req.body == result
                    if length in (None, "0"):
                        assert source.reads == 0
                    assert source.read() == (b"abc" if length is None else b"abc"[int(length):])
                finally:
                    wsgi.close()
        finally:
            blank.close()


@http_test
async def test_blank_client_calls_app(proto):
    cleaned = []
    blank = Request.blank("/files/a%2Fb?tag=one&tag=two", base_url="https://example.test/mount",
                          method="PURGE", body=b"\x00data",
                          headers=[("X-Client", "test"), ("X-Multi", "one"), ("X-Multi", "two")],
                          content_type="application/octet-stream")

    def check_submission(request):
        assert request.method == "PURGE"
        assert request.scheme == "https"
        assert request.host_url == "https://example.test"
        assert request.script_name == "/mount"
        assert request.path_info == "/files/a/b"
        assert request.query_string == "tag=one&tag=two"
        assert request.GET.getall("tag") == ["one", "two"]
        assert request.headers["x-client"] == "test"
        assert request.headers.getall("x-multi") == (["one, two"] if proto == "wsgi" else ["one", "two"])
        assert request.content_type == "application/octet-stream"
        assert request.body == b"\x00data"

    def wsgi_app(environ, start_response):
        assert environ["SCRIPT_NAME"] == "/mount"
        assert environ["PATH_INFO"] == "/files/a/b"
        request = Request.from_wsgi(environ)
        try:
            assert request.raw_path is None
            request.body_io.fill()
            check_submission(request)
            start_response("200 OK", [("Content-Type", "text/plain"), ("Set-Cookie", "a=1; Path=/"),
                                      ("Set-Cookie", "b=2; Path=/"), ("Location", "/next")])
            yield b"app-"
            yield b"body"
        finally:
            request.close()
            assert not environ["wsgi.input"].closed
            cleaned.append("wsgi")

    async def asgi_app(scope, receive, send):
        assert scope["path"] == "/mount/files/a/b"
        assert scope["raw_path"] == b"/mount/files/a%2Fb"
        request = construct_asgi_request(scope, receive, send)
        try:
            assert request.raw_path == b"/mount/files/a%2Fb"
            await request.body_io.fill()
            check_submission(request)
            await send({"type": "http.response.start", "status": 201, "headers": [
                (b"content-type", b"text/plain"), (b"set-cookie", b"a=1; Path=/"),
                (b"set-cookie", b"b=2; Path=/"), (b"location", b"/next"),
            ]})
            await send({"type": "http.response.body", "body": b"app-", "more_body": True})
            await send({"type": "http.response.body", "body": b"body"})
        finally:
            await request.close()
            cleaned.append("asgi")

    try:
        assert blank.body_io.is_streaming is True
        if proto == "wsgi":
            [(status, headers)], chunks = _submit_wsgi(wsgi_app, blank)
            assert status == "200 OK"
            cookies = [value for name, value in headers if name.lower() == "set-cookie"]
            assert cookies == ["a=1; Path=/", "b=2; Path=/"]
            assert ("location", "/next") in [(name.lower(), value) for name, value in headers]
            assert chunks == [b"app-", b"body"]
        else:
            start, *events = await _submit_asgi(asgi_app, blank)
            assert_asgi_start(start)
            assert start["status"] == 201
            headers = start["headers"]
            cookies = [value for name, value in headers if name == b"set-cookie"]
            assert cookies == [b"a=1; Path=/", b"b=2; Path=/"]
            assert (b"location", b"/next") in headers
            assert events == [
                {"type": "http.response.body", "body": b"app-", "more_body": True},
                {"type": "http.response.body", "body": b"body"},
            ]
        assert cleaned == [proto]
    finally:
        blank.close()


@asynccontextmanager
async def form_acquisition(proto, fill_only, *, body, headers, form, query=(), **metadata):
    """Check one acquisition path on a fresh request and expose it for case-specific assertions."""
    query = list(query)
    chunks = [body[:2], body[2:]]
    async with make_request(proto, headers=headers, body_chunks=chunks, **metadata) as (req, wire):
        assert list(req.GET.items()) == query
        if form:
            with pytest.raises(exc.BodyNotBufferedError):
                _ = req.POST
            with pytest.raises(exc.BodyNotBufferedError):
                _ = req.params[query[0][0] if query else form[0][0]]
        else:
            assert list(req.POST.items()) == []
            assert list(req.params.items()) == query
        assert _body_reads(proto, wire) == 0

        if fill_only:
            await _fill(proto, req)
        else:
            assert await _read_params(proto, req) is None
        reads = _body_reads(proto, wire)
        if fill_only or form:
            if proto == "asgi":
                assert reads == len(chunks)
                assert req.body == body
            elif "Content-Length" in headers:
                assert reads > 0
                assert req.body == body
            else:
                # WSGI has no input boundary for these upstream cases without a length.
                assert reads == 0
                assert req.body == b""
        else:
            assert reads == 0
            with pytest.raises(exc.BodyNotBufferedError):
                _ = req.body

        assert list(req.POST.items()) == form
        assert list(req.params.items()) == query + form
        assert not hasattr(req, "args_params")
        assert _body_reads(proto, wire) == reads
        if not fill_only:
            assert await _read_params(proto, req) is None
            assert list(req.POST.items()) == form
            assert list(req.params.items()) == query + form
            assert _body_reads(proto, wire) == reads
        yield req, wire
        assert _body_reads(proto, wire) == reads
        if not fill_only and not form and "Content-Length" in headers:
            await _fill(proto, req)
            assert req.body == body


async def _fill(proto, request):
    if proto == "wsgi":
        request.body_io.fill()
    else:
        await request.body_io.fill()


async def _read_params(proto, request):
    if proto == "wsgi":
        return request.read_params()
    return await request.read_params()


def _body_reads(proto, wire):
    return wire["wsgi.input"].reads if proto == "wsgi" else wire[1].calls


def _submission_metadata(request):
    return dict(method=request.method, path=request.path_info, script_name=request.script_name,
                query_string=request.query_string, headers=list(request.headers.items()),
                scheme=request.scheme, server_name=request.server_name, server_port=request.server_port,
                http_version=request.http_version.removeprefix("HTTP/"))


def _submit_wsgi(app, request):
    env = wsgi_environ(body=request.body_io.file.read(), **_submission_metadata(request))
    try:
        return capture_wsgi(app, env)
    finally:
        env["wsgi.input"].close()


async def _submit_asgi(app, request):
    scope = asgi_http_scope(raw_path=request.raw_path, **_submission_metadata(request))
    return await capture_asgi(app, scope, asgi_receive([request.body_io.file.read()]))
