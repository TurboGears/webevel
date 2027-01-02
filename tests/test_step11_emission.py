"""Public response emission, wire length, and producer ownership.

WebOb examples: Copyright (c) 2007 Ian Bicking and Contributors (MIT).
Starlette examples: Copyright © 2018 Encode OSS Ltd (BSD 3-Clause).
Full notices: reference/webob/LICENSE.txt and reference/starlette/LICENSE.md.
"""

import asyncio
from io import BytesIO
from itertools import chain, repeat

import pytest

from conftest import (asgi_http_scope, asgi_receive, assert_asgi_start, capture_asgi,
                      http_test, wsgi_environ)
from webevel import Response


def capture_wsgi_response(app, environ):
    """Capture a complete response without hiding invalid WSGI output."""
    starts = []
    iterable = app(environ, _start_response(starts))
    try:
        return starts, list(_wsgi_chunks(iterable, starts))
    finally:
        if hasattr(iterable, "close"):
            iterable.close()


@http_test
async def test_ordered_headers_and_custom_status_on_wire(proto):
    """WSGI-HTTP-001, ASGI-HTTP-001, WEBOB-HEADER-001 and WEBOB-HEADER-004."""
    response = Response(b"ok", status="299 Custom Success", content_type=None,
                        headers=[("X-Trace", "first, intact"), ("x-TRACE", "caf\xe9")])
    response.set_cookie("theme", "light", path="/")
    response.set_cookie("theme", "dark", path="/admin")
    headers, chunks = await _emit(proto, response, "GET", "299 Custom Success", 299)
    if proto == "wsgi":
        assert [(name.lower(), value) for name, value in headers if name.lower() != "content-length"] == [
            ("x-trace", "first, intact"), ("x-trace", "caf\xe9"),
            ("set-cookie", "theme=light; Path=/"), ("set-cookie", "theme=dark; Path=/admin"),
        ]
    else:
        assert [pair for pair in headers if pair[0] != b"content-length"] == [
            (b"x-trace", b"first, intact"), (b"x-trace", b"caf\xe9"),
            (b"set-cookie", b"theme=light; Path=/"), (b"set-cookie", b"theme=dark; Path=/admin"),
        ]
    _assert_wire_length(proto, headers, "2")
    assert b"".join(chunks) == b"ok"


@pytest.mark.parametrize("name, value", [
    pytest.param("Bad Name", "value", id="invalid-token"),
    pytest.param("X-Test", "one\rtwo", id="cr"),
    pytest.param("X-Test", "one\ntwo", id="lf"),
    pytest.param("X-Test", "one\0two", id="nul"),
])
@pytest.mark.parametrize("view", ["headers", "headerlist"])
@http_test
async def test_unsafe_field_fails_before_start(proto, view, name, value):
    """WEBEVEL-HEADER-002: direct header-list edits cannot bypass validation."""
    starts, sent = [], []
    response = Response(b"payload")
    with pytest.raises(ValueError):
        if view == "headerlist":
            response.headerlist.append((name, value))
        else:
            response.headers.add(name, value)
        await _attempt(proto, response, starts, sent)
    assert starts == sent == []


@pytest.mark.parametrize("status", [pytest.param("200 bad\rreason", id="cr"),
                                    pytest.param("200 bad\nreason", id="lf")])
@http_test
async def test_unsafe_reason_fails_before_start(proto, status):
    """WEBEVEL-HEADER-002 also applies on ASGI, where no reason is sent."""
    starts, sent = [], []
    response = Response(b"payload")
    with pytest.raises(ValueError):
        response.status = status
        await _attempt(proto, response, starts, sent)
    assert starts == sent == []


