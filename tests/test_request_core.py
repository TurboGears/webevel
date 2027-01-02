"""Request core attributes — public API parity with WebOb, on both protocols."""
import inspect
from contextlib import AsyncExitStack, asynccontextmanager, nullcontext

import pytest

from conftest import asgi_http_scope, asgi_receive, construct_asgi_request, http_test, make_request, wsgi_environ
from webevel import Request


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
        assert req.headers.pop("content-type", default=None) == "text/html"
        assert req.content_type == ""
        assert req.headers.pop("content-type", default=None) is None
        with pytest.raises(KeyError):
            req.headers.pop("content-type")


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


def test_wsgi_empty_cgi_entity_fields_are_absent():
    environ = wsgi_environ(headers={"Content-Type": "", "Content-Length": "", "X-Empty": ""})
    with environ["wsgi.input"] as source:
        req = Request.from_wsgi(environ)
        try:
            assert "Content-Type" not in req.headers
            assert "Content-Length" not in req.headers
            assert req.headers["X-Empty"] == ""
            assert req.content_type == ""
            assert req.charset == "UTF-8"
            assert req.content_length is None
            assert source.reads == 0
        finally:
            req.close()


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
        assert req.raw_path is None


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
        assert isinstance(req.host_url, str)
        assert req.host_url == "http://example.com:8080"


@http_test
async def test_host_url_omits_standard_port(proto):
    async with make_request(proto, scheme="https", headers={"Host": "example.com"}) as (req, _):
        assert req.host_url == "https://example.com"


@http_test
async def test_application_url_and_path_url(proto):
    async with make_request(proto, script_name="/app", path="/x/é", query_string="a=1",
                            raw_path=b"/app/x/%c3%a9") as (req, _):
        assert isinstance(req.application_url, str)
        assert isinstance(req.path_url, str)
        assert req.application_url == "http://localhost/app"
        assert req.path_url == "http://localhost/app/x/%C3%A9"
        assert req.raw_path == (None if proto == "wsgi" else b"/app/x/%c3%a9")


@http_test
async def test_relative_url(proto):
    async with make_request(proto, script_name="/app", path="/page") as (req, _):
        relative = req.relative_url("other")
        assert isinstance(relative, str)
        assert relative == "http://localhost/app/other"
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


def test_public_imports():
    from webevel import BodyIO, MultiDict, Request, Response, UploadedFile, WebSocket, REQUEST_STATE, exc
    from webevel.exc import (BodyConsumedError, BodyNotBufferedError, DisconnectionError,
                             HTTPException, HTTPNotFound, WebSocketDisconnect, WebSocketException,
                             status_map)

    assert REQUEST_STATE == "webevel.state"
    assert status_map[404] is exc.HTTPNotFound is HTTPNotFound
    assert issubclass(HTTPNotFound, HTTPException)
    assert all(isinstance(public_type, type) for public_type in (
        BodyIO, MultiDict, Request, Response, UploadedFile, WebSocket, BodyConsumedError,
        BodyNotBufferedError, DisconnectionError, WebSocketDisconnect, WebSocketException,
    ))


def test_multidict_preserves_ordered_case_sensitive_values():
    from webevel import MultiDict

    assert list(MultiDict({"Name": "first", "name": "second"}).items()) == [
        ("Name", "first"), ("name", "second")]
    values = MultiDict([("x", "one"), ("X", "other"), ("x", "two")])
    assert list(values.items()) == [("x", "one"), ("X", "other"), ("x", "two")]
    assert values["x"] == "two"
    assert values.getall("x") == ["one", "two"]
    assert values.getall("missing") == []
    with pytest.raises(KeyError):
        values["missing"]
    values.add("x", "three")
    assert list(values.items()) == [("x", "one"), ("X", "other"), ("x", "two"), ("x", "three")]
    values["x"] = "replacement"
    assert values.getall("x") == ["replacement"]
    del values["x"]
    assert list(values.items()) == [("X", "other")]


