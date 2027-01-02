"""Body transitions and pinned HTTP input examples.

WebOb examples: Copyright (c) 2007 Ian Bicking and Contributors (MIT).
Starlette examples: Copyright © 2018 Encode OSS Ltd (BSD 3-Clause).
Full notices: reference/webob/LICENSE.txt and reference/starlette/LICENSE.md.
"""

import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar
from copy import deepcopy
from io import BufferedReader, BytesIO, UnsupportedOperation
from string import ascii_letters

import pytest

from conftest import (asgi_http_scope, asgi_receive, construct_asgi_request, http_test,
                      make_request, starlette_request, webob_request, wsgi_environ)
from test_request_body_params import _body_reads
from webevel import Request, Response, exc


SPOOL_THRESHOLD = 1_048_576
WEBOB_BODY_PROPERTY_BYTES = (ascii_letters * (10 * 1024 // len(ascii_letters) + 1)).encode("ascii")


@pytest.mark.parametrize("method, body", [
    pytest.param("GET", b"", id="empty"),
    pytest.param("POST", b'{"a":"123"}', id="json"),
    pytest.param("POST", b"abc", id="raw"),
])
@http_test
async def test_shared_starlette_body_and_stream(proto, pytestconfig, method, body):
    """Starlette tests/test_requests.py: test_request_body, test_request_stream,
    test_request_body_then_stream and test_request_stream_then_body (raw variant).
    """
    upstream = pytestconfig.getoption("--upstream")
    request = starlette_request if upstream else lambda **kw: make_request(proto, **kw)
    headers = {"Content-Length": str(len(body))}
    async with request(method=method, body=body, headers=headers) as (req, wire):
        if upstream:
            buffered = await req.body()
            replay = b"".join([chunk async for chunk in req.stream()])
        else:
            _assert_body_state(req.body_io, proto, "live")
            for attribute in ("body", "text", "json_body"):
                with pytest.raises(exc.BodyNotBufferedError):
                    getattr(req, attribute)
            assert _body_reads(proto, wire) == 0
            assert await _call(proto, req.body_io.fill) is None
            _assert_body_state(req.body_io, proto, "buffered")
            buffered = req.body
            reads = _body_reads(proto, wire)
            assert await _call(proto, req.body_io.fill) is None
            replay = await _drain(proto, req.body_io.stream)
            assert await _drain(proto, req.body_io.stream) == replay
            assert _body_reads(proto, wire) == reads
            if proto == "asgi":
                assert reads == 1  # Even an input with length zero has a final event.
            elif not body:
                assert reads == 0
        assert isinstance(buffered, bytes)
        assert buffered == replay == body

    async with request(method=method, body=body, headers=headers) as (req, wire):
        if upstream:
            stream = b"".join([chunk async for chunk in req.stream()])
        else:
            assert _body_reads(proto, wire) == 0
            stream = await _drain(proto, req.body_io.stream)
        assert stream == body
        if body == b"abc":
            if upstream:
                with pytest.raises(RuntimeError):
                    await req.body()
            else:
                _assert_body_state(req.body_io, proto, "consumed")
                with pytest.raises(exc.BodyConsumedError):
                    _ = req.body


@pytest.mark.parametrize("bodies, expected", [
    pytest.param([dict(body=b"foo", more_body=True), dict(body=b"bar", more_body=True), dict(body=b"")],
                 b"foobar", id="chunked-foobar"),
    pytest.param([dict(body=b"123", more_body=True), dict(body=b"")], b"123", id="empty-final"),
    pytest.param([dict(body=b"", more_body=True), dict(body=b"123")], b"123", id="empty-first"),
    pytest.param([dict(body=b"12", more_body=True), dict(body=b"3")], b"123", id="implicit-final"),
    pytest.param([dict(body=b"123", more_body=True), dict(body=b"", more_body=True), dict(body=b"")],
                 b"123", id="empty-intermediate"),
])
@http_test
async def test_shared_starlette_asgi_framing(pytestconfig, bodies, expected):
    """Starlette tests/test_requests.py: test_chunked_encoding and test_request_rcv."""
    upstream = pytestconfig.getoption("--upstream")
    async with _asgi_body_events(bodies, upstream=upstream) as (req, wire):
        assert wire[1].calls == 0
        if upstream:
            actual = await req.body()
        else:
            await req.body_io.fill()
            actual = req.body
        assert actual == expected
        assert wire[1].calls == len(bodies)


@http_test
async def test_asgi_final_event_overrides_declared_length():
    """ASGI-HTTP-001: Content-Length is not the receive boundary."""
    async with _asgi_body_events([
        {"body": b"a", "more_body": True},
        {"body": b"bc", "more_body": False},
    ], length="1") as (req, (_, receive)):
        assert receive.calls == 0
        assert await req.body_io.fill() is None
        assert req.body == b"abc"
        assert receive.calls == 2


@http_test
async def test_shared_starlette_incoming_disconnect(pytestconfig):
    """Starlette tests/test_requests.py::test_request_disconnect."""
    scope = asgi_http_scope(method="POST")
    receive = asgi_receive([], disconnect=True)
    if pytestconfig.getoption("--upstream"):
        from starlette.requests import ClientDisconnect, Request as StarletteRequest

        req = StarletteRequest(scope, receive)
        acquire, error = req.body, ClientDisconnect
    else:
        req = construct_asgi_request(scope, receive, _unexpected_send)
        acquire, error = req.body_io.fill, exc.DisconnectionError
    try:
        assert receive.calls == 0
        with pytest.raises(error):
            await acquire()
        assert receive.calls == 1
    finally:
        await req.close()


@pytest.mark.parametrize("body, method, length, expected", [
    pytest.param(b"input", "FOO", None, b"", id="unframed"),
    pytest.param(b"input", "POST", "5", b"input", id="body"),
    pytest.param(b"test", "GET", "4", b"test", id="text"),
    pytest.param(WEBOB_BODY_PROPERTY_BYTES, "POST", None, WEBOB_BODY_PROPERTY_BYTES, id="body-property"),
])
@http_test
async def test_shared_webob_wsgi_body(pytestconfig, body, method, length, expected):
    """WebOb tests/test_request.py::TestRequestCommon: test_body_file_getter_unreadable,
    test_body_getter and test_text_body; also TestRequest_functional::test_body_property
    (public read only).
    """
    upstream = pytestconfig.getoption("--upstream")
    request = webob_request if upstream else lambda **kw: make_request("wsgi", **kw)
    headers = {} if length is None else {"Content-Length": length}
    terminated = length is None and bool(expected)
    async with request(method=method, body=body, headers=headers, input_terminated=terminated) as (req, wire):
        source = wire["wsgi.input"]
        assert source.reads == 0
        if upstream and not expected:
            actual = req.body_file.read()
        else:
            if not upstream:
                req.body_io.fill()
            actual = req.body
        assert actual == expected
        if not expected:
            assert source.reads == 0
        if length is not None:
            assert req.content_length == int(length)
        if body == b"test":
            assert req.text == "test"


def test_shared_webob_prepositioned_input(pytestconfig):
    """WebOb tests/test_request.py::TestRequestCommon::test_body_file_seekable_input_not_seekable."""
    upstream = pytestconfig.getoption("--upstream")
    env = wsgi_environ(method="POST", body=b"input", headers={"Content-Length": "4"})
    with env["wsgi.input"] as source:
        source.seek(1)
        if upstream:
            from webob import Request as WebObRequest

            with WebObRequest(env).body_file_seekable as file:
                actual = file.read()
        else:
            req = Request.from_wsgi(env)
            try:
                assert source.reads == 0
                req.body_io.fill()
                actual = req.body_io.file.read()
            finally:
                req.close()
        assert actual == b"nput"


@pytest.mark.parametrize("length, terminated, expected", [
    pytest.param("", False, b"", id="empty-length"),
    pytest.param(None, True, b"abc", id="terminated-omitted-length"),
    pytest.param("", True, b"abc", id="terminated-empty-length"),
    pytest.param("0", True, b"", id="terminated-zero-length"),
    pytest.param("3x", True, None, id="malformed-not-terminated-fallback"),
])
@http_test
async def test_wsgi_input_termination_and_length_precedence(length, terminated, expected):
    """WSGI-HTTP-001: termination is a fallback, not an override."""
    headers = {} if length is None else {"Content-Length": length}
    async with make_request("wsgi", method="POST", body=b"abc", headers=headers,
                            input_terminated=terminated) as (req, wire):
        source = wire["wsgi.input"]
        assert req.method == "POST"
        assert source.reads == 0
        req.headers["Content-Length"] = "1"
        assert req.content_length == 1
        if expected is None:
            with pytest.raises(exc.HTTPBadRequest):
                req.body_io.fill()
        else:
            assert req.body_io.fill() is None
            assert req.body == expected
        if not expected:
            assert source.reads == 0
            assert source.read() == b"abc"
        else:
            assert source.read() == b""


@pytest.mark.parametrize("body, method, expected", [
    pytest.param(b"abc", "PUT", [b"a", b"b", b"c"], id="one-byte-reads"),
    pytest.param(b"foo", "PUT", b"foo", id="synthetic-body"),
    pytest.param(b"body", "POST", b"body", id="buffered-file"),
])
def test_shared_webob_blank_body(pytestconfig, body, method, expected):
    """WebOb tests/test_request.py::TestRequest_functional: test_body_file_noseek,
    the initial read in test_set_body, and test_body_file_seekable.
    """
    upstream = pytestconfig.getoption("--upstream")
    if upstream:
        from webob import Request as WebObRequest

        if body == b"body":
            request = WebObRequest.blank("/", method=method)
            request.body_file = BytesIO(body)
        else:
            request = WebObRequest.blank("/", method=method, body=body)
    else:
        request = Request.blank("/", method=method, body=body)
    try:
        if body == b"abc":
            file = request.body_file if upstream else request.body_io.file
            assert [file.read(1) for _ in range(3)] == expected
        else:
            if not upstream:
                with pytest.raises(exc.BodyNotBufferedError):
                    _ = request.body
                assert request.body_io.fill() is None
            if body == b"body":
                file = request.body_file_seekable if upstream else request.body_io.file
                assert file.read() == expected
            else:
                assert request.body == expected
                assert request.content_length == len(body)
    finally:
        if upstream:
            request.body_file.close()
        else:
            request.close()


@pytest.mark.parametrize("proto, broken_seek", [
    pytest.param("wsgi", False, id="wsgi-no-seek"),
    pytest.param("wsgi", True, id="wsgi-broken-seek"),
    pytest.param("asgi", False, id="asgi"),
])
@http_test
async def test_shared_webob_buffered_copy(proto, pytestconfig, broken_seek):
    """WebOb tests/test_request.py::TestRequest_functional: test_copy_body and
    test_broken_seek; preserve the non-rewindable input, not wrapper identities.
    """
    body = b"0123456789"
    headers = {"Content-Length": "10"}
    if pytestconfig.getoption("--upstream"):
        from webob import Request as WebObRequest

        source_type = _BrokenSeekInput if broken_seek else _ForwardInput
        source = source_type(body)
        req = WebObRequest.blank("/", method="POST", body_file=source, content_length=10)
        if not broken_seek:
            req.make_body_seekable()
        clone = req.copy()
        try:
            assert clone.body == req.body == body
            # WebOb's copy may leave the original cursor at EOF.
            req.body_file.seek(0)
            clone.body_file.seek(0)
            _assert_copy_cursors(req.body_file, clone.body_file)
        finally:
            clone.body_file.close()
            req.body_file.close()
    elif proto == "wsgi":
        environ = wsgi_environ(method="POST", body=body, headers=headers)
        raw = environ["wsgi.input"]
        with _NonRewindableWSGIInput(raw, broken_seek) as source:
            environ["wsgi.input"] = source
            req = Request.from_wsgi(environ)
            try:
                await _assert_shared_fill(proto, req, lambda: raw.reads, body)
            finally:
                req.close()
    else:
        async with make_request(proto, method="POST", body=body, headers=headers) as (req, wire):
            await _assert_shared_fill(proto, req, lambda: _body_reads(proto, wire), body)


@pytest.mark.parametrize("finish", ["fill", "stream"])
@http_test
async def test_peek_replays_prefix_and_excess(proto, finish):
    """WEBEVEL-BODY-004: short EOF stays live."""
    body = b"abcdefxyz"
    async with make_request(proto, method="POST", body_chunks=[b"abcdef", b"xyz"],
                            headers={"Content-Length": str(len(body))}) as (req, wire):
        io = req.body_io
        _assert_body_state(io, proto, "live")
        assert await _call(proto, io.peek, 0) == b""
        with pytest.raises(ValueError):
            await _call(proto, io.peek, -1)
        assert _body_reads(proto, wire) == 0
        assert await _call(proto, io.peek, 2) == b"ab"
        reads = _body_reads(proto, wire)
        if proto == "asgi":
            assert reads == 1
        else:
            assert reads > 0
        assert await _call(proto, io.peek, 1) == b"a"
        assert _body_reads(proto, wire) == reads
        assert await _call(proto, io.peek, 4) == b"abcd"
        if proto == "asgi":
            assert _body_reads(proto, wire) == 1
        assert await _call(proto, io.peek, 20) == body
        _assert_body_state(io, proto, "live")
        with pytest.raises(exc.BodyNotBufferedError):
            _ = req.body
        reads = _body_reads(proto, wire)
        if finish == "fill":
            assert await _call(proto, io.fill) is None
            _assert_body_state(io, proto, "buffered")
            assert io.file.read(3) == b"abc"
            assert await _call(proto, io.peek, 2) == b"ab"
            assert io.file.tell() == 3
            assert req.body == body
        else:
            assert await _drain(proto, io.stream) == body
            _assert_body_state(io, proto, "consumed")
            with pytest.raises(exc.BodyConsumedError):
                await _call(proto, io.peek, 1)
        assert _body_reads(proto, wire) == reads


@http_test
async def test_wsgi_drop_unread_body():
    async with make_request("wsgi", method="POST", body=b"unread",
                            headers={"Content-Length": "6"}) as (req, wire):
        source = wire["wsgi.input"]
        _assert_body_state(req.body_io, "wsgi", "live")
        assert source.reads == 0
        assert req.body_io.drop() is None
        _assert_body_state(req.body_io, "wsgi", "consumed")
        assert source.reads == 0
        assert not source.closed


@http_test
async def test_drop_discards_peeked_body(proto):
    async with make_request(proto, method="POST", body_chunks=[b"abcdef", b"xyz"],
                            headers={"Content-Length": "9"}) as (req, wire):
        io = req.body_io
        assert _body_reads(proto, wire) == 0
        assert await _call(proto, io.peek, 2) == b"ab"
        _assert_body_state(io, proto, "live")
        reads = _body_reads(proto, wire)
        if proto == "asgi":
            assert reads == 1  # The second event is still pending.
        else:
            assert reads > 0
        assert await _call(proto, io.drop) is None
        _assert_body_state(io, proto, "consumed")
        with pytest.raises(exc.BodyConsumedError):
            await _call(proto, io.fill)
        with pytest.raises(exc.BodyConsumedError):
            await _call(proto, io.peek, 1)
        with pytest.raises(exc.BodyConsumedError):
            _ = req.body
        assert _body_reads(proto, wire) == reads


@http_test
async def test_partial_read_reserves_source_across_copies(proto):
    """WEBEVEL-BODY-007: unlike Starlette tests/test_requests.py::
    test_request_stream_called_twice, the second reader cannot take the tail.
    """
    body = b"123"
    if proto == "wsgi":
        source = make_request(proto, method="POST", body=body, headers={"Content-Length": "3"})
    else:
        events = [
            {"body": b"1", "more_body": True},
            {"body": b"2", "more_body": True},
            {"body": b"3"},
        ]
        source = _asgi_body_events(events, length="3")
    async with source as (req, wire):
        clone = req.copy()
        try:
            assert _body_reads(proto, wire) == 0
            if proto == "wsgi":
                reader = clone.body_io.file
                rival = req.body_io.file
                assert reader.read(0) == b""
                assert _body_reads(proto, wire) == 0
                _assert_body_state(req.body_io, proto, "live")
                first = reader.read(1)
                assert first == b"1"
            else:
                with pytest.raises(exc.BodyNotBufferedError):
                    _ = clone.body_io.file
                reader = aiter(clone.body_io.stream)
                rival = aiter(req.body_io.stream)
                assert wire[1].calls == 0
                first = await anext(reader)
                assert 0 < len(first) < len(body) and body.startswith(first)
                assert 0 < wire[1].calls < len(events)
            reads = _body_reads(proto, wire)
            if proto == "wsgi":
                # Forward-only even when the underlying WSGI input is seekable.
                with pytest.raises(Exception):
                    reader.seek(0)
            with pytest.raises(exc.BodyConsumedError):
                if proto == "wsgi":
                    rival.read(1)
                else:
                    await anext(rival)
            for handle in (req, clone):
                _assert_body_state(handle.body_io, proto, "consumed")
                with pytest.raises(exc.BodyConsumedError):
                    await _call(proto, handle.body_io.fill)
                with pytest.raises(exc.BodyConsumedError):
                    await _drain(proto, handle.body_io.stream)
                with pytest.raises(exc.BodyConsumedError):
                    _ = handle.body
            late_clone = req.copy()
            try:
                _assert_body_state(late_clone.body_io, proto, "consumed")
                with pytest.raises(exc.BodyConsumedError):
                    _ = late_clone.body
            finally:
                await _call(proto, late_clone.close)
            assert _body_reads(proto, wire) == reads
            tail = reader.read() if proto == "wsgi" else await _drain(proto, reader)
            assert first + tail == body
        finally:
            await _call(proto, clone.close)


@http_test
async def test_direct_reader_reports_premature_disconnect(proto):
    if proto == "wsgi":
        source = make_request(proto, method="POST", body=b"a", headers={"Content-Length": "2"})
    else:
        source = _asgi_body_events([
            {"body": b"a", "more_body": True},
            {"type": "http.disconnect"},
        ], length="2")
    async with source as (req, wire):
        io = req.body_io
        assert _body_reads(proto, wire) == 0
        if proto == "wsgi":
            reader = io.file
            assert reader.read(1) == b"a"
            with pytest.raises(exc.DisconnectionError):
                reader.read(1)
        else:
            reader = aiter(io.stream)
            assert await anext(reader) == b"a"
            assert wire[1].calls == 1
            with pytest.raises(exc.DisconnectionError):
                await anext(reader)
            assert wire[1].calls == 2
        reads = _body_reads(proto, wire)
        _assert_body_state(io, proto, "consumed")
        with pytest.raises(exc.BodyConsumedError):
            _ = req.body
        with pytest.raises(exc.BodyConsumedError):
            await _call(proto, io.fill)
        with pytest.raises(exc.BodyConsumedError):
            await _drain(proto, io.stream)
        assert _body_reads(proto, wire) == reads


@http_test
async def test_body_stream_rejects_wrong_iteration_mode(proto):
    async with make_request(proto, body=b"abc", headers={"Content-Length": "3"}) as (req, wire):
        with pytest.raises(TypeError):
            await _drain("asgi" if proto == "wsgi" else "wsgi", req.body_io.stream)
        assert _body_reads(proto, wire) == 0
        _assert_body_state(req.body_io, proto, "live")
        assert await _drain(proto, req.body_io.stream) == b"abc"


@pytest.mark.parametrize("finish", ["drop", "fill", "started-drop"])
@http_test
async def test_response_body_producer_replacement(proto, finish):
    """WEBEVEL-BODY-005: reject replacement before disposal, without losing the source."""
    res = Response(b"old")
    res.body_io.stream = [b"list", memoryview(b"!")]
    _assert_body_state(res.body_io, "wsgi", "buffered")
    assert res.body == b"list!"
    res.body_io.stream = (b"tuple", bytearray(b"!"))
    assert res.body == b"tuple!"
    res.text = "new"
    assert res.body == b"new"

    activity, candidate_activity = [], []
    producer = _SyncProducer if proto == "wsgi" else _AsyncProducer
    res.body_io.stream = producer(activity)
    candidate = producer(candidate_activity)
    _assert_body_state(res.body_io, proto, "live")
    with pytest.raises(exc.BodyNotBufferedError):
        _ = res.body_io.file
    with pytest.raises(RuntimeError):
        res.body = b"premature"
    with pytest.raises(RuntimeError):
        res.text = "premature"
    with pytest.raises(RuntimeError):
        res.json_body = {"premature": True}
    with pytest.raises(RuntimeError):
        res.body_io.stream = [b"premature"]
    with pytest.raises(RuntimeError):
        res.body_io.stream = candidate
    _assert_body_state(res.body_io, proto, "live")
    assert activity == []

    if finish == "fill":
        assert await _call(proto, res.body_io.fill) is None
        _assert_body_state(res.body_io, proto, "buffered")
        assert res.body == b"producer!"
        assert await _call(proto, res.body_io.fill) is None
        assert activity == [b"producer", "!", "closed"]
    else:
        if finish == "started-drop":
            # Keep the active reader alive so only drop can account for closure here.
            if proto == "wsgi":
                reader = iter(res.body_io.stream)
                assert next(reader) == b"producer"
            else:
                reader = aiter(res.body_io.stream)
                assert await anext(reader) == b"producer"
            _assert_body_state(res.body_io, proto, "consumed")
            with pytest.raises(RuntimeError):
                res.body = b"new"
            assert activity == [b"producer"]
        expected = [*activity, "closed"]
        assert await _call(proto, res.body_io.drop) is None
        assert activity == expected
        _assert_body_state(res.body_io, proto, "consumed")
        with pytest.raises(exc.BodyConsumedError):
            _ = res.body
        assert await _call(proto, res.body_io.drop) is None
        assert activity == expected
    res.body = b"replacement"
    _assert_body_state(res.body_io, "wsgi", "buffered")
    assert res.body == b"replacement"
    assert candidate_activity == []


def test_materialized_response_deepcopy_can_be_customized():
    template = Response(b"unavailable", status=503, headers={"Retry-After": "60"})
    response = deepcopy(template)
    assert response.status_code == 503
    assert response.body == b"unavailable"
    assert response.headers["Retry-After"] == "60"

    response.headers["Retry-After"] = "30"
    response.body = b"try again"
    assert response.headers["Retry-After"] == "30"
    assert response.body == b"try again"
    assert response.content_length == len(b"try again")
    assert template.headers["Retry-After"] == "60"
    assert template.body == b"unavailable"
    assert template.content_length == len(b"unavailable")


@http_test
async def test_saved_live_response_stream_cannot_read_replacement(proto):
    io = Response().body_io
    original, replacement = [], []
    producer = _SyncProducer if proto == "wsgi" else _AsyncProducer
    io.stream = producer(original)
    saved = io.stream
    try:
        assert original == []
        await _call(proto, io.drop)
        assert original == ["closed"]
        io.stream = producer(replacement)
        with pytest.raises(exc.BodyConsumedError):
            await _call(proto, next if proto == "wsgi" else anext, saved)
        _assert_body_state(io, proto, "live")
        assert replacement == []

        saved_replacement = io.stream
        await _call(proto, io.fill)
        assert await _drain(proto, saved_replacement) == b"producer!"
        assert replacement == [b"producer", "!", "closed"]
    finally:
        await _call(proto, io.drop)


@pytest.mark.parametrize("chunk", [b"b", b""], ids=["peek-prefix", "peek-eof"])
@http_test
async def test_cancelled_cross_task_drop_waits_for_producer_release(chunk):
    entered, release = asyncio.Event(), asyncio.Event()
    activity = []

    class Producer:
        async def __aiter__(self):
            yield chunk

        async def aclose(self):
            activity.append("closing")
            entered.set()
            await release.wait()
            activity.append("closed")

    io = Response().body_io
    io.stream = Producer()
    assert await io.peek(1) == chunk
    task = asyncio.create_task(io.drop())
    try:
        await asyncio.wait_for(entered.wait(), 2)
        _assert_body_state(io, "asgi", "consumed")
        for _ in range(2):
            task.cancel()
            await asyncio.sleep(0)  # Give drop a turn to handle cancellation while release is blocked.
            assert not task.done()
        assert activity == ["closing"]

        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)
        assert activity == ["closing", "closed"]
        await io.drop()
        assert activity == ["closing", "closed"]
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize("phase", ["before-first-pull", "first-pull", "later-pull"])
@http_test
async def test_cancelled_drop_before_or_during_pull_interrupts_close(phase):
    pulling, closing = asyncio.Event(), asyncio.Event()
    release = asyncio.Future()
    initial = iter((b"b",) if phase == "later-pull" else ())

    class Producer:
        def __aiter__(self):
            return self

        async def __anext__(self):
            chunk = next(initial, None)
            if chunk is not None:
                return chunk
            pulling.set()
            await asyncio.Future()

        async def aclose(self):
            closing.set()
            await release

    io = Response().body_io
    io.stream = Producer()
    if phase == "later-pull":
        assert await io.peek(1) == b"b"

    pull = asyncio.create_task(io.peek(2)) if phase != "before-first-pull" else None

    async def drop_source():
        if pull is not None:
            await pulling.wait()
        await io.drop()

    drop = asyncio.create_task(drop_source())
    try:
        await asyncio.wait_for(closing.wait(), 2)
        if pull is not None:
            assert not pull.done()
        assert drop.cancel()
        done, _ = await asyncio.wait((drop,), timeout=2)
        assert drop in done, "cancelling drop did not interrupt aclose"
        with pytest.raises(asyncio.CancelledError):
            drop.result()
        assert release.cancelled()
        assert io.is_consumed
        if pull is None:
            assert not pulling.is_set()
    finally:
        if not release.done():
            release.set_result(None)
        tasks = (drop,) if pull is None else (pull, drop)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@http_test
async def test_async_peek_and_fill_use_live_caller_context():
    locale = ContextVar("locale", default=b"hello")

    async def producer():
        yield b"heading: "
        yield locale.get()

    response = Response()
    io = response.body_io
    io.stream = producer()
    assert await io.peek(1) == b"h"
    token = locale.set(b"hola")
    try:
        await io.fill()
        assert response.body == b"heading: hola"
    finally:
        locale.reset(token)
        await io.drop()


@http_test
async def test_same_task_drop_releases_producer_in_its_task_and_context():
    marker = ContextVar("producer marker", default=None)

    async def producer():
        owner = asyncio.current_task()
        token = marker.set("active")
        try:
            yield b"body"
        finally:
            assert asyncio.current_task() is owner
            marker.reset(token)

    io = Response().body_io
    io.stream = producer()
    assert await io.peek(1) == b"b"
    active = marker.get()
    await io.drop()
    assert active == "active"
    assert marker.get() is None
    _assert_body_state(io, "asgi", "consumed")


def test_trio_peek_and_drop_keep_cleanup_in_the_caller():
    trio = pytest.importorskip("trio")

    async def peek_and_drop():
        owner = trio.lowlevel.current_task()
        tasks = []

        async def producer():
            tasks.append(trio.lowlevel.current_task())
            try:
                yield b"body"
            finally:
                await trio.lowlevel.checkpoint()
                tasks.append(trio.lowlevel.current_task())

        io = Response().body_io
        io.stream = producer()
        with trio.fail_after(2):
            assert await io.peek(1) == b"b"
            await io.drop()
        assert tasks == [owner, owner]
        _assert_body_state(io, "asgi", "consumed")

    trio.run(peek_and_drop)


@pytest.mark.skipif(not hasattr(asyncio, "timeout"), reason="asyncio.timeout requires Python 3.11+")
@http_test
async def test_same_task_drop_preserves_producer_close_deadline():
    release = asyncio.Event()

    async def producer():
        try:
            yield b"body"
        finally:
            async with asyncio.timeout(0):
                await release.wait()

    io = Response().body_io
    io.stream = producer()

    async def peek_and_drop():
        assert await io.peek(1) == b"b"
        await io.drop()

    task = asyncio.create_task(peek_and_drop())
    try:
        done, _ = await asyncio.wait((task,), timeout=2)
        assert task in done, "drop ignored the producer's close deadline"
        with pytest.raises(asyncio.TimeoutError):
            task.result()
        _assert_body_state(io, "asgi", "consumed")
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize("size", [SPOOL_THRESHOLD, SPOOL_THRESHOLD + 1], ids=["at-threshold", "over-threshold"])
@http_test
async def test_spool_threshold_replay(proto, size):
    """WEBEVEL-BODY-006: both sizes replay; the backing type is not public."""
    chunks = [b"a" * (SPOOL_THRESHOLD - 1), b"b" * (size - SPOOL_THRESHOLD + 1)]
    body = b"".join(chunks)
    async with make_request(proto, method="POST", body_chunks=chunks,
                            headers={"Content-Length": str(size)}) as (req, wire):
        assert _body_reads(proto, wire) == 0
        assert await _call(proto, req.body_io.fill) is None
        assert req.body == body
        reads = _body_reads(proto, wire)
        file = req.body_io.file
        offset = SPOOL_THRESHOLD - 2
        file.seek(offset)
        assert await _drain(proto, req.body_io.stream) == body
        assert file.tell() == offset
        assert file.read() == body[offset:]
        assert await _call(proto, req.body_io.fill) is None
        assert _body_reads(proto, wire) == reads


@pytest.mark.parametrize("ending", ["disconnect", "cancel"])
@http_test
async def test_asgi_incomplete_disk_sized_acquisition(ending):
    """WEBEVEL-BODY-006: a failure after retained disk-sized input publishes no body."""
    prefix = b"x" * (SPOOL_THRESHOLD + 1)
    receive = asgi_receive([prefix], disconnect=True)
    waiting = asyncio.Event()

    async def controlled_receive():
        message = await receive()
        if ending == "cancel" and message["type"] == "http.disconnect":
            waiting.set()
            await asyncio.Future()
        return message

    req = construct_asgi_request(asgi_http_scope(method="POST"), controlled_receive, _unexpected_send)
    try:
        assert receive.calls == 0
        if ending == "disconnect":
            with pytest.raises(exc.DisconnectionError):
                await req.body_io.fill()
        else:
            task = asyncio.ensure_future(req.body_io.fill())
            reached_receive = asyncio.create_task(waiting.wait())
            try:
                await asyncio.wait((task, reached_receive), timeout=2, return_when=asyncio.FIRST_COMPLETED)
                if task.done():
                    await task  # Preserve an early acquisition failure instead of hanging.
                assert waiting.is_set()
                _assert_body_state(req.body_io, "asgi", "live")
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            finally:
                reached_receive.cancel()
                task.cancel()
                await asyncio.gather(reached_receive, task, return_exceptions=True)
        assert receive.calls == 2
        _assert_body_state(req.body_io, "asgi", "consumed")
        with pytest.raises(exc.BodyConsumedError):
            _ = req.body
        with pytest.raises(exc.BodyConsumedError):
            await req.body_io.fill()
        assert receive.calls == 2
    finally:
        assert await req.close() is None
        assert await req.close() is None


async def _assert_shared_fill(proto, req, source_reads, body):
    clone = req.copy()
    try:
        assert source_reads() == 0
        _assert_body_state(req.body_io, proto, "live")
        _assert_body_state(clone.body_io, proto, "live")
        assert await _call(proto, req.body_io.peek, 2) == b"01"
        assert await _call(proto, clone.body_io.fill) is None
        reads = source_reads()
        assert reads > 0
        _assert_body_state(req.body_io, proto, "buffered")
        assert req.body == clone.body == body
        file, copied_file = req.body_io.file, clone.body_io.file
        _assert_copy_cursors(file, copied_file)
        file.seek(0)
        with pytest.raises(Exception):
            file.write(b"X")
        for cursor in (file, copied_file):
            cursor.seek(0)
            assert cursor.read() == body
        assert await _call(proto, req.body_io.drop) is None
        assert await _call(proto, req.body_io.drop) is None
        _assert_body_state(req.body_io, proto, "consumed")
        with pytest.raises(exc.BodyConsumedError):
            _ = req.body
        assert await _drain(proto, clone.body_io.stream) == body
        assert source_reads() == reads
    finally:
        await _call(proto, clone.close)


def _assert_copy_cursors(file, copied_file):
    assert file.read(2) == b"01"
    assert copied_file.read(3) == b"012"
    file.seek(8)
    assert file.read() == b"89"
    assert copied_file.read() == b"3456789"


def _assert_body_state(io, proto, state):
    assert io.is_async is (proto == "asgi")
    assert io.is_buffered is (state == "buffered")
    assert io.is_streaming is (state == "live")
    assert io.is_consumed is (state == "consumed")


async def _call(proto, operation, *args):
    result = operation(*args)
    return await result if proto == "asgi" else result


async def _drain(proto, stream):
    return b"".join([chunk async for chunk in stream] if proto == "asgi" else stream)


@asynccontextmanager
async def _asgi_body_events(bodies, *, length=None, upstream=False):
    headers = None if length is None else {"Content-Length": length}
    scope = asgi_http_scope(method="POST", headers=headers)
    events = iter({"type": "http.request", **event} for event in bodies)

    async def receive():
        receive.calls += 1
        return next(events)

    receive.calls = 0
    if upstream:
        from starlette.requests import Request as StarletteRequest

        req = StarletteRequest(scope, receive)
    else:
        req = construct_asgi_request(scope, receive, _unexpected_send)
    try:
        yield req, (scope, receive)
    finally:
        await req.close()


async def _unexpected_send(message):
    pytest.fail(f"Unexpected message while reading an HTTP request: {message!r}")


class _NonRewindableWSGIInput(BufferedReader):
    def __init__(self, raw, broken_seek):
        super().__init__(raw)
        self.broken_seek = broken_seek

    def seekable(self):
        return self.broken_seek

    def seek(self, offset, whence=0):
        # Do not let BufferedReader satisfy a rewind from its read-ahead buffer.
        if self.broken_seek:
            raise OSError("input cannot rewind")
        raise UnsupportedOperation("input is not seekable")


class _ForwardInput:
    def __init__(self, data):
        self.file = BytesIO(data)
        self.reads = 0

    def read(self, size=-1):
        self.reads += 1
        return self.file.read(size)


class _BrokenSeekInput(_ForwardInput):
    def seek(self, offset, whence=0):
        raise OSError("input cannot rewind")


class _SyncProducer:
    def __init__(self, activity):
        self.activity = activity
        self.chunks = iter((b"producer", "!"))

    def __iter__(self):
        return self

    def __next__(self):
        chunk = next(self.chunks)
        self.activity.append(chunk)
        return chunk

    def close(self):
        self.activity.append("closed")


class _AsyncProducer:
    def __init__(self, activity):
        self.producer = _SyncProducer(activity)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self.producer)
        except StopIteration:
            raise StopAsyncIteration from None

    async def aclose(self):
        self.producer.close()