@pytest.mark.parametrize("method, status, code, source, supplied, length, payload", [
    pytest.param("GET", "103 Early Hints", 103, "lazy", "19", None, b"", id="1xx-omits-length"),
    pytest.param("GET", "204 No Content", 204, "lazy", "19", None, b"", id="204-omits-length"),
    pytest.param("CONNECT", "200 OK", 200, "lazy", "19", None, b"", id="connect-omits-length"),
    pytest.param("CONNECT", "205 Reset Content", 205, "lazy", "19", None, b"", id="connect-205-before-205"),
    pytest.param("GET", "205 Reset Content", 205, "lazy", "19", "0", b"", id="205-forces-zero"),
    pytest.param("HEAD", "205 Reset Content", 205, "lazy", "19", "0", b"", id="205-before-head"),
    pytest.param("GET", "304 Not Modified", 304, "lazy", "19", None, b"", id="304-omits-length"),
    pytest.param("HEAD", "304 Not Modified", 304, "lazy", "19", None, b"", id="304-before-head"),
    pytest.param("HEAD", "200 OK", 200, "known", "19", "3", b"", id="head-known-encoded"),
    pytest.param("HEAD", "200 OK", 200, "lazy", "19", "19", b"", id="head-explicit"),
    pytest.param("HEAD", "200 OK", 200, "lazy", None, None, b"", id="head-unknown"),
    pytest.param("GET", "200 OK", 200, "known", "19", "3", b"a\xc3\xa9", id="get-replaces-stale"),
    pytest.param("CONNECT", "403 Forbidden", 403, "lazy", None, None, b"a\xc3\xa9", id="connect-non-2xx"),
])
@http_test
async def test_length_and_suppression_precedence(proto, method, status, code, source, supplied,
                                                 length, payload):
    """WEBEVEL-RESP-003 table order, with no reads of suppressed producers."""
    response = Response("aé", status=status)
    activity = []
    if source == "lazy":
        response.body_io.stream = _producer(proto, ["aé"], activity)
    if supplied is not None:
        response.headers["Content-Length"] = supplied
    headers, chunks = await _emit(proto, response, method, status, code)
    _assert_wire_length(proto, headers, length)
    assert b"".join(chunks) == payload
    if source == "lazy":
        assert activity == (["pull", "pull", "close"] if payload else ["close"])


@http_test
async def test_replacing_body_with_lazy_producer_invalidates_explicit_length(proto):
    """WEBEVEL-RESP-003: an explicit length applies only to its original body."""
    response = Response(b"old")
    response.headers["Content-Length"] = "19"
    assert [value for name, value in response.headerlist if name.lower() == "content-length"] == ["19"]
    activity = []
    response.body_io.stream = _producer(proto, [b"replacement"], activity)
    assert all(name.lower() != "content-length" for name, _ in response.headerlist)
    assert response.content_length is None
    assert activity == []
    headers, chunks = await _emit(proto, response, "GET", "200 OK", 200)
    _assert_wire_length(proto, headers, None)
    assert b"".join(chunks) == b"replacement"


@pytest.mark.parametrize("collection", [list, tuple], ids=["list", "tuple"])
@http_test
async def test_mixed_materialized_chunks_on_wire(proto, collection):
    """WEBEVEL-RESP-002/003: joined encoded bytes, regardless of chunk boundaries."""
    response = Response(b"previously longer", charset="ISO-8859-1")
    mutable = bytearray(b"b")
    response.body_io.stream = collection(["é", b"a", mutable, memoryview(b"c")])
    mutable[:] = b"changed"
    assert response.content_length == 4
    headers, chunks = await _emit(proto, response, "GET", "200 OK", 200)
    _assert_wire_length(proto, headers, "4")
    assert b"".join(chunks) == b"\xe9abc"


@pytest.mark.parametrize("producer_proto", ["wsgi", "asgi"], ids=["sync-fill", "async-fill"])
@http_test
async def test_filled_mixed_producer_emits_on_either_wire(proto, producer_proto):
    """WEBEVEL-RESP-002: explicit fill removes the transport restriction."""
    activity = []
    response = Response(charset="ISO-8859-1")
    response.body_io.stream = _producer(producer_proto, ["é", b"a", bytearray(b"b"), memoryview(b"c")],
                                        activity)
    if producer_proto == "wsgi":
        response.body_io.fill()
    else:
        await response.body_io.fill()
    assert activity == ["pull"] * 5 + ["close"]
    headers, chunks = await _emit(proto, response, "GET", "200 OK", 200)
    _assert_wire_length(proto, headers, "4")
    assert b"".join(chunks) == b"\xe9abc"
    assert activity == ["pull"] * 5 + ["close"]


