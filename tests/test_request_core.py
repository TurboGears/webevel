"""Request core attributes — public API parity with WebOb, on both protocols."""
from conftest import make_request


def test_method(proto):
    req, _ = make_request(proto, method="POST")
    assert req.method == "POST"


def test_path_and_path_info(proto):
    req, _ = make_request(proto, path="/foo/bar")
    assert req.path == "/foo/bar"
    assert req.path_info == "/foo/bar"


def test_query_string_and_path_qs(proto):
    req, _ = make_request(proto, path="/x", query_string="a=1&b=2")
    assert req.query_string == "a=1&b=2"
    assert req.path_qs == "/x?a=1&b=2"


def test_scheme_host_port(proto):
    req, _ = make_request(proto, scheme="https")
    assert req.scheme == "https"
    assert req.host == "localhost"
    assert req.host_port == "80"


def test_url(proto):
    req, _ = make_request(proto, path="/x", query_string="a=1")
    assert req.url == "http://localhost/x?a=1"


def test_http_version(proto):
    req, _ = make_request(proto)
    assert req.http_version == "1.1"


def test_remote_addr(proto):
    req, _ = make_request(proto, remote_addr="10.0.0.5")
    assert req.remote_addr == "10.0.0.5"
    assert req.client_addr == "10.0.0.5"


def test_headers_mapping(proto):
    req, _ = make_request(proto, headers={"Content-Type": "text/html", "User-Agent": "tester"})
    assert req.headers["content-type"] == "text/html"
    assert req.headers["user-agent"] == "tester"
    assert req.content_type == "text/html"
    assert req.user_agent == "tester"


def test_headers_getlist_preserves_duplicates(proto):
    req, _ = make_request(proto, headers=[("X-Multi", "1"), ("X-Multi", "2")])
    assert req.headers.getlist("x-multi") == ["1", "2"]


def test_content_length(proto):
    req, _ = make_request(proto, method="POST", body=b"abcde",
                          headers={"Content-Type": "text/plain"})
    assert int(req.content_length) == 5


def test_cookies(proto):
    req, _ = make_request(proto, headers={"Cookie": "a=1; b=2"})
    assert req.cookies == {"a": "1", "b": "2"}


def test_referer(proto):
    req, _ = make_request(proto, headers={"Referer": "http://localhost/prev"})
    assert req.referer == "http://localhost/prev"


def test_state_is_per_request_storage(proto):
    req, _ = make_request(proto)
    req.state["answer"] = 42
    assert req.state["answer"] == 42


def test_script_name(proto):
    req, _ = make_request(proto, path="/app/x", script_name="/app")
    assert req.script_name == "/app"


def test_blank_constructor_is_protocol_neutral():
    from webevel import Request
    req = Request.blank("/foo?a=1", method="POST", body=b"x=1",
                        content_type="application/x-www-form-urlencoded")
    assert req.path == "/foo"
    assert req.method == "POST"
    assert req.params["a"] == "1"
    assert req.POST["x"] == "1"


def test_server_name_and_port(proto):
    req, _ = make_request(proto)
    assert req.server_name == "localhost"
    assert req.server_port == "80"


def test_host_from_host_header_with_port(proto):
    req, _ = make_request(proto, headers={"Host": "example.com:8080"})
    assert req.host == "example.com"
    assert req.host_port == "8080"
    assert req.host_url == "http://example.com:8080"


def test_host_url_omits_standard_port(proto):
    req, _ = make_request(proto, scheme="https", headers={"Host": "example.com"})
    assert req.host_url == "https://example.com"


def test_application_url_and_path_url(proto):
    req, _ = make_request(proto, script_name="/app", path="/x", query_string="a=1")
    assert req.application_url == "http://localhost/app"
    assert req.path_url == "http://localhost/app/x"


def test_relative_url(proto):
    req, _ = make_request(proto, script_name="/app", path="/app/page")
    assert req.relative_url("other") == "http://localhost/app/other"
    assert req.relative_url("/root") == "http://localhost/root"


def test_path_qs_without_query_string(proto):
    req, _ = make_request(proto, path="/x")
    assert req.path_qs == "/x"


def test_is_xhr(proto):
    req, _ = make_request(proto, headers={"X-Requested-With": "XMLHttpRequest"})
    assert req.is_xhr is True
    plain, _ = make_request(proto)
    assert plain.is_xhr is False


def test_content_type_strips_parameters(proto):
    req, _ = make_request(proto, headers={"Content-Type": "text/html; charset=utf-8"})
    assert req.content_type == "text/html"


def test_cookies_quoted_value(proto):
    req, _ = make_request(proto, headers={"Cookie": 'a="1 2"; b=plain'})
    assert req.cookies == {"a": "1 2", "b": "plain"}
