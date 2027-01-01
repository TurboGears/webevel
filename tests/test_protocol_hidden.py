"""HTTP metadata is available without exposing or reading the transport."""
import pytest

from conftest import http_test, make_request, starlette_request


@http_test
async def test_raw_protocol_entities_are_hidden(proto):
    async with make_request(proto, method="POST", query_string="q=1&q=2", body=b"x=1",
                            headers={"Content-Type": "application/x-www-form-urlencoded",
                                     "Content-Length": "3"}) as (req, wire):
        assert req.method == "POST"
        assert req.content_type == "application/x-www-form-urlencoded"
        assert req.GET.getall("q") == ["1", "2"]
        for name in ("environ", "scope", "receive", "send", "get_response", "call_application"):
            assert not hasattr(req, name)
        if proto == "wsgi":
            assert wire["wsgi.input"].reads == wire["wsgi.input"].tell() == 0
            req.body_io.fill()
        else:
            assert wire[1].calls == 0
            await req.body_io.fill()
        assert req.body == b"x=1"


@http_test
async def test_early_rejection_never_reads_upload(proto):
    from webevel.exc import HTTPForbidden

    with pytest.raises(HTTPForbidden):
        async with make_request(proto, method="GET", path="/abc/", body=b"upload",
                                headers={"Content-Length": "6"}) as (req, wire):
            assert req.method == "GET"
            assert req.path_info == "/abc/"
            assert req.headers.get("Authorization") is None
            assert req.websocket is None
            assert not hasattr(req, "scope")
            with pytest.raises(TypeError):
                req["method"]
            raise HTTPForbidden()
    if proto == "wsgi":
        assert wire["wsgi.input"].reads == 0
    else:
        assert wire[1].calls == 0


@http_test
async def test_shared_starlette_raw_path(pytestconfig):
    # The reference observes encoded and decoded paths through its public ASGI scope.
    upstream = pytestconfig.getoption("--upstream")
    metadata = {"path": "/he/llo", "raw_path": b"/he%2Fllo"}
    context = starlette_request(**metadata) if upstream else make_request("asgi", **metadata)
    async with context as (req, (_, receive)):
        paths = (req.scope["path"], req.scope["raw_path"]) if upstream else (req.path_info, req.raw_path)
        assert paths == ("/he/llo", b"/he%2Fllo")
        assert receive.calls == 0