@pytest.mark.parametrize("method", ["GET", "HEAD"])
@http_test
async def test_wrong_kind_is_rejected_without_taking_ownership(proto, method):
    """WEBEVEL-RESP-002: neither transport takes an incompatible source, even on HEAD."""
    starts, sent, activity = [], [], []
    response = Response()
    producer_proto = "asgi" if proto == "wsgi" else "wsgi"
    response.body_io.stream = _producer(producer_proto, [b"unused"], activity)
    with pytest.raises(TypeError):
        await _attempt(proto, response, starts, sent, method=method)
    assert starts == sent == activity == []
    assert response.body_io.is_streaming
    if producer_proto == "asgi":
        await response.body_io.drop()
    else:
        response.body_io.drop()
    assert activity == ["close"]


@http_test
async def test_missing_method_metadata_delivers_ordinary_body(proto):
    response = Response("aé")
    response.content_length = 19
    if proto == "wsgi":
        [(status, headers)], chunks = capture_wsgi_response(response, {})
        assert status == "200 OK"
    else:
        receive = asgi_receive([], disconnect=True)
        start, *events = await capture_asgi(response.asgi, {"type": "http"}, receive)
        assert_asgi_start(start)
        assert start["status"] == 200 and receive.calls == 0
        headers, chunks = start["headers"], _asgi_chunks(events)
    _assert_wire_length(proto, headers, "3")
    assert b"".join(chunks) == b"a\xc3\xa9"
    assert response.body == b"a\xc3\xa9"
    assert response.content_length == 19


@pytest.mark.parametrize("mode", ["close-before-first", "early-close", "complete"])
def test_wsgi_public_iterator_pulls_incrementally_and_closes(mode):
    """WEBEVEL-RESP-004/005; an explicit length must not trigger pre-draining."""
    activity, starts = [], []
    values = ["éa", bytearray(b"b"), memoryview(b"c.d.")[::2], b"e"]
    payload = b"\xe9abcde"
    response = Response(headerlist=[("Content-Type", "text/plain; charset=ISO-8859-1")])
    response.body_io.stream = _producer("wsgi", values, activity)
    # The server, not the emitter, enforces the declared length.
    response.headers["Content-Length"] = "5"
    iterable = response(wsgi_environ(), _start_response(starts))
    try:
        if mode == "close-before-first":
            # A normal GET may look ahead, but must leave unread data for the server to abandon.
            assert "close" not in activity and activity.count("pull") < len(values)
        else:
            delivered = b""
            # Keep the live wrapper through server close so finalization cannot supply cleanup.
            chunks = _wsgi_chunks(iterable, starts)
            for chunk in chunks:
                if chunk and not delivered:
                    # Allow lookahead and coalescing, but some producer data must remain unread.
                    assert "close" not in activity and 0 < activity.count("pull") < len(values)
                    assert payload.startswith(chunk)
                    [(status, headers)] = starts
                    assert status == "200 OK"
                    assert [(name.lower(), value) for name, value in headers] == [
                        ("content-type", "text/plain; charset=ISO-8859-1"), ("content-length", "5"),
                    ]
                delivered += chunk
                if mode == "early-close" and delivered:
                    break
            assert delivered
            if mode == "complete":
                assert delivered == payload
    finally:
        before_close = activity.copy()
        iterable.close()
    assert activity.count("close") == 1
    assert activity == (before_close if "close" in before_close else before_close + ["close"])
    if mode != "close-before-first":
        _assert_body_consumed(response)