@pytest.mark.parametrize("supplied", [{}, {"user": "middleware"}], ids=["empty", "populated"])
@http_test
async def test_supplied_state_keeps_identity(proto, supplied):
    if proto == "wsgi":
        from webevel import REQUEST_STATE

        transport = wsgi_environ()
        transport["tg.status_code_redirect"] = "top level"
        key = REQUEST_STATE
    else:
        transport = asgi_http_scope()
        key = "state"
    transport[key] = supplied.copy()
    backing = transport[key]
    async with _from_transport(proto, transport) as (req, _):
        assert req.state is backing
        assert req.state == supplied
        backing["user"] = "changed by middleware"
        assert req.state["user"] == "changed by middleware"
        req.state["tg.status_code_redirect"] = False
        assert backing["tg.status_code_redirect"] is False
        if proto == "wsgi":
            assert transport["tg.status_code_redirect"] == "top level"
        del req.state["user"]
        assert "user" not in backing


@http_test
async def test_subclass_copy_preserves_extensions_and_isolates_metadata(proto):
    from webevel import Request

    class ApplicationRequest(Request):
        pass

    metadata = {"path": "/page", "query_string": "q=original",
                "headers": {"Host": "original.example", "Content-Length": "12"}}
    wire = (wsgi_environ(body=b"request body", **metadata) if proto == "wsgi"
            else asgi_http_scope(**metadata))
    async with _from_transport(proto, wire, request_class=ApplicationRequest) as (req, read_count):
        assert type(req) is ApplicationRequest
        req.user = []
        req.state["user"] = req.user
        req.state["keep"] = "original"
        assert req.url == "http://original.example/page?q=original"
        assert req.GET["q"] == "original"

        clone = req.copy()
        try:
            assert type(clone) is ApplicationRequest
            assert clone.user is req.user is clone.state["user"]
            assert clone.state is not req.state
            clone.state["user"] = object()
            clone.state["new"] = True
            del clone.state["keep"]
            assert req.state == {"user": req.user, "keep": "original"}
            del clone.user
            assert req.user == []

            clone.headers["Host"] = "copy.example"
            clone.GET["q"] = "copy"
            clone.root_path = "/clone"
            assert clone.url == "http://copy.example/clone/page?q=copy"
            assert req.headers["Host"] == "original.example"
            assert req.url == "http://original.example/page?q=original"
            assert req.GET["q"] == "original"
            assert read_count() == 0
        finally:
            if proto == "wsgi":
                clone.close()
            else:
                await clone.close()


@http_test
async def test_copy_keeps_extension_reference_to_original_state(proto):
    async with make_request(proto) as (req, _):
        req.application_context = req.state
        req.state["user"] = "original"
        clone = req.copy()
        try:
            assert clone.application_context is req.state
            assert clone.state == {"user": "original"}
            clone.state["user"] = "copy"
            assert req.state["user"] == "original"
        finally:
            if proto == "wsgi":
                clone.close()
            else:
                await clone.close()


def test_blank_honors_subclass_state_override():
    req = _StateOverrideRequest.blank()
    try:
        _assert_subclass_state_override(req)
    finally:
        req.close()


@http_test
async def test_transport_honors_subclass_state_override(proto):
    headers = {"Content-Length": "12"}
    wire = (wsgi_environ(body=b"request body", headers=headers) if proto == "wsgi"
            else asgi_http_scope(headers=headers))
    async with _from_transport(proto, wire, request_class=_StateOverrideRequest) as (req, read_count):
        _assert_subclass_state_override(req)
        assert read_count() == 0

        user = {"name": "original"}
        req.state["user"] = user
        clone = req.copy()
        try:
            assert read_count() == 0
            assert type(clone) is _StateOverrideRequest
            assert clone.state is not req.state
            assert clone.state["user"] is user
            clone.state["user"] = {"name": "clone"}
            assert req.state["user"] is user
        finally:
            if proto == "wsgi":
                clone.close()
            else:
                await clone.close()


def test_copy_snapshots_overridden_state_without_rebinding_extensions():
    class ApplicationRequest(Request):
        __slots__ = ("context",)

        @property
        def state(self):
            return self.context["state"]

    req = ApplicationRequest.blank()
    try:
        user = object()
        original = {"user": user}
        req.context = {"state": original}
        req.state_alias = original
        clone = req.copy()
        try:
            assert type(clone) is ApplicationRequest
            assert clone.context is req.context
            assert clone.state_alias is original
            assert clone.state is not original
            assert clone.state["user"] is user
            del clone.state["user"]
            assert req.state == {"user": user}
        finally:
            clone.close()
    finally:
        req.close()


