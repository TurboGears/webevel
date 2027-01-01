"""Exercise the test transports without depending on the product adapters."""
import asyncio
from http import HTTPStatus

import pytest

import conftest as http


@pytest.mark.parametrize("length", [None, "", "0", "3"])
def test_wsgi_input_preserves_mount_fields_and_framing(length):
    fields = [("X-Multi", "one"), ("Cookie", "a=1"), ("X-Multi", "two"), ("cookie", "b=2")]
    if length is not None:
        fields.append(("Content-Length", length))
    env = http.wsgi_environ(path="/a/b/é", script_name="/café", query_string="a=1&a=2",
                            headers=fields, body=b"a\nb", input_terminated=True, http_version="2",
                            server_name="backend", server_port=8000, remote_addr="10.0.0.5")
    assert env["SCRIPT_NAME"] == "/cafÃ©"
    assert env["PATH_INFO"] == "/a/b/Ã©"
    assert env["QUERY_STRING"] == "a=1&a=2"
    assert env["HTTP_X_MULTI"] == "one, two"
    assert env["HTTP_COOKIE"] == "a=1; b=2"
    assert ("CONTENT_LENGTH" in env) is (length is not None)
    assert env.get("CONTENT_LENGTH") == length
    assert env["wsgi.input_terminated"] is True
    assert "wsgi.input_terminated" not in http.wsgi_environ()
    assert (env["SERVER_NAME"], env["SERVER_PORT"], env["REMOTE_ADDR"]) == (
        "backend", "8000", "10.0.0.5")
    source = env["wsgi.input"]
    assert source.reads == 0
    assert (source.read(1), source.read(), source.reads) == (b"a", b"\nb", 2)
    source.seek(0)
    assert (next(iter(source)), source.reads, source.readlines(), source.reads) == (
        b"a\n", 3, [b"b"], 4)


def test_asgi_input_preserves_order_and_event_boundaries():
    async def read():
        scope = http.asgi_http_scope(
            path="/a/b/é", script_name="/café", query_string="a=1&a=2",
            raw_path=b"/caf%C3%A9/a%2fb/%c3%a9", http_version="2",
            headers=[("X-Multi", "one"), ("Cookie", "a=1"), ("X-Multi", "two"),
                     ("cookie", "b=2"), ("Content-Length", "0")],
            server_name="backend", server_port=8000, remote_addr="10.0.0.5", remote_port=4321)
        assert scope["path"] == "/café/a/b/é"
        assert scope["root_path"] == "/café"
        assert scope["raw_path"] == b"/caf%C3%A9/a%2fb/%c3%a9"
        assert "raw_path" not in http.asgi_http_scope()
        assert scope["query_string"] == b"a=1&a=2"
        assert scope["server"] == ("backend", 8000)
        assert scope["client"] == ("10.0.0.5", 4321)
        assert scope["headers"] == [(b"x-multi", b"one"), (b"cookie", b"a=1"),
                                    (b"x-multi", b"two"), (b"cookie", b"b=2"),
                                    (b"content-length", b"0")]
        receive = http.asgi_receive([b"ab", b"", b"cd"])
        assert receive.calls == 0
        assert [await receive() for _ in range(3)] == [
            {"type": "http.request", "body": b"ab", "more_body": True},
            {"type": "http.request", "body": b"", "more_body": True},
            {"type": "http.request", "body": b"cd", "more_body": False},
        ]
        interrupted = http.asgi_receive([b"ab"], disconnect=True)
        assert await interrupted() == {"type": "http.request", "body": b"ab", "more_body": True}
        assert await interrupted() == {"type": "http.disconnect"}
        assert await http.asgi_receive([], disconnect=True)() == {"type": "http.disconnect"}
        empty = http.asgi_receive([])
        assert await empty() == {"type": "http.request", "body": b"", "more_body": False}
        with pytest.raises(pytest.fail.Exception, match="after the final request body event"):
            await empty()
        assert receive.calls == 3

    asyncio.run(read())


@pytest.mark.parametrize("limit", [None, 0, 1])
def test_wsgi_capture_closes_even_before_first_pull(limit):
    activity = []
    headers = [("Set-Cookie", "a=1"), ("Set-Cookie", "b=2"), ("Location", "/new")]

    class Chunks:
        def __iter__(self):
            activity.append("iter")

            def pull():
                for chunk in (b"a", b"b"):
                    activity.append(chunk)
                    yield chunk

            return pull()

        def close(self):
            activity.append("close")

    def app(env, start_response):
        assert env["REQUEST_METHOD"] == "PATCH"
        start_response("302 Custom Reason", headers)
        return Chunks()

    starts, chunks = http.capture_wsgi(app, http.wsgi_environ(method="PATCH"), limit=limit)
    assert starts == [("302 Custom Reason", headers)]
    assert chunks == [b"a", b"b"][:limit]
    assert activity == (["close"] if limit == 0 else ["iter", *chunks, "close"])


