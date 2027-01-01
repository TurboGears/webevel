"""HTTP metadata is available without exposing or reading the transport."""
from conftest import http_test, make_request


@http_test
async def test_raw_protocol_entities_are_hidden(proto):
    async with make_request(proto, method="POST", query_string="q=1&q=2", body=b"x=1",
                            headers={"Content-Type": "application/x-www-form-urlencoded",
                                     "Content-Length": "3"}) as (req, wire):
        assert req.method == "POST"
        assert req.content_type == "application/x-www-form-urlencoded"
        assert req.GET.getall("q") == ["1", "2"]
        for name in ("environ", "scope", "receive", "send", "get_response"):
            assert not hasattr(req, name)
        if proto == "wsgi":
            assert wire["wsgi.input"].reads == wire["wsgi.input"].tell() == 0
            req.body_io.fill()
        else:
            assert wire[1].calls == 0
            await req.body_io.fill()
        assert req.body == b"x=1"
