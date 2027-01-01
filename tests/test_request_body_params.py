"""Explicit request acquisition and synthetic requests on both transports."""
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
async def test_json_body(proto):
    async with make_request(proto, method="POST", body=b'{"x": 1}',
                            headers={"Content-Type": "application/json", "Content-Length": "8"}) as (req, _):
        await _fill(proto, req)
        assert req.json_body == {"x": 1}


@http_test
async def test_get_params_multi(proto):
    async with make_request(proto, path="/", query_string="a=1&a=2&b=3") as (req, _):
        assert req.GET["a"] == "2"
        assert req.GET.getall("a") == ["1", "2"]
        assert req.GET["b"] == "3"


@http_test
async def test_post_urlencoded_form(proto):
    async with make_request(proto, method="POST", body=b"x=1&y=two",
                            headers={"Content-Type": FORM, "Content-Length": "9"}) as (req, wire):
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.POST
        if proto == "wsgi":
            assert wire["wsgi.input"].reads == 0
            assert req.read_params() is None
        else:
            assert wire[1].calls == 0
            assert await req.read_params() is None
        assert req.POST["x"] == "1"
        assert req.POST["y"] == "two"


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
    async with make_request(proto, method="GET", body=b"x=1",
                            headers={"Content-Type": FORM, "Content-Length": "3"}) as (req, wire):
        if proto == "wsgi":
            assert req.read_params() is None
            assert req.POST.getall("x") == []
            assert wire["wsgi.input"].reads == 0
        else:
            assert await req.read_params() is None
            assert req.POST.getall("x") == []
            assert wire[1].calls == 0


@http_test
async def test_post_falls_back_to_urlencoded_without_content_type(proto):
    async with make_request(proto, method="POST", body=b"x=1", headers={"Content-Length": "3"}) as (req, _):
        assert req.content_type == ""
        if proto == "wsgi":
            req.read_params()
        else:
            await req.read_params()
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
                            headers={"Content-Type": "text/plain", "Content-Length": "3"}) as (req, _):
        await _fill(proto, req)
        assert req.body == b"abc"
        for _ in range(2):
            if proto == "wsgi":
                assert b"".join(req.body_io.stream) == b"abc"
            else:
                assert b"".join([chunk async for chunk in req.body_io.stream]) == b"abc"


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
                            headers={"Content-Type": FORM, "Content-Length": str(len(body))}) as (req, _):
        if proto == "wsgi":
            req.read_params()
        else:
            await req.read_params()
        assert req.params.mixed() == {"a": "1", "b": "2", "x": ["q1", "q2", "p1", "p2"]}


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
    async with make_request(proto, method="POST", body=b"x=%FF",
                            headers={"Content-Type": FORM, "Content-Length": "5"}) as (req, _):
        await _fill(proto, req)
        assert req.body == b"x=%FF"
        with pytest.raises(exc.HTTPBadRequest):
            _ = req.POST


@pytest.mark.parametrize("length, expected", [("2", b"ab"), ("5", None)], ids=["overlong", "short"])
def test_blank_framing_matches_wsgi(length, expected):
    headers = {"Content-Length": length}
    blank = Request.blank("/upload", method="POST", body=b"abc", headers=headers)
    try:
        env = wsgi_environ(path="/upload", method="POST", body=b"abc", headers=headers)
        wsgi = Request.from_wsgi(env)
        try:
            for req in (blank, wsgi):
                assert req.path == "/upload"
                assert req.content_length == int(length)
                with pytest.raises(exc.BodyNotBufferedError):
                    _ = req.body
                if expected is None:
                    with pytest.raises(exc.DisconnectionError):
                        req.body_io.fill()
                else:
                    req.body_io.fill()
                    assert req.body == expected
            if expected is not None:
                assert env["wsgi.input"].read() == b"c"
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


async def _fill(proto, request):
    if proto == "wsgi":
        request.body_io.fill()
    else:
        await request.body_io.fill()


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