@pytest.mark.parametrize("media_type, length, first_chunk", [
    pytest.param("text/event-stream; charset=UTF-8", None, b"data: caf\xc3\xa9\n\n", id="sse-unknown"),
    pytest.param("text/plain; charset=ISO-8859-1", "24", b"data: caf\xe9\n\n", id="explicit-length"),
])
@http_test
async def test_asgi_stream_respects_send_backpressure_and_producer_pause(media_type, length, first_chunk):
    """WEBEVEL-RESP-003/004/005: stream incrementally and leave length enforcement to the server."""
    sending_first, accept_first, first_send_complete = asyncio.Event(), asyncio.Event(), asyncio.Event()
    waiting_for_second, release_second = asyncio.Event(), asyncio.Event()
    activity, sent, attempts = [], [], []
    receive = asgi_receive([], disconnect=True)

    async def stream():
        try:
            yield "data: café\n\n"
            waiting_for_second.set()
            await release_second.wait()
            yield bytearray(b"data: ")
            yield memoryview(b"w.o.r.l.d.")[::2]
            yield memoryview(b"\n\n").cast("H")
        finally:
            activity.append("close")

    async def send(message):
        if message["type"] == "http.response.body" and message.get("body") and not sending_first.is_set():
            assert first_chunk.startswith(_assert_body_event(message, more=True))
            sending_first.set()
            await accept_first.wait()
            first_send_complete.set()

    response = Response(headers={"Content-Type": media_type})
    producer = stream()
    response.body_io.stream = producer
    if length is not None:
        response.headers["Content-Length"] = length
    task = asyncio.create_task(_record_asgi_attempts(response, attempts, receive=receive,
                                                     sent=sent, send=send))
    try:
        await asyncio.wait_for(sending_first.wait(), 2)
        start, *events = sent
        assert_asgi_start(start)
        # A blocked body send must not hide an attempt made before start.
        assert attempts[0] == start
        assert b"".join(_asgi_chunks(events, last_more=True)) == b""
        assert start["status"] == 200
        assert (b"content-type", media_type.encode("ascii")) in start["headers"]
        _assert_wire_length("asgi", start["headers"], length)
        accept_first.set()
        # Lookahead can reach the pause before the first send is acknowledged.
        await asyncio.wait_for(first_send_complete.wait(), 2)
        await asyncio.wait_for(waiting_for_second.wait(), 2)
        # A delivered prefix proves progress even if the first yield spans frames.
        assert _asgi_prefix(sent[1:], first_chunk, last_more=True)
        assert activity == []
        release_second.set()
        await asyncio.wait_for(task, 2)
        assert attempts == sent
        assert b"".join(_asgi_chunks(sent[1:])) == first_chunk + b"data: world\n\n"
        assert activity == ["close"]
        assert receive.calls == 0
        _assert_body_consumed(response)
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await producer.aclose()


@http_test
async def test_asgi_pending_send_does_not_drain_ready_producer():
    """WEBEVEL-RESP-004/005: a blocked send must limit producer advancement."""
    chunks = [b"x"] * 64
    pulled, sent = [], []
    first_payload = True

    async def stream():
        for chunk in chunks:
            pulled.append(chunk)
            yield chunk

    async def send(message):
        nonlocal first_payload
        if first_payload and message["type"] == "http.response.body" and message.get("body"):
            first_payload = False
            # Give a concurrent reader a turn while the server is still accepting this send.
            await asyncio.sleep(0)
            assert len(pulled) < len(chunks)

    response = Response()
    response.body_io.stream = stream()
    await asyncio.wait_for(_record_asgi_attempts(response, [], sent=sent, send=send), 2)
    assert_asgi_start(sent[0])
    assert b"".join(_asgi_chunks(sent[1:])) == b"".join(chunks)


@pytest.mark.parametrize("values, producer_fails, close_fails, pulls, emitted", [
    pytest.param([b"first", 42], False, False, 2, b"first", id="invalid-lazy-chunk"),
    pytest.param([], True, False, 1, None, id="producer-error"),
    pytest.param([], True, True, 1, None, id="producer-and-close-error"),
    pytest.param([b"first"], False, True, 2, b"first", id="close-error-only"),
])
@http_test
async def test_producer_failure_and_cleanup(proto, values, producer_fails, close_fails, pulls, emitted):
    """WEBEVEL-RESP-002/005: closure before fallback, with original errors preserved."""
    primary = LookupError("producer failed") if producer_fails else None
    cleanup = RuntimeError("close failed") if close_fails else None
    starts, sent, activity = [], [], []
    response = Response()
    response.body_io.stream = _producer(proto, [primary] if producer_fails else values, activity, cleanup)
    expected_error = primary if producer_fails else cleanup
    error_type = type(expected_error) if expected_error is not None else TypeError
    expected_activity = ["pull"] * pulls + ["close"]
    if proto == "wsgi":
        iterable = None
        iteration_error = close_error = None
        cleanup_only = close_fails and not producer_fails
        try:
            iterable = response(wsgi_environ(), _start_response(starts))
            sent.extend(_wsgi_chunks(iterable, starts))
        except Exception as error:
            iteration_error = error
            if not cleanup_only:
                assert activity == expected_activity, "producer must close before the error escapes"
        finally:
            if iterable is not None:
                try:
                    iterable.close()
                except Exception as error:
                    close_error = error
        # Server close can surface a cleanup-only error, but cannot stand in for an iteration error.
        observed_error = iteration_error
        if cleanup_only and iteration_error is None:
            observed_error = close_error
        assert isinstance(observed_error, error_type), observed_error
        assert close_error is None or (cleanup_only and iteration_error is None), close_error
        delivered = b"".join(sent)
        if iteration_error is None:
            assert delivered == emitted
        else:
            assert (emitted or b"").startswith(delivered)
        assert len(starts) <= 1
        if starts and emitted is not None:
            assert starts[0][0] == "200 OK"
    else:
        with pytest.raises(error_type) as caught:
            await _record_asgi_attempts(response, sent)
        observed_error = caught.value
        if emitted is None:
            if sent:
                start, *events = sent
                assert_asgi_start(start)
                _asgi_prefix(events, b"", last_more=True)
        else:
            if not close_fails:
                assert type(caught.value) is TypeError
            if sent:
                start, *events = sent
                assert_asgi_start(start)
                # Cleanup alone can fail before or after the terminal event.
                _asgi_prefix(events, emitted, last_more=None if close_fails else True)
    assert activity == expected_activity
    if expected_error is not None:
        assert observed_error is expected_error
    _assert_body_consumed(response)


