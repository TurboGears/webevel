"""Pinned WebOb and Starlette request metadata cases (sources in step09-metadata.md)."""
from contextlib import contextmanager
from functools import partial

import pytest

from conftest import http_test, make_request, starlette_request, webob_request


@pytest.fixture
def webob_comparison(proto, pytestconfig):
    return webob_request if pytestconfig.getoption("--upstream") else partial(make_request, proto)


@pytest.fixture
def blank_comparison(pytestconfig):
    upstream = pytestconfig.getoption("--upstream")
    if upstream:
        from webob import Request
    else:
        from webevel import Request

    @contextmanager
    def blank(*args, **kwargs):
        req = Request.blank(*args, **kwargs)
        try:
            yield req
        finally:
            if not upstream:
                req.close()

    return blank


@http_test
async def test_shared_webob_http_identity(webob_comparison):
    async with webob_comparison(method="OPTIONS", remote_addr="1.2.3.4",
                                server_name="somehost.tld", server_port=6666) as (req, _):
        assert req.method == "OPTIONS"
        assert req.remote_addr == "1.2.3.4"
        assert req.server_name == "somehost.tld"
        assert type(req.server_port) is int
        assert req.server_port == 6666


@pytest.mark.parametrize("query", ["", "foo=bar&baz=bam"], ids=["no-query", "query"])
@http_test
async def test_shared_webob_mounted_urls(webob_comparison, query):
    async with webob_comparison(path="/path/info", script_name="/script", server_name="example.com",
                                query_string=query) as (req, _):
        assert req.script_name == "/script"
        assert req.path_info == "/path/info"
        assert req.query_string == query
        assert req.path == "/script/path/info"
        path_qs = "/script/path/info?foo=bar&baz=bam" if query else "/script/path/info"
        assert req.path_qs == path_qs
        assert req.url == f"http://example.com{path_qs}"
        if query:
            assert req.relative_url("other/page", True) == "http://example.com/script/other/page"
            assert req.relative_url("other/page", False) == "http://example.com/script/path/other/page"
            assert req.relative_url("/other/page", True) == "http://example.com/other/page"
            assert req.relative_url("/other/page", False) == "http://example.com/other/page"


@pytest.mark.parametrize("path, popped, script, remaining", [
    ("", None, "/script", ""),
    ("/", "", "/script/", ""),
    ("/path/info", "path", "/script/path", "/info"),
    ("//path/info", "path", "/script//path", "/info"),
], ids=["empty", "slash-only", "segment", "repeated-slash"])
@http_test
async def test_shared_webob_pop_path_info(webob_comparison, path, popped, script, remaining):
    async with webob_comparison(path=path, script_name="/script", server_name="example.com") as (req, _):
        assert req.path_info_pop() == popped
        assert req.script_name == script
        assert req.path_info == remaining
        assert req.path == f"/script{path}"


@pytest.mark.parametrize("scheme, host, port, authority", [
    ("http", "example.com", "80", "example.com"),
    ("http", "example.com:80", "80", "example.com"),
    ("http", "example.com:8888", "8888", "example.com:8888"),
    ("https", "example.com", "443", "example.com"),
    ("https", "example.com:443", "443", "example.com"),
    ("https", "example.com:8888", "8888", "example.com:8888"),
    ("https", "example.com:4333", "4333", "example.com:4333"),
    ("https", "[2001:DB8::1]", "443", "[2001:DB8::1]"),
    ("https", "[2001:DB8::1]:6453", "6453", "[2001:DB8::1]:6453"),
    ("http", "www.example.com", "80", "www.example.com"),
], ids=["http-default", "http-explicit-default", "http-explicit-other", "https-default",
        "https-explicit-default", "https-explicit-8888", "https-explicit-4333", "ipv6-default",
        "ipv6-explicit", "www"])
@http_test
async def test_shared_webob_host_authority(webob_comparison, scheme, host, port, authority):
    async with webob_comparison(scheme=scheme, headers={"Host": host}) as (req, _):
        assert req.scheme == scheme
        assert req.host == host
        assert req.host_port == port
        assert req.host_url == f"{scheme}://{authority}"


@pytest.mark.parametrize("scheme, server, port, url", [
    ("https", "example.com", 4333, "https://example.com:4333"),
    ("http", "example.com", 8888, "http://example.com:8888"),
    ("http", "example.com", 80, "http://example.com"),
    ("http", "localhost", 5000, "http://localhost:5000"),
    ("https", "localhost", 443, "https://localhost"),
], ids=["https-explicit-other", "http-explicit-other", "http-default", "localhost-port", "localhost-https"])
@http_test
async def test_shared_webob_listener_authority(webob_comparison, scheme, server, port, url):
    async with webob_comparison(scheme=scheme, server_name=server, server_port=port) as (req, _):
        assert req.host == f"{server}:{port}"
        assert req.host_port == str(port)
        assert req.host_url == url