@pytest.mark.parametrize("ending", ["complete", "send-failure", "cancel"])
def test_asgi_capture_preserves_progress_and_app_cleanup(ending):
    @http.http_test
    async def exchange():
        first_chunk = asyncio.Event()
        resume = asyncio.Event()
        activity = []
        sent = []
        loop = asyncio.get_running_loop()
        start = {"type": "http.response.start", "status": HTTPStatus.ACCEPTED, "trailers": False,
                 "headers": ((b"set-cookie", b"a=1"), (b"set-cookie", b"b=2"))}
        first = {"type": "http.response.body", "body": b"a", "more_body": True}
        last = {"type": "http.response.body", "body": b"b", "more_body": False}
        failure = OSError("peer stopped receiving")

        async def app(scope, receive, send):
            try:
                assert scope["method"] == "PATCH"
                assert receive.calls == 0
                assert asyncio.get_running_loop() is loop
                assert (await receive())["body"] == b"input"
                headers = [list(pair) for pair in start["headers"]]
                await send(dict(start, headers=(pair for pair in headers)))
                headers[0][1] = b"changed"
                chunk = first.copy()
                await send(chunk)
                first_chunk.set()
                await resume.wait()
                chunk.update(last)
                await send(chunk)
            finally:
                assert asyncio.get_running_loop() is loop
                activity.append("cleanup")

        async def send(message):
            assert asyncio.get_running_loop() is loop
            if message["type"] == "http.response.start":
                assert message == start
                message.clear()
            if ending == "send-failure" and message == last:
                raise failure

        task = asyncio.create_task(http.capture_asgi(
            app, http.asgi_http_scope(method="PATCH"), http.asgi_receive([b"input"]),
            sent=sent, send=send))
        await asyncio.wait_for(first_chunk.wait(), timeout=2)
        assert sent == [start, first]
        assert activity == []
        if ending == "cancel":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            resume.set()
            if ending == "send-failure":
                with pytest.raises(OSError) as caught:
                    await task
                assert caught.value is failure
            else:
                assert await task == [start, first, last]
                http.assert_asgi_start(sent[0])
                assert http.logical_response("asgi", sent) == (
                    202, [("set-cookie", "a=1"), ("set-cookie", "b=2")], b"ab")
        assert sent == ([start, first, last] if ending == "complete" else [start, first])
        assert activity == ["cleanup"]

    exchange()


def test_wsgi_projection_rejects_non_byte_chunk():
    chunk = memoryview(b"a")

    def app(env, start_response):
        start_response("200 OK", [])
        return [chunk]

    wire = http.capture_wsgi(app, http.wsgi_environ())
    assert wire[1][0] is chunk
    with pytest.raises(AssertionError):
        http.logical_response("wsgi", wire)


@pytest.mark.parametrize("start_fields, events", [
    pytest.param({}, [{"type": "http.response.data", "body": b"a"}], id="wrong-event"),
    pytest.param({}, [{"type": "http.response.body", "body": b"a"},
                      {"type": "http.response.body", "body": b"b"}], id="after-completion"),
    pytest.param({}, [{"type": "http.response.body", "body": b"a", "more_body": True}],
                 id="unfinished"),
    pytest.param({}, [{"type": "http.response.body", "body": memoryview(b"a")}], id="non-byte-body"),
    pytest.param({"status": 202.0}, None, id="float-status"),
    pytest.param({"headers": ((b"X-A", b"1"),)}, None, id="uppercase-header"),
    pytest.param({"headers": ((bytearray(b"x-a"), b"1"),)}, None, id="non-byte-header-name"),
    pytest.param({"headers": ((b"x-a", bytearray(b"1")),)}, None, id="non-byte-header-value"),
])
def test_asgi_projection_rejects_invalid_or_incomplete_capture(start_fields, events):
    start = {"type": "http.response.start", "status": 404, "headers": (), **start_fields}
    if events is None:
        events = [{"type": "http.response.body", "body": b"a"}]

    async def app(scope, receive, send):
        await send(start)
        for event in events:
            await send(event)

    sent = asyncio.run(http.capture_asgi(app, http.asgi_http_scope(), http.asgi_receive([b""])))
    assert sent == [start, *events]
    assert type(sent[0]["status"]) is type(start["status"])
    if start_fields:
        with pytest.raises(AssertionError):
            http.assert_asgi_start(sent[0])
    with pytest.raises(AssertionError):
        http.logical_response("asgi", sent)
