"""Request core attributes — public API parity with WebOb, on both protocols."""
from conftest import http_test, make_request


@http_test
async def test_method(proto):
    async with make_request(proto, method="POST") as (req, _):
        assert req.method == "POST"


@http_test
async def test_path_and_path_info(proto):
    async with make_request(proto, path="/foo/bar") as (req, _):
        assert req.path == "/foo/bar"
        assert req.path_info == "/foo/bar"


@http_test
async def test_query_string_and_path_qs(proto):
    async with make_request(proto, path="/x", query_string="a=1&b=2") as (req, _):
        assert req.query_string == "a=1&b=2"
        assert req.path_qs == "/x?a=1&b=2"


@http_test
async def test_scheme_host_port(proto):
    async with make_request(proto, scheme="https") as (req, _):
        assert req.scheme == "https"
        assert req.host == "localhost:80"
        assert req.host_port == "80"


@http_test
async def test_url(proto):
    async with make_request(proto, path="/x", query_string="a=1") as (req, _):
        assert req.url == "http://localhost/x?a=1"


@http_test
async def test_http_version(proto):
    async with make_request(proto) as (req, _):
        assert req.http_version == "HTTP/1.1"


@http_test
async def test_remote_addr(proto):
    async with make_request(proto, remote_addr="10.0.0.5") as (req, _):
        assert req.remote_addr == "10.0.0.5"
        assert req.client_addr == "10.0.0.5"


@http_test
async def test_headers_mapping(proto):
    async with make_request(proto, headers={"Content-Type": "text/html", "User-Agent": "tester"}) as (req, _):
        assert req.headers["content-type"] == "text/html"
        assert req.headers["user-agent"] == "tester"
        assert req.content_type == "text/html"
        assert req.user_agent == "tester"


@http_test
async def test_header_values_follow_transport_fidelity(proto):
    async with make_request(proto, headers=[("X-Multi", "1"), ("X-Multi", "2")]) as (req, _):
        if proto == "wsgi":
            assert req.headers.getall("x-multi") == ["1, 2"]
            assert req.headers["X-Multi"] == "1, 2"
        else:
            assert req.headers.getall("x-multi") == ["1", "2"]
            assert req.headers["X-Multi"] == "2"


@http_test
async def test_content_length(proto):
    async with make_request(proto, method="POST", body=b"abcde",
                            headers={"Content-Type": "text/plain", "Content-Length": "5"}) as (req, _):
        assert type(req.content_length) is int
        assert req.content_length == 5


@http_test
async def test_cookies(proto):
    async with make_request(proto, headers={"Cookie": "a=1; b=2"}) as (req, _):
        assert req.cookies == {"a": "1", "b": "2"}


@http_test
async def test_referer(proto):
    async with make_request(proto, headers={"Referer": "http://localhost/prev"}) as (req, _):
        assert req.referer == "http://localhost/prev"


@http_test
async def test_state_is_per_request_storage(proto):
    async with make_request(proto) as (req, wire):
        if proto == "wsgi":
            from webevel import REQUEST_STATE
            backing = wire[REQUEST_STATE]
        else:
            backing = wire[0]["state"]
        assert req.state is backing
        backing["user"] = "middleware"
        assert req.state["user"] == "middleware"
        req.state["answer"] = 42
        assert backing["answer"] == 42

        async with make_request(proto) as (other, _):
            assert "answer" not in other.state
            other.state["answer"] = 7
            assert req.state["answer"] == 42


@http_test
async def test_script_name(proto):
    async with make_request(proto, path="/x", script_name="/app") as (req, _):
        assert req.script_name == req.root_path == "/app"
        assert req.path_info == "/x"


def test_blank_constructor_is_protocol_neutral():
    from webevel import Request
    req = Request.blank("/foo?a=1", method="POST", body=b"x=1",
                        content_type="application/x-www-form-urlencoded")
    try:
        assert req.path == "/foo"
        assert req.method == "POST"
        assert req.http_version == "HTTP/1.0"
        assert req.GET["a"] == "1"
        assert req.read_params() is None
        assert req.params["a"] == "1"
        assert req.POST["x"] == "1"
    finally:
        req.close()


@http_test
async def test_server_name_and_port(proto):
    async with make_request(proto) as (req, _):
        assert req.server_name == "localhost"
        assert type(req.server_port) is int
        assert req.server_port == 80


@http_test
async def test_host_from_host_header_with_port(proto):
    async with make_request(proto, headers={"Host": "example.com:8080"}) as (req, _):
        assert req.host == "example.com:8080"
        assert req.host_port == "8080"
        assert req.host_url == "http://example.com:8080"


@http_test
async def test_host_url_omits_standard_port(proto):
    async with make_request(proto, scheme="https", headers={"Host": "example.com"}) as (req, _):
        assert req.host_url == "https://example.com"


@http_test
async def test_application_url_and_path_url(proto):
    async with make_request(proto, script_name="/app", path="/x/é", query_string="a=1",
                            raw_path=b"/app/x/%c3%a9") as (req, _):
        assert req.application_url == "http://localhost/app"
        assert req.path_url == "http://localhost/app/x/%C3%A9"
        assert req.raw_path == (None if proto == "wsgi" else b"/app/x/%c3%a9")


@http_test
async def test_relative_url(proto):
    async with make_request(proto, script_name="/app", path="/page") as (req, _):
        assert req.relative_url("other") == "http://localhost/app/other"
        assert req.relative_url("/root") == "http://localhost/root"


@http_test
async def test_path_qs_without_query_string(proto):
    async with make_request(proto, path="/x") as (req, _):
        assert req.path_qs == "/x"


@http_test
async def test_is_xhr(proto):
    async with make_request(proto, headers={"X-Requested-With": "XMLHttpRequest"}) as (req, _):
        assert req.is_xhr is True
    async with make_request(proto) as (req, _):
        assert req.is_xhr is False


@http_test
async def test_content_type_strips_parameters(proto):
    async with make_request(proto, headers={"Content-Type": "text/html; charset=utf-8"}) as (req, _):
        assert req.content_type == "text/html"
        assert req.charset == "utf-8"


@http_test
async def test_cookies_quoted_value(proto):
    async with make_request(proto, headers={"Cookie": 'a="1 2"; b=plain'}) as (req, _):
        assert req.cookies == {"a": "1 2", "b": "plain"}