@pytest.mark.parametrize("close_fails", [False, True], ids=["close-ok", "close-error"])
@pytest.mark.parametrize("at", ["start", "second-body", "terminal-body"])
@http_test
async def test_asgi_failed_send_preserves_oserror_and_closes(at, close_fails):
    """WEBEVEL-RESP-005, unlike Starlette tests/test_responses.py::
    test_streaming_response_on_client_disconnects: no error translation or caller aclose.
    """
    primary = OSError("send failed")
    cleanup = RuntimeError("close failed") if close_fails else None
    activity, sent, attempts = [], [], []
    payload_acknowledged = False
    failed_attempt, pulls_at_failure = None, None
    receive = asgi_receive([], disconnect=True)
    # Only the terminal-send scenario needs the source to run out of bytes.
    values = [b"first", b"second"] if at == "terminal-body" else chain([b"first"], repeat(b"second"))
    producer = _producer("asgi", values, activity, cleanup)

    class LiveProducer:
        def __aiter__(self):
            return self

        async def __anext__(self):
            # Keep the timeout effective even if the emitter tries to drain the source.
            await asyncio.sleep(0)
            return await anext(producer)

        async def aclose(self):
            await producer.aclose()

    response = Response()
    response.body_io.stream = LiveProducer()

    async def send(message):
        nonlocal failed_attempt, pulls_at_failure, payload_acknowledged
        is_body = message.get("type") == "http.response.body"
        terminal = is_body and message.get("more_body", False) is False
        if failed_attempt is None and (at == "start" or (at == "second-body" and payload_acknowledged)
                                       or (at == "terminal-body" and terminal)):
            failed_attempt, pulls_at_failure = len(attempts), activity.copy()
            raise primary
        body = message.get("body", b"")
        if is_body and isinstance(body, bytes) and body:
            payload_acknowledged = True

    with pytest.raises(OSError) as caught:
        await asyncio.wait_for(_record_asgi_attempts(response, attempts, receive=receive,
                                                     sent=sent, send=send), 2)
    assert caught.value is primary
    assert receive.calls == 0
    assert len(attempts) == failed_attempt
    assert sent == attempts[:-1]
    if at == "terminal-body":
        assert activity.count("close") == 1
    else:
        assert "close" not in pulls_at_failure and activity == pulls_at_failure + ["close"]
    start, *events = attempts
    assert_asgi_start(start)
    assert start["status"] == 200
    if at == "start":
        assert not events
    elif at == "terminal-body":
        assert payload_acknowledged
        assert b"".join(_asgi_chunks(events)) == b"firstsecond"
        _assert_body_consumed(response)
    else:
        assert pulls_at_failure
        pulled = b"first" + b"second" * (len(pulls_at_failure) - 1)
        assert _asgi_prefix(events[:-1], pulled, last_more=True)
        _asgi_prefix(events, pulled, last_more=True)
        _assert_body_consumed(response)