@pytest.mark.parametrize("port, host, fallback_url", [
    (80, "example.com:8888", "http://localhost"),
    (5000, "localhost:5000", "http://localhost:5000"),
], ids=["override", "same-as-listener"])
@http_test
async def test_shared_webob_host_header_mutation(webob_comparison, port, host, fallback_url):
    async with webob_comparison(server_port=port) as (req, _):
        assert req.host == f"localhost:{port}"
        req.headers["Host"] = host
        assert req.headers["Host"] == req.host == host
        assert req.host_url == f"http://{host}"
        del req.headers["Host"]
        assert req.host == f"localhost:{port}"
        assert req.host_url == fallback_url
        assert "Host" not in req.headers


@pytest.mark.parametrize("peer, forwarded, client", [
    (None, "192.168.1.1", "192.168.1.1"),
    (None, "192.168.1.1, 192.168.1.2", "192.168.1.1"),
    ("192.168.1.2", "192.168.1.1", "192.168.1.1"),
    ("192.168.1.2", None, "192.168.1.2"),
    (None, None, None),
], ids=["single", "comma-list", "prefers-forwarded", "peer-only", "no-peer"])
@http_test
async def test_shared_webob_client_address(webob_comparison, peer, forwarded, client):
    headers = {} if forwarded is None else {"X-Forwarded-For": forwarded}
    async with webob_comparison(remote_addr=peer, headers=headers) as (req, _):
        assert req.remote_addr == peer
        assert req.client_addr == client


@pytest.mark.parametrize("metadata, url", [
    ({"path": "/123", "query_string": "a=abc", "headers": {"Host": "testserver"}},
     "http://testserver/123?a=abc"),
    ({"scheme": "https", "server_name": "example.org", "server_port": 123,
      "headers": {"Host": "example.org:123"}}, "https://example.org:123/"),
], ids=["query", "https-custom-port"])
@http_test
async def test_shared_starlette_url(proto, pytestconfig, metadata, url):
    upstream = pytestconfig.getoption("--upstream")
    context = starlette_request(**metadata) if upstream else make_request(proto, **metadata)
    async with context as (req, _):
        assert req.method == "GET"
        if not upstream:
            assert isinstance(req.url, str)
        assert (str(req.url) if upstream else req.url) == url


def test_shared_blank_quoted_mount_and_relative_url(blank_comparison):
    with blank_comparison("/%C3%AB") as req:
        req.script_name = "/ë"
        assert req.script_name == req.path_info == "/ë"
        assert req.path == "/%C3%AB/%C3%AB"
        assert req.application_url == "http://localhost/%C3%AB"
        assert req.path_url == "http://localhost/%C3%AB/%C3%AB"
    with blank_comparison("/%C3%AB/c") as req:
        assert req.relative_url("a") == "http://localhost/%C3%AB/a"


@pytest.mark.parametrize("mount, reference, resolved", [
    ("/admin/", "edit", "/admin//edit"),
    ("/", "./edit", "//edit"),
    ("/admin", "edit//history?rev=2#latest", "/admin/edit//history?rev=2#latest"),
], ids=["trailing-mount-slash", "leading-empty-segment", "relative-empty-segment"])
def test_shared_blank_relative_url_preserves_empty_segments(blank_comparison, mount, reference, resolved):
    with blank_comparison("/users", base_url=f"https://example.com{mount}") as req:
        assert req.path_url == f"https://example.com{mount}/users"
        assert req.relative_url(reference) == f"https://example.com{resolved}"


@pytest.mark.parametrize("reference, resolved", [
    ("//cdn.example/assets/../app.css", "https://cdn.example/app.css"),
    ("http://cdn.example//assets/../app.css?v=2#top", "http://cdn.example//app.css?v=2#top"),
], ids=["network-path", "absolute-http"])
def test_shared_blank_relative_url_normalizes_authority_path(blank_comparison, reference, resolved):
    with blank_comparison("/page", base_url="https://example.com") as req:
        assert req.relative_url(reference) == resolved


