"""Request body & params — sync API on both protocols, async stream on top."""
import asyncio

from conftest import make_request


def test_body_bytes(proto):
    req, _ = make_request(proto, method="POST", body=b'{"x": 1}',
                          headers={"Content-Type": "application/json"})
    assert req.body == b'{"x": 1}'


def test_body_file_is_file_like(proto):
    req, _ = make_request(proto, method="POST", body=b"hello",
                          headers={"Content-Type": "text/plain"})
    assert req.body_file.read() == b"hello"


def test_text_decodes_with_charset(proto):
    req, _ = make_request(proto, method="POST", body="héllo".encode("utf-8"),
                          headers={"Content-Type": "text/plain; charset=utf-8"})
    assert req.text == "héllo"


def test_json_body(proto):
    req, _ = make_request(proto, method="POST", body=b'{"x": 1}',
                          headers={"Content-Type": "application/json"})
    assert req.json_body == {"x": 1}


def test_get_params_multi(proto):
    req, _ = make_request(proto, path="/", query_string="a=1&a=2&b=3")
    assert req.GET["a"] == "1"
    assert req.GET.getall("a") == ["1", "2"]
    assert req.GET["b"] == "3"


def test_post_urlencoded_form(proto):
    req, _ = make_request(proto, method="POST", body=b"x=1&y=two",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert req.POST["x"] == "1"
    assert req.POST["y"] == "two"


def test_params_merges_get_and_post(proto):
    req, _ = make_request(proto, method="POST", path="/", query_string="a=1",
                          body=b"b=2",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert req.params["a"] == "1"
    assert req.params["b"] == "2"


def test_stream_is_async_and_yields_whole_body(proto):
    req, _ = make_request(proto, method="POST", body=b"chunked-body",
                          headers={"Content-Type": "text/plain"})

    async def collect():
        return b"".join([chunk async for chunk in req.stream()])

    assert asyncio.run(collect()) == b"chunked-body"


def test_post_not_parsed_for_get_method(proto):
    req, _ = make_request(proto, method="GET", body=b"x=1",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert req.POST.getall("x") == []


def test_post_empty_without_content_type(proto):
    req, _ = make_request(proto, method="POST", body=b"x=1")
    assert req.POST.getall("x") == []


def test_json_body_array(proto):
    req, _ = make_request(proto, method="POST", body=b"[1, 2, 3]",
                          headers={"Content-Type": "application/json"})
    assert req.json_body == [1, 2, 3]


def test_body_then_async_stream_still_works(proto):
    # Starlette parity: body() and stream() are interchangeable in any order
    # because the ASGI body is buffered at construction (DESIGN.md D4).
    req, _ = make_request(proto, method="POST", body=b"abc",
                          headers={"Content-Type": "text/plain"})
    assert req.body == b"abc"

    async def collect():
        return b"".join([chunk async for chunk in req.stream()])

    assert asyncio.run(collect()) == b"abc"


def test_chunked_body_messages(proto):
    # ASGI delivers the body as multiple http.request messages with
    # more_body=True; webevel must assemble them into one body.
    req, _ = make_request(proto, method="POST", body_chunks=[b"foo", b"bar", b"baz"],
                          headers={"Content-Type": "text/plain"})
    assert req.body == b"foobarbaz"


def test_args_params_combine_get_and_post(proto):
    req, _ = make_request(proto, method="POST", path="/", query_string="a=1",
                          body=b"b=2",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert req.args_params["a"] == "1"
    assert req.args_params["b"] == "2"


def test_request_copy(proto):
    req, _ = make_request(proto, method="POST", path="/c", query_string="a=1",
                          body=b"x=1",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    clone = req.copy()
    assert clone.method == "POST"
    assert clone.path == "/c"
    assert clone.GET["a"] == "1"
    assert clone.body == b"x=1"


def test_from_bytes_constructor():
    from webevel import Request
    raw = (b"POST /x?a=1 HTTP/1.1\r\nHost: localhost\r\n"
           b"Content-Type: text/plain\r\nContent-Length: 3\r\n\r\nabc")
    req = Request.from_bytes(raw)
    assert req.method == "POST"
    assert req.path == "/x"
    assert req.query_string == "a=1"
    assert req.body == b"abc"


def test_get_response_calls_app(proto):
    # WebOb Request.get_response: call another app with this request and get
    # back a Response. The app matches the request's protocol (WSGI callable
    # on WSGI, ASGI callable on ASGI).
    req, _ = make_request(proto)
    if proto == "wsgi":
        def app(environ, start_response):
            start_response("200 OK", [("Content-Type", "text/plain")])
            return [b"app-body"]

        resp = req.get_response(app)
        assert resp.status_code == 200
        assert resp.body == b"app-body"
    else:
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 201,
                        "headers": [(b"content-type", b"text/plain")]})
            await send({"type": "http.response.body", "body": b"app-body"})

        resp = asyncio.run(req.get_response(app))
        assert resp.status_code == 201
        assert resp.body == b"app-body"