@http_test
async def test_asgi_status_error_closes_unstarted_producer():
    primary = LookupError("status unavailable")
    attempts, activity = [], []

    class UnavailableStatus(Response):
        @property
        def status_code(self):
            raise primary

    response = UnavailableStatus()
    response.body_io.stream = _producer("asgi", [b"unused"], activity, RuntimeError("close failed"))
    with pytest.raises(LookupError) as caught:
        await _record_asgi_attempts(response, attempts)
    assert caught.value is primary
    assert attempts == []
    assert activity == ["close"]


@http_test
async def test_asgi_cancelled_send_closes_and_keeps_cancellation():
    """WEBEVEL-RESP-005: late cleanup failure must not mask cancellation."""
    sending, blocked = asyncio.Event(), asyncio.Event()
    activity, sent, attempts, cancelled_in_send = [], [], [], []
    blocked_attempt, pulls_while_blocked = None, None
    response = Response()
    response.body_io.stream = _producer("asgi", [b"first", b"unread"], activity,
                                        RuntimeError("close failed"))

    async def send(message):
        nonlocal blocked_attempt, pulls_while_blocked
        body = message.get("body", b"")
        if (message.get("type") == "http.response.body" and
                (not isinstance(body, bytes) or body) and not sending.is_set()):
            blocked_attempt, pulls_while_blocked = len(attempts), activity.copy()
            sending.set()
            try:
                await blocked.wait()
            except asyncio.CancelledError as error:
                cancelled_in_send.append(error)
                raise

    async def emit():
        # Observe the error before the asyncio task boundary can replace it.
        with pytest.raises(asyncio.CancelledError) as caught:
            await _record_asgi_attempts(response, attempts, sent=sent, send=send)
        assert len(cancelled_in_send) == 1 and caught.value is cancelled_in_send[0]

    task = asyncio.create_task(emit())
    try:
        await asyncio.wait_for(sending.wait(), 2)
        task.cancel()
        await asyncio.wait_for(task, 2)
        assert len(attempts) == blocked_attempt
        assert sent == attempts[:-1]
        assert "close" not in pulls_while_blocked and activity == pulls_while_blocked + ["close"]
        start, *events = attempts
        assert_asgi_start(start)
        assert _asgi_prefix(events, b"firstunread")
        _assert_body_consumed(response)
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@http_test
async def test_asgi_cancelled_pull_closes_and_keeps_cancellation():
    """WEBEVEL-RESP-005: cancellation while awaiting producer data closes it."""
    pulling, blocked = asyncio.Event(), asyncio.Event()
    cancelled_in_pull, closes, attempts = [], [], []

    class PausedProducer:
        first = True

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self.first:
                self.first = False
                return b"first"
            pulling.set()
            try:
                await blocked.wait()
            except asyncio.CancelledError as error:
                cancelled_in_pull.append(error)
                raise

        async def aclose(self):
            closes.append("started")
            await asyncio.sleep(0)
            closes.append("finished")

    response = Response()
    response.body_io.stream = PausedProducer()

    async def emit():
        # Observe the error before the asyncio task boundary can replace it.
        with pytest.raises(asyncio.CancelledError) as caught:
            await _record_asgi_attempts(response, attempts)
        assert len(cancelled_in_pull) == 1 and caught.value is cancelled_in_pull[0]
        assert closes == ["started", "finished"]

    task = asyncio.create_task(emit())
    try:
        # Gate on the pull, not the wire: the first chunk may still be in lookahead.
        await asyncio.wait_for(pulling.wait(), 2)
        assert not closes
        task.cancel()
        await asyncio.wait_for(task, 2)
        assert all(event.get("more_body", False) is True for event in attempts
                   if event.get("type") == "http.response.body"), attempts
        _assert_body_consumed(response)
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@http_test
async def test_shared_starlette_empty_204_response(pytestconfig):
    """Starlette tests/test_responses.py::test_empty_204_response (length assertion)."""
    if pytestconfig.getoption("--upstream"):
        from starlette.responses import Response as StarletteResponse

        app = StarletteResponse(status_code=204)
    else:
        app = Response(status=204).asgi
    start, *events = await capture_asgi(app, asgi_http_scope(), asgi_receive([]))
    assert_asgi_start(start)
    assert start["status"] == 204
    assert b"content-length" not in [name for name, _ in start["headers"]]
    assert b"".join(_asgi_chunks(events)) == b""