@pytest.mark.parametrize("reference, resolved", [
    ("/guide/..;lang=en", "https://example.test/guide/..;lang=en"),
    (" review:guide", "https://example.test/campaign/assets/ review:guide"),
    ("?#", "https://example.test/campaign/assets/page?#"),
], ids=["dot-with-params", "relative-origin", "empty-query-and-fragment"])
def test_shared_blank_relative_url_preserves_reference_boundaries(blank_comparison, reference, resolved):
    with blank_comparison("/assets/page", base_url="https://example.test/campaign") as req:
        assert req.relative_url(reference) == resolved


@pytest.mark.parametrize("path, decoded, quoted", [
    ("/_.-~!$&'()*+,;=:@/bar", "/_.-~!$&'()*+,;=:@/bar", "/_.-~!$&'()*+,;=:@/bar"),
    ("/[]/bar", "/[]/bar", "/%5B%5D/bar"),
    ("/%E6%B5%81", "/流", "/%E6%B5%81"),
], ids=["safe-characters", "brackets", "utf8"])
def test_shared_blank_path_quoting(blank_comparison, path, decoded, quoted):
    with blank_comparison(path) as req:
        assert req.path_info == decoded
        assert req.path == quoted
        assert req.url.endswith(quoted)


@pytest.mark.parametrize("path, scheme, host, route, query", [
    ("/article?id=1", "http", "localhost:80", "/article", "id=1"),
    ("http://www.example.com/foo?bar=baz", "http", "www.example.com:80", "/foo", "bar=baz"),
    ("https://www.example.com/foo?bar=baz", "https", "www.example.com:443", "/foo", "bar=baz"),
], ids=["defaults", "absolute-http", "absolute-https"])
def test_shared_blank_identity(blank_comparison, path, scheme, host, route, query):
    with blank_comparison(path) as req:
        assert req.scheme == scheme
        assert req.host == host
        assert req.server_name == host.split(":")[0]
        assert req.server_port == int(host.split(":")[1])
        assert req.method == "GET"
        assert req.http_version == "HTTP/1.0"
        assert req.script_name == ""
        assert req.path_info == route
        assert req.query_string == query
        if path == "/article?id=1":
            req.script_name = "/blog"
            assert req.path_info == "/article"
            assert req.application_url == "http://localhost/blog"
            assert req.path_url == "http://localhost/blog/article"
            assert req.url == "http://localhost/blog/article?id=1"
            assert req.path_qs == "/blog/article?id=1"
            assert req.relative_url("archive") == "http://localhost/blog/archive"
            assert req.path_info_pop() == "article"
            assert req.script_name == "/blog/article"
            assert req.path_info == ""


def test_shared_blank_replaces_origin_and_prepends_mount(blank_comparison):
    with blank_comparison("http://old.example/users?active=true", base_url="https://example.com/admin") as req:
        assert req.script_name == "/admin"
        assert req.path_info == "/users"
        assert req.url == "https://example.com/admin/users?active=true"


@pytest.mark.parametrize("path, base_url", [
    ("www.example.com/foo?hello=world", "www.example.com/foo?hello=world"),
    ("gopher.example.com/foo?hello=world", "gopher://gopher.example.com"),
    ("/", "https://example.com/admin?bad=1"),
    ("/", "https://example.com/admin#fragment"),
], ids=["pinned-query", "non-http-scheme", "base-query", "base-fragment"])
def test_shared_blank_rejects_invalid_base_url(blank_comparison, path, base_url):
    with pytest.raises(ValueError), blank_comparison(path, base_url=base_url):
        pass


@pytest.mark.parametrize("kwargs, method, media_type", [
    ({"method": "PUT"}, "PUT", ""),
    ({"headers": {"Content-Type": "application/json"}}, "GET", "application/json"),
    ({"content_type": "application/json"}, "GET", "application/json"),
], ids=["put", "media-header", "media-keyword"])
def test_shared_blank_explicit_method_and_type(blank_comparison, kwargs, method, media_type):
    with blank_comparison("/", **kwargs) as req:
        assert req.method == method
        assert req.content_type == media_type


def test_shared_blank_path_pop_to_exhaustion(blank_comparison):
    with blank_comparison("/foo/bar") as req:
        assert req.path_info_pop() == "foo"
        assert req.path_info_pop() == "bar"
        assert req.path_info_pop() is None
        assert req.script_name == "/foo/bar"
        assert req.path_info == ""


def test_shared_missing_extension_attribute(blank_comparison):
    with blank_comparison("/") as req:
        with pytest.raises(AttributeError):
            getattr(req, "some_attr")
        with pytest.raises(AttributeError):
            delattr(req, "some_attr")