def test_response_allows_extension_attributes():
    from webevel import Response

    response = Response()
    context = {"user": "app"}
    response.app_context = context
    assert response.app_context is context
    del response.app_context
    with pytest.raises(AttributeError):
        response.app_context


def test_blank_state_is_fresh():
    from webevel import Request

    first, second = Request.blank(), Request.blank()
    try:
        assert first.state == second.state == {}
        first.state["user"] = "first"
        assert second.state == {}
    finally:
        first.close()
        second.close()


@pytest.mark.parametrize("version", ["2", "3"])
@http_test
async def test_asgi_http_version_is_normalized(version):
    async with make_request("asgi", http_version=version) as (req, _):
        assert req.http_version == f"HTTP/{version}"


@pytest.mark.parametrize("scheme, host, listener, expected", [
    ("http", "example.com", ("backend", 8000), ("backend", 8000, "example.com", "80", "http://example.com")),
    ("http", "example.com:8080", None, ("example.com", 8080, "example.com:8080", "8080", "http://example.com:8080")),
    ("https", "example.com", None, ("example.com", 443, "example.com", "443", "https://example.com")),
    ("http", None, ("backend", 8000), ("backend", 8000, "backend:8000", "8000", "http://backend:8000")),
    ("http", None, None, ("localhost", 80, "localhost:80", "80", "http://localhost")),
    ("https", None, None, ("localhost", 443, "localhost:443", "443", "https://localhost")),
    ("http", None, ("::1", 80), ("::1", 80, "[::1]:80", "80", "http://[::1]")),
    ("http", "[::1]:80", None, ("::1", 80, "[::1]:80", "80", "http://[::1]")),
], ids=["host-not-listener", "host-with-port", "host-without-port", "listener-only",
        "neither-http", "neither-https", "ipv6-listener", "ipv6-host"])
@http_test
async def test_http_authority_fallback(proto, scheme, host, listener, expected):
    metadata = {"scheme": scheme, "headers": {"Host": host} if host is not None else {}}
    if listener is not None:
        metadata.update(server_name=listener[0], server_port=listener[1])
        context = make_request(proto, **metadata)
    else:
        if proto == "wsgi":
            wire = wsgi_environ(**metadata)
            del wire["SERVER_NAME"], wire["SERVER_PORT"]
        else:
            wire = asgi_http_scope(**metadata)
            del wire["server"]
        context = _from_transport(proto, wire)
    async with context as (req, _):
        assert (req.server_name, req.server_port, req.host, req.host_port, req.host_url) == expected
        assert type(req.server_port) is int
        assert req.headers.get("Host") == host


@pytest.mark.parametrize("server", [None, ("/run/web.sock", None)], ids=["none", "unix-socket"])
@http_test
async def test_http_asgi_unavailable_listener(server):
    scope = asgi_http_scope()
    scope["server"] = server
    async with _from_transport("asgi", scope) as (req, _):
        assert (req.server_name, req.server_port) == ("localhost", 80)
        assert req.host_url == "http://localhost"
        assert "Host" not in req.headers


@http_test
async def test_invalid_host_does_not_fall_back_to_listener(proto):
    from webevel.exc import HTTPBadRequest

    async with make_request(proto, headers={"Host": "example.com:garbage"}) as (req, _):
        assert req.headers["Host"] == "example.com:garbage"
        with pytest.raises(HTTPBadRequest):
            _ = req.host_url


@pytest.mark.parametrize("trust_proxy", [True, False], ids=["trusted", "untrusted"])
@http_test
async def test_forwarded_address_uses_first_field_and_first_entry(proto, trust_proxy):
    from webevel import Request

    class ApplicationRequest(Request):
        TRUST_PROXY = trust_proxy

    wire = (wsgi_environ if proto == "wsgi" else asgi_http_scope)(
        remote_addr="10.0.0.5", scheme="https",
        headers=[("Host", "example.com:8443"), ("X-Forwarded-For", " 192.168.1.1 , 10.0.0.4"),
                 ("X-Forwarded-For", "192.168.1.2")])
    async with _from_transport(proto, wire, request_class=ApplicationRequest) as (req, _):
        assert req.client_addr == ("192.168.1.1" if trust_proxy else "10.0.0.5")
        req.headers["X-Forwarded-For"] = " , 192.168.1.2"
        assert req.client_addr == ("" if trust_proxy else "10.0.0.5")
        del req.headers["X-Forwarded-For"]
        assert req.client_addr == req.remote_addr == "10.0.0.5"
        assert (req.host, req.host_port, req.scheme) == ("example.com:8443", "8443", "https")