@pytest.mark.parametrize("length", [pytest.param(None, id="unknown"), pytest.param("10", id="explicit")])
@http_test
async def test_shared_starlette_streaming_response_size(pytestconfig, length):
    """Starlette tests/test_responses.py::test_streaming_response_{unknown,known}_size.

    WEBEVEL-RESP-002 requires an async producer on ASGI, not Starlette's sync offload.
    """
    async def chunks():
        yield "hello"
        yield "world"

    headers = {} if length is None else {"Content-Length": length}
    if pytestconfig.getoption("--upstream"):
        from starlette.responses import StreamingResponse

        app = StreamingResponse(chunks(), headers=headers)
    else:
        response = Response()
        response.body_io.stream = chunks()
        if length is not None:
            response.headers["Content-Length"] = length
        app = response.asgi
    start, *events = await capture_asgi(app, asgi_http_scope(), asgi_receive([]))
    assert_asgi_start(start)
    _assert_wire_length("asgi", start["headers"], length)
    assert b"".join(_asgi_chunks(events)) == b"helloworld"


@pytest.mark.parametrize("kind, expected", [("generator", "1, 2, 3, 4, 5"),
                                            ("iterator", "12345"), ("iterable", "12345")])
@http_test
async def test_shared_starlette_streaming_response_text(pytestconfig, kind, expected):
    """Starlette tests/test_responses.py::test_streaming_response and its
    _custom_iterator/_custom_iterable variants, without background tasks.
    """
    async def numbers():
        for i in range(1, 6):
            yield str(i)
            if kind == "generator" and i < 5:
                yield ", "

    class CustomIterable:
        def __aiter__(self):
            return numbers()

    class CustomIterator:
        def __aiter__(self):
            return self

        async def __anext__(self):
            return await anext(generator)

    generator = numbers()
    producer = {"generator": generator, "iterable": CustomIterable(),
                "iterator": CustomIterator()}[kind]
    if pytestconfig.getoption("--upstream"):
        from starlette.responses import StreamingResponse

        app = StreamingResponse(producer, media_type="text/plain")
    else:
        response = Response(content_type="text/plain")
        response.body_io.stream = producer
        app = response.asgi
    start, *events = await capture_asgi(app, asgi_http_scope(), asgi_receive([]))
    assert_asgi_start(start)
    assert b"".join(_asgi_chunks(events)).decode("utf-8") == expected


@pytest.mark.parametrize("method, expected", [pytest.param("HEAD", b"", id="head"),
                                              pytest.param("GET", b"x" * 10, id="get")])
def test_shared_webob_content_length(pytestconfig, method, expected):
    """WebOb tests/test_response.py::test_content_length, the ordinary HEAD/GET fragments.

    WEBEVEL-RESP-002/003 replace legacy app_iter length checks; WEBEVEL-CORE-003
    excludes conditional range handling. No upstream module hooks or get_response.
    """
    if pytestconfig.getoption("--upstream"):
        from webob import Response as WebObResponse

        response = WebObResponse("x" * 10, content_length=10)
    else:
        response = Response("x" * 10, headers={"Content-Length": "10"})
    [(status, headers)], chunks = capture_wsgi_response(response, wsgi_environ(method=method))
    assert status == "200 OK"
    _assert_wire_length("wsgi", headers, "10")
    assert b"".join(chunks) == expected


def test_shared_webob_head_closes(pytestconfig):
    """WebOb tests/test_response.py::test_HEAD_closes, without get_response or hooks."""
    producer = BytesIO(b"foo")
    try:
        if pytestconfig.getoption("--upstream"):
            from webob import Response as WebObResponse

            response = WebObResponse(app_iter=producer)
        else:
            response = Response()
            response.body_io.stream = producer
        [(status, _)], chunks = capture_wsgi_response(response, wsgi_environ(method="HEAD"))
        assert status == "200 OK"
        assert b"".join(chunks) == b""
        assert producer.closed
    finally:
        producer.close()


def _assert_body_consumed(response):
    # Keep lifecycle failures distinct from failures of the post-emission body API.
    from webevel.exc import BodyConsumedError

    assert response.body_io.is_consumed
    with pytest.raises(BodyConsumedError):
        _ = response.body


async def _emit(proto, response, method, status, code):
    if proto == "wsgi":
        [(actual, headers)], chunks = capture_wsgi_response(response, wsgi_environ(method=method))
        assert actual == status
        return headers, chunks
    start, *events = await capture_asgi(response.asgi, asgi_http_scope(method=method), asgi_receive([]))
    assert_asgi_start(start)
    assert start["status"] == code
    return start["headers"], _asgi_chunks(events)


def _assert_wire_length(proto, headers, length):
    if proto == "wsgi":
        assert [value for name, value in headers if name.lower() == "content-length"] == (
            [] if length is None else [length])
    else:
        assert [value for name, value in headers if name == b"content-length"] == (
            [] if length is None else [length.encode("ascii")])


def _asgi_prefix(events, payload, *, last_more=None):
    delivered = b"".join(_asgi_chunks(events, last_more=last_more))
    if events and not events[-1].get("more_body", False):
        assert delivered == payload
    else:
        assert payload.startswith(delivered)
    return delivered


def _asgi_chunks(events, *, last_more=False):
    # An aborted response may leave only a prefix, or cleanup may fail after completion.
    assert events or last_more is not False
    return [_assert_body_event(event, more=True if i < len(events) - 1 else last_more)
            for i, event in enumerate(events)]


def _assert_body_event(event, *, more):
    assert event.get("type") == "http.response.body", event
    chunk = event.get("body", b"")
    assert isinstance(chunk, bytes)
    more_body = event.get("more_body", False)
    assert isinstance(more_body, bool) and (more is None or more_body is more)
    return chunk


async def _attempt(proto, response, starts, sent, *, method="GET"):
    if proto == "wsgi":
        iterable = response(wsgi_environ(method=method), _start_response(starts))
        # Check the protocol without calling it: the emitter may reject during iteration.
        assert (callable(getattr(type(iterable), "__iter__", None)) or
                callable(getattr(type(iterable), "__getitem__", None))), "WSGI must return a synchronous iterable"
        try:
            sent.extend(_wsgi_chunks(iterable, starts))
        finally:
            # Server cleanup must not satisfy the expected emitter rejection.
            try:
                if hasattr(iterable, "close"):
                    iterable.close()
            except Exception as error:
                pytest.fail(f"Unexpected WSGI server cleanup failure: {error!r}")
    else:
        await _record_asgi_attempts(response, sent, method=method)


async def _record_asgi_attempts(response, attempts, *, receive=None, sent=None, send=None, method="GET"):
    async def capture(message):
        # Snapshot wire fields before reuse; a malformed event must not supply the emitter's error.
        snapshot = {"invalid": "expected an ASGI message dictionary"}
        if isinstance(message, dict):
            snapshot = dict.copy(message)
            if "headers" in snapshot:
                try:
                    snapshot["headers"] = tuple((name, value) for name, value in snapshot["headers"])
                except (TypeError, ValueError) as error:
                    snapshot = {"invalid": error}
        attempts.append(snapshot)
        if send is not None:
            await send(snapshot)
            sent.append(snapshot)

    await response.asgi(asgi_http_scope(method=method), asgi_receive([]) if receive is None else receive, capture)


def _wsgi_chunks(iterable, starts):
    for chunk in iterable:
        assert len(starts) == 1, "start_response must be called exactly once before yielding a chunk"
        assert isinstance(chunk, bytes)
        yield chunk
    assert len(starts) == 1, "start_response must be called exactly once before exhaustion"


def _start_response(starts):
    def start_response(status, headers, exc_info=None):
        assert type(headers) is list, headers
        assert all(type(pair) is tuple and len(pair) == 2 and
                   all(type(field) is str for field in pair) for pair in headers), headers
        starts.append((status, headers.copy()))

    return start_response


def _producer(proto, values, activity, close_error=None):
    """A caller-owned iterator whose close is observable even before the first pull."""
    class SyncProducer:
        def __iter__(self):
            return self

        def __next__(self):
            activity.append("pull")
            value = next(source)
            if isinstance(value, Exception):
                raise value
            return value

        def close(self):
            activity.append("close")
            if close_error is not None:
                raise close_error

    class AsyncProducer:
        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(sync_producer)
            except StopIteration:
                raise StopAsyncIteration from None

        async def aclose(self):
            sync_producer.close()

    source = iter(values)
    sync_producer = SyncProducer()
    return sync_producer if proto == "wsgi" else AsyncProducer()