@http_test
async def test_shared_webob_omitted_mount(proto, pytestconfig):
    upstream = pytestconfig.getoption("--upstream")
    async with AsyncExitStack() as cleanup:
        if upstream or proto == "wsgi":
            wire = wsgi_environ(path="/")
            del wire["SCRIPT_NAME"]
        else:
            wire = asgi_http_scope(path="/")
            del wire["root_path"]

        if upstream:
            from webob import Request as WebObRequest

            cleanup.enter_context(wire["wsgi.input"])
            req = WebObRequest(wire)
        else:
            req, _ = await cleanup.enter_async_context(_from_transport(proto, wire))
            assert req.root_path == ""

        assert req.script_name == ""
        assert req.path_info == req.path == "/"
        assert req.url == "http://localhost/"


@http_test
async def test_mount_aliases_follow_routing_path_changes(proto):
    async with make_request(proto, path="/café/%2f", query_string="q=1",
                            raw_path=b"/caf%c3%a9/%252f") as (req, _):
        raw_path = b"/caf%c3%a9/%252f" if proto == "asgi" else None
        assert req.raw_path == raw_path
        assert req.root_path == req.script_name == ""
        assert req.path_info == "/café/%2f"
        assert req.url_encoding == "UTF-8"
        req.root_path = "/admin"
        assert req.script_name == "/admin"
        assert req.application_url == "http://localhost/admin"
        req.script_name = "/côté"
        assert req.root_path == "/côté"
        assert req.path_info == "/café/%2f"
        assert req.path_url == "http://localhost/c%C3%B4t%C3%A9/caf%C3%A9/%252f"
        assert req.path_info_pop() == "café"
        assert req.root_path == req.script_name == "/côté/café"
        assert req.path_info == "/%2f"
        assert req.path_qs == "/c%C3%B4t%C3%A9/caf%C3%A9/%252f?q=1"
        req.path_info = "/nouveau"
        assert req.url == "http://localhost/c%C3%B4t%C3%A9/caf%C3%A9/nouveau?q=1"
        assert req.raw_path == raw_path


@pytest.mark.parametrize("path, remaining, full", [
    ("/admin", "", "/admin"),
    ("/admin/users", "/users", "/admin/users"),
    ("/users", "/users", "/admin/users"),
    ("/admin/admin/users", "/admin/users", "/admin/admin/users"),
    ("/administrator", "/administrator", "/admin/administrator"),
], ids=["exact", "prefixed", "prestripped", "repeated", "partial-segment"])
@http_test
async def test_asgi_mount_normalizes_only_one_complete_prefix(path, remaining, full):
    scope = asgi_http_scope(script_name="/admin", raw_path=path.encode("ascii"))
    scope["path"] = path
    async with _from_transport("asgi", scope) as (req, _):
        assert req.root_path == req.script_name == "/admin"
        assert req.path_info == remaining
        assert req.path == full
        assert req.raw_path == path.encode("ascii")


@http_test
async def test_wsgi_does_not_strip_a_repeated_mount_prefix():
    async with make_request("wsgi", script_name="/admin", path="/admin/users") as (req, _):
        assert req.path_info == "/admin/users"
        assert req.path == "/admin/admin/users"
        assert req.raw_path is None


@http_test
async def test_wsgi_invalid_utf8_path_is_rejected_only_on_access():
    from webevel.exc import HTTPBadRequest

    environ = wsgi_environ(method="OPTIONS", query_string="q=1")
    environ["PATH_INFO"] = "/\xff"
    async with _from_transport("wsgi", environ) as (req, read_count):
        assert req.method == "OPTIONS"
        assert req.GET["q"] == "1"
        with pytest.raises(HTTPBadRequest):
            _ = req.path_info
        assert read_count() == 0


def test_blank_precedence_and_raw_path_retention():
    from webevel import Request
    from webevel.exc import BodyNotBufferedError

    req = Request.blank("http://old.example/files/a%2fb?download=1", base_url="https://base.example/admin",
                        headers=[("Host", "override.example:8443"), ("X-Repeat", "a"), ("X-Repeat", "b"),
                                 ("Content-Type", "text/plain")],
                        body=b"abc", content_type="application/json")
    try:
        assert req.method == "GET"
        assert req.scheme == "https"
        assert req.host_url == "https://override.example:8443"
        assert req.root_path == req.script_name == "/admin"
        assert req.path_info == "/files/a/b"
        assert req.url == "https://override.example:8443/admin/files/a/b?download=1"
        assert req.raw_path == b"/admin/files/a%2fb"
        assert req.headers.getall("x-repeat") == ["a", "b"]
        assert req.content_type == "text/plain"
        assert req.content_length == 3
        with pytest.raises(BodyNotBufferedError):
            _ = req.body
        with pytest.raises(AttributeError):
            req.raw_path = b"/changed"
        clone = req.copy()
        try:
            assert clone.path_info_pop() == "files"
            assert clone.path_info == "/a/b"
            assert clone.raw_path == req.raw_path == b"/admin/files/a%2fb"
            assert req.path_info == "/files/a/b"
        finally:
            clone.close()
    finally:
        req.close()


@pytest.mark.parametrize("shortcut", [{"POST": {}}, {"environ": {}}, {"scope": {}}],
                         ids=["POST", "environ", "scope"])
def test_blank_rejects_transport_and_form_shortcuts(shortcut):
    from webevel import Request

    with pytest.raises(TypeError):
        Request.blank("/", **shortcut)


@pytest.mark.parametrize("client, peer", [(["client", 42], "client"), (None, None), ((), None)],
                         ids=["supplied", "none", "omitted"])
@http_test
async def test_shared_starlette_peer_address(pytestconfig, client, peer):
    scope = asgi_http_scope()
    if client == ():
        del scope["client"]
    else:
        scope["client"] = client
    if pytestconfig.getoption("--upstream"):
        from starlette.requests import Request

        address = Request(scope).client
        actual = None if address is None else address.host
    else:
        async with _from_transport("asgi", scope) as (req, _):
            actual = req.remote_addr
            assert req.client_addr == actual
    assert actual == peer


@pytest.mark.parametrize("model", ["mapping", "request"], ids=["mapping", "request"])
@http_test
async def test_shared_starlette_request_state(pytestconfig, model):
    upstream = pytestconfig.getoption("--upstream")
    if model == "mapping":
        scope = asgi_http_scope()
        scope["state"] = {"old": "foo"}
    else:
        scope = asgi_http_scope(path="/123", query_string="a=abc")
    if upstream:
        from starlette.requests import Request

        context = nullcontext((Request(scope), None))
    else:
        context = _from_transport("asgi", scope)
    async with context as (req, _):
        state = req.state
        if model == "mapping":
            assert state["old"] == "foo"
            state["dict_key"] = "dict_value"
            assert state["dict_key"] == "dict_value"
            state["another_key"] = "another_value"
            assert set(state) == {"old", "dict_key", "another_key"}
            assert len(state) == 3
            del state["dict_key"]
            assert len(state) == 2
            with pytest.raises(KeyError):
                state["dict_key"]
        else:
            state["example"] = 123
            assert req.state["example"] == 123


@asynccontextmanager
async def _from_transport(proto, transport, request_class=None):
    from webevel import Request

    request_class = request_class or Request
    if proto == "wsgi":
        with transport["wsgi.input"] as source:
            req = request_class.from_wsgi(transport)
            try:
                yield req, lambda: source.reads
            finally:
                req.close()
    else:
        receive = asgi_receive([b"request body"])

        async def send(message):
            pytest.fail(f"Unexpected message while inspecting metadata: {message!r}")

        if request_class is Request:
            req = construct_asgi_request(transport, receive, send)
        else:
            req = request_class.from_asgi(transport, receive, send)
            if inspect.iscoroutine(req):
                req.close()
                pytest.fail("The subclass factory must return a request synchronously")
        try:
            yield req, lambda: receive.calls
        finally:
            await req.close()


class _StateOverrideRequest(Request):
    def __init__(self):
        # Reject transport arguments without requiring the factory to call this constructor.
        pass

    @property
    def state(self):
        return self.application_state


def _assert_subclass_state_override(req):
    assert type(req) is _StateOverrideRequest
    req.application_state = {"user": "override"}
    assert req.state is req.application_state
    req.state["user"] = "changed"
    assert req.application_state == {"user": "changed"}
