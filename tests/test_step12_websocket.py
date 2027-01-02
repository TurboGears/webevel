"""Public WebSocket lifecycles; see step12-provenance.md for BSD-licensed sources."""
import asyncio
import json

import pytest

from conftest import capture_asgi, construct_asgi_request, http_test, make_request

_CONNECT = {"type": "websocket.connect"}
_DENIAL_EXTENSION = {"websocket.http.response": {}}
_PEER_CLOSE = {"type": "websocket.disconnect", "code": 1001, "reason": "Going Away"}
_PENDING = (False, False, False)
_OPEN = (True, True, False)
_UNACCEPTED_CLOSED = (False, False, True)
_ACCEPTED_CLOSED = (True, False, True)


@http_test
async def test_http_connect_does_not_create_websocket(proto):
    async with make_request(proto, method="CONNECT") as (request, _):
        assert request.method == "CONNECT"
        assert request.websocket is None


@pytest.mark.parametrize("host, origin, port", [
    pytest.param("testserver", "ws://testserver", "80", id="default-port"),
    pytest.param("example.com:123", "ws://example.com:123", "123", id="explicit-port"),
])
@http_test
async def test_shared_websocket_handshake_metadata(pytestconfig, host, origin, port):
    upstream = pytestconfig.getoption("--upstream")
    scope = _scope(path="/123", query_string=b"a=abc&b=456&a=again", headers=[
        (b"host", host.encode("ascii")), (b"cookie", b"session=abc"),
        (b"sec-websocket-version", b"13"), (b"x-handshake", b"present"),
    ])

    async def case(request, socket, received, sent):
        if upstream:
            url, query, all_values = str(socket.url), socket.query_params.getlist, socket.query_params
            assert socket.url.port == (None if port == "80" else 123)
        else:
            url, query, all_values = request.url, request.GET.getall, request.GET
            assert request.host_port == port
            assert request.path_info == "/123"
            assert (request.remote_addr, request.client_addr) == ("192.0.2.1", "192.0.2.1")
            assert (request.server_name, request.server_port) == ("backend", 8000)
        assert url == f"{origin}/123?a=abc&b=456&a=again"
        assert query("a") == ["abc", "again"] and all_values["b"] == "456"
        headers = request.headers
        assert len(headers) == 4
        assert headers["Host"] == host
        assert headers["Cookie"] == "session=abc"
        assert headers["Sec-WebSocket-Version"] == "13"
        assert headers["X-Handshake"] == "present"
        assert request.cookies == {"session": "abc"}
        assert received == sent == []

    await _drive(case, scope=scope, upstream=upstream, incoming=())


@pytest.mark.parametrize("fields, method, version, scheme, port", [
    pytest.param({}, "GET", "HTTP/1.1", "ws", 80, id="absent-version"),
    pytest.param({"http_version": "1.1"}, "GET", "HTTP/1.1", "wss", 443, id="http11"),
    pytest.param({"http_version": "2"}, "CONNECT", "HTTP/2", "wss", 443, id="http2"),
    pytest.param({"http_version": "3"}, "CONNECT", "HTTP/3", "wss", 443, id="http3"),
    pytest.param({"http_version": "2", "method": "POST"}, "POST", "HTTP/2", "wss", 443,
                 id="reported-method"),
])
@http_test
async def test_pending_handshake_uses_http_metadata_without_a_body(fields, method, version, scheme, port):
    from webevel import WebSocket
    from webevel.exc import WebSocketDisconnect

    scope = _scope(**fields, scheme=scheme, server=None, path="/mount/echo", root_path="/mount",
                   query_string=b"q=1&q=2", headers=[
                       (b"content-type", b"application/x-www-form-urlencoded"),
                   ])
    if "http_version" not in fields:
        del scope["http_version"]

    async def case(request, socket, received, sent):
        assert isinstance(socket, WebSocket)
        assert request.websocket is socket
        _assert_flags(socket, _PENDING)
        assert (socket.close_code, socket.close_reason, socket.subprotocol) == (None, None, None)
        assert (request.method, request.http_version, request.scheme) == (method, version, scheme)
        assert (request.script_name, request.path_info, request.path) == ("/mount", "/echo", "/mount/echo")
        assert (request.host, request.host_port, request.host_url) == (
            f"localhost:{port}", str(port), f"{scheme}://localhost",
        )
        assert (request.server_name, request.server_port) == ("localhost", port)
        assert "Host" not in request.headers
        assert request.url == f"{scheme}://localhost/mount/echo?q=1&q=2"
        assert list(request.POST.items()) == []
        assert list(request.params.items()) == list(request.GET.items()) == [("q", "1"), ("q", "2")]
        assert await request.read_params() is None
        with pytest.raises(RuntimeError) as caught:
            _ = request.body
        assert not isinstance(caught.value, WebSocketDisconnect)
        with pytest.raises(RuntimeError) as caught:
            await request.body_io.fill()
        assert not isinstance(caught.value, WebSocketDisconnect)
        for name in ("environ", "scope", "receive", "send"):
            assert not hasattr(request, name)
        with pytest.raises(TypeError):
            request["type"]
        assert received == sent == []

    await _drive(case, scope=scope, incoming=())


@pytest.mark.parametrize("state_kind", ["absent", "empty", "supplied"])
@http_test
async def test_handshake_state_shares_the_supplied_dictionary(state_kind):
    initial = {"user": "a"} if state_kind == "supplied" else {}
    scope = _scope() if state_kind == "absent" else _scope(state=initial.copy())
    supplied = scope.get("state")

    async def case(request, _, received, sent):
        assert received == sent == []
        assert request.state is scope["state"]
        if supplied is not None:
            assert request.state is supplied
        assert request.state == initial
        request.state["user"] = "b"
        assert scope["state"]["user"] == "b"
        scope["state"]["user"] = "c"
        assert request.state["user"] == "c"

    await _drive(case, scope=scope, incoming=())
    if state_kind == "absent":
        first_state, scope = scope["state"], _scope()
        await _drive(case, scope=scope, incoming=())
        assert scope["state"] is not first_state


@pytest.mark.parametrize("with_headers", [False, True], ids=["no-headers", "mapping"])
@http_test
async def test_shared_websocket_accept_headers(pytestconfig, with_headers):
    upstream = pytestconfig.getoption("--upstream")
    expected = ((b"additional", b"header"),) if with_headers else ()
    mapping = {"Additional": "header"}

    async def case(_, socket, received, sent):
        if not upstream:
            _assert_flags(socket, _PENDING)
        if with_headers:
            result = await socket.accept(headers=expected if upstream else mapping)
            if not upstream:
                assert mapping == {"Additional": "header"}
        else:
            result = await socket.accept()
        assert result is None
        assert received == [_CONNECT]
        _assert_accept(sent, headers=expected)
        if not upstream:
            _assert_flags(socket, _OPEN)
            assert (socket.close_code, socket.close_reason) == (None, None)

    await _drive(case, scope=_scope(asgi={"version": "3.0", "spec_version": "2.1"}), upstream=upstream)


@pytest.mark.parametrize("spec_version", [None, "2.0", "2.1", "2.5"],
                         ids=["unspecified", "2.0", "2.1", "2.5"])
@http_test
async def test_accept_filters_response_headers_without_mutating_them(spec_version):
    from webevel import Response

    asgi = {"version": "3.0"}
    if spec_version is not None:
        asgi["spec_version"] = spec_version

    async def case(_, socket, received, sent):
        response = Response(b"not a handshake body", status=418, headerlist=[
            ("X-First", "one"), ("SEt-Cookie", "a=1"), ("Content-Type", "text/plain"),
            ("CoNtEnT-LenGTh", "20"), ("cOnTeNt-Language", "en"),
            ("sEc-WebSocket-Protocol", "do-not-copy"), ("SEC-WebSocket-Extensions", "do-not-copy"),
            ("CoNnEcTiOn", "X-Hop, X-Also-Hop"), ("x-HOP", "one"), ("x-ALso-hop", "two"),
            ("UpGrAdE", "websocket"), ("Transfer-Encoding", "chunked"), ("KEEP-Alive", "timeout=5"),
            ("Proxy-Connection", "keep-alive"), ("tE", "trailers"), ("TrAiLeR", "X-Trailer"),
            ("set-cookie", "b=2"), ("X-First", "two"),
        ])
        original = list(response.headerlist)
        assert await socket.accept(headers=response.headers) is None
        assert list(response.headerlist) == original
        assert response.headers.getall("Set-Cookie") == ["a=1", "b=2"]
        assert response.status_code == 418 and response.body == b"not a handshake body"
        assert received == [_CONNECT]
        expected = ((b"x-first", b"one"), (b"set-cookie", b"a=1"),
                    (b"set-cookie", b"b=2"), (b"x-first", b"two"))
        supports_headers = spec_version not in (None, "2.0")
        _assert_accept(sent, headers=expected if supports_headers else ())
        assert ("headers" in sent[0]) is supports_headers
        _assert_flags(socket, _OPEN)

    await _drive(case, scope=_scope(asgi=asgi))


@http_test
async def test_shared_websocket_subprotocol(pytestconfig):
    upstream = pytestconfig.getoption("--upstream")

    async def case(_, socket, received, sent):
        offers = socket["subprotocols"] if upstream else socket.subprotocols
        assert list(offers) == ["soap", "wamp"]
        if upstream:
            result = await socket.accept(subprotocol="wamp")
        else:
            assert socket.subprotocol is None
            result = await socket.accept(subprotocols=["WAMP", "wamp", "soap"])
            assert socket.subprotocol == "wamp"
            _assert_flags(socket, _OPEN)
        assert result is None
        assert received == [_CONNECT]
        _assert_accept(sent, subprotocol="wamp")
        if not upstream:
            assert "headers" not in sent[0]

    # Starlette always sends accept headers; only the target exercises omission at 2.0.
    scope = _scope(asgi={"version": "3.0", "spec_version": "2.1" if upstream else "2.0"},
                   subprotocols=["soap", "wamp"])
    await _drive(case, scope=scope, upstream=upstream)


@http_test
async def test_subprotocol_selection_changes_with_server_preference_order():
    async def case(_, socket, received, sent):
        assert await socket.accept(subprotocols=["soap", "wamp", "WAMP"]) is None
        assert received == [_CONNECT]
        _assert_accept(sent, subprotocol="soap")
        assert "headers" not in sent[0]
        assert socket.subprotocol == "soap"
        _assert_flags(socket, _OPEN)

    await _drive(case, scope=_scope(subprotocols=["soap", "wamp"]))


@pytest.mark.parametrize("preferences", [[], ["WAMP", "other"], None], ids=["empty", "no-match", "forbidden"])
@pytest.mark.parametrize("extension", [False, True], ids=["fallback", "extension"])
@http_test
async def test_failed_negotiation_uses_forbidden_denial(preferences, extension):
    from webevel.exc import HTTPForbidden

    async def case(_, socket, received, sent):
        _assert_flags(socket, _PENDING)
        if preferences is None:
            await socket.reject(HTTPForbidden())
        else:
            assert await socket.accept(subprotocols=preferences) is None
        assert received == [_CONNECT]
        if extension:
            assert _assert_denial(sent, 403) == b"403 Forbidden"
            assert (b"content-type", b"text/plain; charset=UTF-8") in sent[0]["headers"]
        else:
            _assert_fallback(sent)
        await _assert_terminal_denial(socket, received, sent)

    scope = _scope(subprotocols=["soap", "wamp"])
    if extension:
        scope["extensions"] = _DENIAL_EXTENSION
    await _drive(case, scope=scope)


@http_test
async def test_bare_accept_with_offers_selects_nothing():
    async def case(_, socket, received, sent):
        assert list(socket.subprotocols) == ["soap", "wamp"]
        assert await socket.accept() is None
        assert received == [_CONNECT]
        _assert_accept(sent)
        assert "headers" not in sent[0]
        _assert_flags(socket, _OPEN)
        assert socket.subprotocol is None

    await _drive(case, scope=_scope(subprotocols=["soap", "wamp"]))


@pytest.mark.parametrize("operation", ["accept", "reject"])
@http_test
async def test_peer_disconnect_before_connect(operation):
    from webevel.exc import HTTPForbidden, WebSocketDisconnect

    async def case(_, socket, received, sent):
        _assert_flags(socket, _PENDING)
        with pytest.raises(WebSocketDisconnect) as caught:
            if operation == "accept":
                await socket.accept()
            else:
                await socket.reject(HTTPForbidden())
        assert (caught.value.code, caught.value.reason) == (1001, "Going Away")
        assert received == [_PEER_CLOSE] and sent == []
        await _assert_disconnected(socket, WebSocketDisconnect, (1001, "Going Away"),
                                   _UNACCEPTED_CLOSED, received, sent)

    await _drive(case, scope=_scope(asgi={"version": "3.0", "spec_version": "2.5"},
                                  extensions=_DENIAL_EXTENSION), incoming=(_PEER_CLOSE,))


@pytest.mark.parametrize("streamed", [False, True], ids=["materialized", "streamed"])
@http_test
async def test_shared_websocket_extension_denial(pytestconfig, streamed):
    upstream = pytestconfig.getoption("--upstream")
    status, payload = (403, b"helloworld") if streamed else (404, b"foo")
    activity = []
    first_body = asyncio.Event()

    async def content():
        try:
            yield b"he"
            yield b"llo"
            # Allow lookahead, but require delivery before the rest of the stream is available.
            await first_body.wait()
            yield b"world"
        finally:
            activity.append("close")

    async def send(message):
        if streamed and message["type"] == "websocket.http.response.body" and message.get("body"):
            if not first_body.is_set():
                assert b"hello".startswith(message["body"])
                first_body.set()

    async def case(_, socket, received, sent):
        if upstream:
            from starlette.responses import Response, StreamingResponse

            response = (StreamingResponse(content(), status_code=status, headers={"foo": "bar"})
                        if streamed else Response(payload, status_code=status, headers={"foo": "bar"}))
            assert await socket.receive() == _CONNECT
            await socket.send_denial_response(response)
        else:
            from webevel import Response

            response = Response(status=status, headers={"foo": "bar"}, content_type=None)
            close_calls = []
            if streamed:
                source = content()

                class Stream:
                    def __aiter__(self):
                        return self

                    async def __anext__(self):
                        return await anext(source)

                    async def aclose(self):
                        close_calls.append("close")
                        await source.aclose()

                response.body_io.stream = Stream()
            else:
                response.body = payload
            assert received == sent == []
            await socket.reject(response)
            if streamed:
                assert close_calls == ["close"]
            _assert_flags(socket, _UNACCEPTED_CLOSED)
            assert (socket.subprotocol, socket.close_code, socket.close_reason) == (None, None, None)
        assert received == [_CONNECT]
        assert _assert_denial(sent, status) == payload
        assert (b"foo", b"bar") in sent[0]["headers"]
        lengths = [value for name, value in sent[0]["headers"] if name == b"content-length"]
        assert lengths == ([] if streamed else [b"3"])
        if streamed:
            assert activity == ["close"]

    await asyncio.wait_for(_drive(case, scope=_scope(extensions=_DENIAL_EXTENSION),
                                  upstream=upstream, send=send), 2)


@pytest.mark.parametrize("extension", [False, True], ids=["fallback", "extension"])
@http_test
async def test_caught_http_exception_is_passed_to_reject(extension):
    from webevel.exc import HTTPException, HTTPUnauthorized

    async def case(_, socket, received, sent):
        try:
            raise HTTPUnauthorized(body=b"denied", headers=[
                ("X-First", "one"), ("Set-Cookie", "a=1"), ("Set-Cookie", "b=2"), ("X-Last", "two"),
            ])
        except HTTPException as response:
            await socket.reject(response)
        assert received == [_CONNECT]
        if extension:
            assert _assert_denial(sent, 401) == b"denied"
            assert [pair for pair in sent[0]["headers"] if pair[0] in {b"x-first", b"set-cookie", b"x-last"}] == [
                (b"x-first", b"one"), (b"set-cookie", b"a=1"), (b"set-cookie", b"b=2"), (b"x-last", b"two"),
            ]
        else:
            _assert_fallback(sent)
        _assert_flags(socket, _UNACCEPTED_CLOSED)
        assert (socket.subprotocol, socket.close_code, socket.close_reason) == (None, None, None)

    await _drive(case, scope=_scope(extensions=_DENIAL_EXTENSION) if extension else None)


@http_test
async def test_fallback_denial_closes_unused_producer():
    from webevel import Response

    activity = []

    async def case(_, socket, received, sent):
        response = Response(status=401, content_type=None)
        response.body_io.stream = _DenialProducer(activity)
        await socket.reject(response)
        assert received == [_CONNECT]
        _assert_fallback(sent)
        assert activity == ["close"]
        _assert_flags(socket, _UNACCEPTED_CLOSED)
        assert (socket.subprotocol, socket.close_code, socket.close_reason) == (None, None, None)

    await asyncio.wait_for(_drive(case), 5)


@http_test
async def test_denial_start_send_error_propagates_and_closes_producer():
    from webevel import Response

    activity, attempts = [], []
    error = OSError("denial start send failed")

    async def send(message):
        attempts.append(message)
        if message["type"] == "websocket.http.response.start":
            activity.append("fault")
            raise error

    async def case(_, socket, received, sent):
        response = Response(status=401, content_type=None)
        response.body_io.stream = _DenialProducer(activity)
        with pytest.raises(OSError) as caught:
            await socket.reject(response)
        assert caught.value is error
        assert received == [_CONNECT]
        # Allow lookahead before the start fails, but only cleanup afterward.
        assert activity == ["pull"] * activity.count("pull") + ["fault", "close"]
        assert len(attempts) == 1
        assert _assert_denial(attempts, 401, complete=False) == b""
        assert sent == []

    await asyncio.wait_for(_drive(case, scope=_scope(extensions=_DENIAL_EXTENSION), send=send), 5)


@http_test
async def test_denial_send_error_propagates_and_closes_producer():
    from webevel import Response

    activity, attempts = [], []
    error = OSError("send failed")
    producer = _DenialProducer(activity)

    async def send(message):
        activity.append("send")
        attempts.append(message)
        # Empty body events can precede the producer's first chunk.
        body = message.get("body", b"")
        if message["type"] == "websocket.http.response.body" and (not isinstance(body, bytes) or body):
            activity.append("fault")
            raise error

    async def case(_, socket, received, sent):
        response = Response(status=401, content_type=None)
        response.body_io.stream = producer
        with pytest.raises(OSError) as caught:
            await socket.reject(response)
        assert caught.value is error
        assert received == [_CONNECT]
        assert "pull" in activity
        assert activity[activity.index("fault") + 1:] == ["close"]
        assert activity.count("close") == 1
        assert sent and sent == attempts[:-1]
        payload = _assert_denial(attempts, 401, complete=False)
        assert (producer.chunk * activity.count("pull")).startswith(payload)
        await _assert_terminal_denial(socket, received, attempts)

    await asyncio.wait_for(_drive(case, scope=_scope(extensions=_DENIAL_EXTENSION), send=send), 5)


@http_test
async def test_denial_producer_error_propagates_and_closes_producer():
    from webevel import Response

    activity = []
    error = LookupError("producer failed")

    async def send(message):
        activity.append("send")

    async def case(_, socket, received, sent):
        response = Response(status=401, content_type=None)
        response.body_io.stream = _DenialProducer(activity, error=error)
        with pytest.raises(LookupError) as caught:
            await socket.reject(response)
        assert caught.value is error
        assert received == [_CONNECT]
        assert activity == ["send"] * len(sent) + ["pull", "close"]
        # Producer lookahead can fail before the denial starts.
        if sent:
            assert _assert_denial(sent, 401, complete=False) == b""
            await _assert_terminal_denial(socket, received, sent)

    await asyncio.wait_for(_drive(case, scope=_scope(extensions=_DENIAL_EXTENSION), send=send), 5)


@http_test
async def test_cancelling_denial_send_closes_producer_and_propagates():
    from webevel import Response

    activity, attempts = [], []
    send_waiting = asyncio.Event()
    producer = _DenialProducer(activity)

    async def send(message):
        activity.append("send")
        attempts.append(message)
        body = message.get("body", b"")
        if message["type"] == "websocket.http.response.body" and (not isinstance(body, bytes) or body):
            send_waiting.set()
            await asyncio.Future()

    async def case(_, socket, received, sent):
        response = Response(status=401, content_type=None)
        response.body_io.stream = producer

        async def reject():
            # Python 3.10 can lose the cancellation message across the task boundary.
            with pytest.raises(asyncio.CancelledError, match="denial cancelled"):
                await socket.reject(response)

        task = asyncio.create_task(reject())
        try:
            await asyncio.wait_for(send_waiting.wait(), 2)
            before_cancel = activity.copy()
            task.cancel("denial cancelled")
            await asyncio.wait_for(task, 2)
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert received == [_CONNECT]
        assert "pull" in before_cancel and "close" not in before_cancel
        assert activity == before_cancel + ["close"]
        assert sent and sent == attempts[:-1]
        payload = _assert_denial(attempts, 401, complete=False)
        assert (producer.chunk * before_cancel.count("pull")).startswith(payload)
        await _assert_terminal_denial(socket, received, attempts)

    await asyncio.wait_for(_drive(case, scope=_scope(extensions=_DENIAL_EXTENSION), send=send), 5)


@pytest.mark.parametrize("explicit_value, iterator_values, field, prefix", [
    pytest.param("Hello, world!", ("", "Another message"), "text", "Message was: ", id="text"),
    pytest.param(b"Hello, world!", (b"", b"Another message"), "bytes", b"Message was: ", id="bytes"),
    pytest.param("", ("Hello, world!", "Another message"), "text", "", id="empty-text"),
    pytest.param(b"", (b"Hello, world!", b"Another message"), "bytes", b"", id="empty-bytes"),
])
@http_test
async def test_shared_websocket_generic_exchange_and_iteration(pytestconfig, explicit_value, iterator_values,
                                                               field, prefix):
    upstream = pytestconfig.getoption("--upstream")
    incoming = (_CONNECT, _message(explicit_value), *map(_message, iterator_values), _PEER_CLOSE)

    async def case(_, socket, received, sent):
        await socket.accept()
        assert received == [_CONNECT]
        _assert_accept(sent)
        if upstream:
            receive = socket.receive_text if field == "text" else socket.receive_bytes
            send = socket.send_text if field == "text" else socket.send_bytes
            messages = socket.iter_text() if field == "text" else socket.iter_bytes()
        else:
            receive, send, messages = socket.receive, socket.send, socket
            for name in ("scope", "send_text", "send_bytes", "receive_text", "receive_bytes",
                         "iter_text", "iter_bytes", "iter_json"):
                assert not hasattr(socket, name)
            with pytest.raises(TypeError):
                socket["type"]
            _assert_flags(socket, _OPEN)
        message = await receive()
        assert type(message) is type(explicit_value) and message == explicit_value
        await send(prefix + message)
        assert received == list(incoming[:2])
        accept, echo = sent
        assert _payload(echo) == (field, prefix + explicit_value)
        if not upstream:
            _assert_flags(socket, _OPEN)
            assert (socket.close_code, socket.close_reason) == (None, None)
        iterator = aiter(messages)
        for reads, expected in enumerate(iterator_values, start=3):
            yielded = await anext(iterator)
            assert type(yielded) is type(expected) and yielded == expected
            assert received == list(incoming[:reads])
            assert sent == [accept, echo]
            if not upstream:
                _assert_flags(socket, _OPEN)
                assert (socket.close_code, socket.close_reason) == (None, None)
        with pytest.raises(StopAsyncIteration):
            await anext(iterator)
        assert received == list(incoming)
        assert sent == [accept, echo]
        if not upstream:
            _assert_flags(socket, _ACCEPTED_CLOSED)
            assert (socket.close_code, socket.close_reason) == (1001, "Going Away")

    await _drive(case, scope=_scope(asgi={"version": "3.0", "spec_version": "2.5"}),
                 incoming=incoming, upstream=upstream)


@http_test
async def test_shared_websocket_json_round_trip(pytestconfig):
    upstream = pytestconfig.getoption("--upstream")
    value = {"hello": "world", "test": "数据"}
    incoming = (_CONNECT, _message(json.dumps(value)))

    async def case(_, socket, received, sent):
        await socket.accept()
        data = await socket.receive_json()
        assert data == value
        await socket.send_json({"message": data})
        assert received == list(incoming)
        accept, reply = sent
        _assert_accept([accept])
        field, text = _payload(reply)
        assert field == "text"
        assert json.loads(text) == {"message": value}
        if not upstream:
            assert text == json.dumps({"message": value})
            _assert_flags(socket, _OPEN)

    scope = _scope(asgi={"version": "3.0", "spec_version": "2.1" if upstream else "2.0"})
    await _drive(case, scope=scope, upstream=upstream, incoming=incoming)


@pytest.mark.parametrize("invalid_event, error", [
    pytest.param({"type": "websocket.receive", "text": "Hello world"}, json.JSONDecodeError, id="malformed-text"),
    # An inactive text key could let json.loads(None) mimic binary rejection.
    pytest.param({"type": "websocket.receive", "bytes": b'{"test": "data"}'}, TypeError, id="binary-json"),
])
@http_test
async def test_receive_json_recovers_on_the_same_socket(invalid_event, error):
    recovery = (_CONNECT, invalid_event, {"type": "websocket.receive", "text": '{"test": "data"}'})
    exchange = (
        {"type": "websocket.receive", "text": "ping"},
        {"type": "websocket.receive", "bytes": b"\x00\xff"},
    ) if "bytes" in invalid_event else ()
    incoming = recovery + exchange

    async def case(_, socket, received, sent):
        await socket.accept()
        with pytest.raises(error):
            await socket.receive_json()
        _assert_flags(socket, _OPEN)
        assert (socket.close_code, socket.close_reason) == (None, None)
        assert received == list(incoming[:2])
        _assert_accept(sent)
        assert await socket.receive_json() == {"test": "data"}
        assert received == list(recovery)
        _assert_accept(sent)
        _assert_flags(socket, _OPEN)

        if exchange:
            echoes = [("text", "ping"), ("bytes", b"\x00\xff")]
            for count, (_, value) in enumerate(echoes, start=1):
                message = await socket.receive()
                assert type(message) is type(value) and message == value
                assert received == list(incoming[:len(recovery) + count])
                await socket.send(message)
                assert [_payload(event) for event in sent[1:]] == echoes[:count]
                _assert_flags(socket, _OPEN)
            assert received == list(incoming)
            assert (socket.close_code, socket.close_reason) == (None, None)

    await _drive(case, incoming=incoming)


@http_test
async def test_invalid_send_value_does_not_emit_or_close():
    async def case(_, socket, received, sent):
        await socket.accept()
        for value in (None, 42, bytearray(b"data"), {"type": "websocket.close"}):
            with pytest.raises(TypeError):
                await socket.send(value)
        assert received == [_CONNECT]
        _assert_accept(sent)
        _assert_flags(socket, _OPEN)

    await _drive(case)


@pytest.mark.parametrize("trigger", ["peer", "send-error"])
@http_test
async def test_shared_websocket_detected_disconnect(pytestconfig, trigger):
    upstream = pytestconfig.getoption("--upstream")
    incoming = (_CONNECT, _PEER_CLOSE) if trigger == "peer" else (_CONNECT,)
    expected = (1001, "Going Away") if trigger == "peer" else (1006, "")
    attempts = []

    async def send(message):
        attempts.append(message)
        if message["type"] == "websocket.send":
            raise OSError("peer left")

    async def case(_, socket, received, sent):
        if upstream:
            from starlette.websockets import WebSocketDisconnect

            receive, echo = socket.receive_text, socket.send_text
        else:
            from webevel.exc import WebSocketDisconnect

            receive, echo = socket.receive, socket.send
        await socket.accept()
        with pytest.raises(WebSocketDisconnect) as caught:
            if trigger == "peer":
                await receive()
            else:
                await echo("Hello, world!")
        assert (caught.value.code, caught.value.reason) == expected
        if not upstream:
            await _assert_disconnected(socket, WebSocketDisconnect, expected, _ACCEPTED_CLOSED, received, attempts)
        assert received == list(incoming)
        _assert_accept(sent)
        if trigger == "peer":
            assert attempts == sent
        else:
            assert len(attempts) == 2 and attempts[:1] == sent
            assert _payload(attempts[1]) == ("text", "Hello, world!")

    scope = _scope(asgi={"version": "3.0", "spec_version": "2.5" if trigger == "peer" else "2.4"})
    await _drive(case, scope=scope, upstream=upstream, incoming=incoming, send=send)


@pytest.mark.parametrize("disconnect, expected", [
    pytest.param({"type": "websocket.disconnect"}, (1005, ""), id="missing-code-and-reason"),
    pytest.param({"type": "websocket.disconnect", "code": 1000}, (1000, ""), id="missing-reason"),
])
@http_test
async def test_peer_disconnect_retains_default_metadata(disconnect, expected):
    from webevel.exc import WebSocketDisconnect

    async def case(_, socket, received, sent):
        await socket.accept()
        with pytest.raises(StopAsyncIteration):
            await anext(aiter(socket))
        await _assert_disconnected(socket, WebSocketDisconnect, expected, _ACCEPTED_CLOSED, received, sent)
        assert received == [_CONNECT, disconnect]
        _assert_accept(sent)

    await _drive(case, incoming=(_CONNECT, disconnect))


@pytest.mark.parametrize("operation", ["send", "iterate"])
@http_test
async def test_non_disconnect_failure_is_observable(operation):
    error = LookupError("unrelated failure")
    attempts = []

    async def send(message):
        attempts.append(message)
        if message["type"] == "websocket.send":
            raise error

    async def case(_, socket, received, sent):
        await socket.accept()
        with pytest.raises(LookupError) as caught:
            if operation == "send":
                await socket.send("hello")
            else:
                await anext(aiter(socket))
        assert caught.value is error
        assert socket.is_accepted is True
        assert socket.is_connected is True
        assert socket.is_closed is False
        assert (socket.close_code, socket.close_reason) == (None, None)
        _assert_accept(sent)
        if operation == "send":
            assert received == [_CONNECT]
            assert len(attempts) == 2 and _payload(attempts[1]) == ("text", "hello")
        else:
            assert received == [_CONNECT, error]
            assert attempts == sent

    await _drive(case, send=send, incoming=(_CONNECT,) if operation == "send" else (_CONNECT, error))


@http_test
async def test_shared_websocket_local_close(pytestconfig):
    upstream = pytestconfig.getoption("--upstream")

    async def case(_, socket, received, sent):
        await socket.accept()
        await socket.close(code=1001, reason="Going Away")
        with pytest.raises(RuntimeError) as caught:
            await socket.close()
        assert received == [_CONNECT]
        accept, close = sent
        _assert_accept([accept])
        _assert_close(close, 1001, reason="Going Away")
        if not upstream:
            from webevel.exc import WebSocketDisconnect

            assert not isinstance(caught.value, WebSocketDisconnect)
            _assert_flags(socket, _ACCEPTED_CLOSED)
            assert (socket.close_code, socket.close_reason) == (1001, "Going Away")

    await _drive(case, scope=_scope(asgi={"version": "3.0", "spec_version": "2.3"}), upstream=upstream)


@pytest.mark.parametrize("spec_version", ["2.2", "2.3", "2.5"])
@http_test
async def test_close_reason_version_and_utf8_limit(spec_version):
    accepted_reason = "é" * 61 + "a"

    async def case(_, socket, received, sent):
        await socket.accept()
        with pytest.raises(ValueError):
            await socket.close(reason="é" * 62)
        _assert_accept(sent)
        _assert_flags(socket, _OPEN)
        assert (socket.close_code, socket.close_reason) == (None, None)
        await socket.close(reason=accepted_reason)
        assert received == [_CONNECT]
        accept, close = sent
        _assert_accept([accept])
        _assert_close(close, 1000, reason=None if spec_version == "2.2" else accepted_reason)
        assert (socket.close_code, socket.close_reason) == (1000, accepted_reason)
        _assert_flags(socket, _ACCEPTED_CLOSED)

    await _drive(case, scope=_scope(asgi={"version": "3.0", "spec_version": spec_version}))


@pytest.mark.parametrize("code", [*range(1000, 1004), *range(1007, 1015), 3000, 4999])
@http_test
async def test_allowed_close_codes(code):
    async def case(_, socket, received, sent):
        await socket.accept()
        await socket.close(code=code)
        assert received == [_CONNECT]
        accept, close = sent
        _assert_accept([accept])
        _assert_close(close, code)
        assert (socket.close_code, socket.close_reason) == (code, "")
        _assert_flags(socket, _ACCEPTED_CLOSED)

    await _drive(case)


@pytest.mark.parametrize("code", [999, 1004, 1005, 1006, 1015, 1016, 2999, 5000])
@http_test
async def test_invalid_close_codes_do_not_emit_or_close(code):
    async def case(_, socket, received, sent):
        await socket.accept()
        with pytest.raises(ValueError):
            await socket.close(code=code)
        assert received == [_CONNECT]
        _assert_accept(sent)
        _assert_flags(socket, _OPEN)
        assert (socket.close_code, socket.close_reason) == (None, None)

    await _drive(case)


@http_test
async def test_close_exceptions_carry_data_but_do_not_send():
    from webevel.exc import WebSocketException, WSMessageTooLarge, WSPolicyViolation

    async def case(_, socket, received, sent):
        await socket.accept()
        for error, code in [(WebSocketException(4000), 4000), (WSPolicyViolation(), 1008),
                            (WSMessageTooLarge(), 1009)]:
            assert isinstance(error, WebSocketException)
            assert (error.code, error.reason) == (code, "")
        for error, code in [(WebSocketException(4000, "Bye"), 4000), (WSPolicyViolation("Bye"), 1008),
                            (WSMessageTooLarge("Bye"), 1009)]:
            with pytest.raises(WebSocketException) as caught:
                raise error
            assert (caught.value.code, caught.value.reason) == (code, "Bye")
        assert received == [_CONNECT]
        _assert_accept(sent)
        _assert_flags(socket, _OPEN)
        assert (socket.close_code, socket.close_reason) == (None, None)

    await _drive(case)


@http_test
async def test_shared_websocket_receive_before_accept(pytestconfig):
    upstream = pytestconfig.getoption("--upstream")

    async def case(_, socket, received, sent):
        if upstream:
            reads = (socket.receive_text, socket.receive_bytes)
        else:
            from webevel.exc import WebSocketDisconnect

            reads = (socket.receive,)
        for receive in (*reads, socket.receive_json):
            with pytest.raises(RuntimeError) as caught:
                await receive()
            if not upstream:
                assert not isinstance(caught.value, WebSocketDisconnect)
        assert received == sent == []
        if not upstream:
            _assert_flags(socket, _PENDING)

    await _drive(case, upstream=upstream, incoming=())


@pytest.mark.parametrize("state", ["pending", "open", "rejected", "local-closed"])
@http_test
async def test_illegal_operations_do_not_consume_or_send(state):
    from webevel.exc import HTTPForbidden

    async def case(_, socket, received, sent):
        from webevel.exc import WebSocketDisconnect

        denial = HTTPForbidden()
        if state == "pending":
            _assert_flags(socket, _PENDING)
        elif state == "rejected":
            await socket.reject(denial)
            assert _assert_denial(sent, 403) == b"403 Forbidden"
            _assert_flags(socket, _UNACCEPTED_CLOSED)
        else:
            await socket.accept()
            _assert_accept(sent)
            if state == "local-closed":
                await socket.close()
                [close] = sent[1:]
                _assert_close(close, 1000)
                _assert_flags(socket, _ACCEPTED_CLOSED)
            else:
                _assert_flags(socket, _OPEN)
        actions = []
        if state != "open":
            actions += [(socket.send, ("data",)), (socket.send_json, ({},)), (socket.close, ())]
        if state in ("rejected", "local-closed"):
            actions += [(socket.receive, ()), (socket.receive_json, ())]
        if state != "pending":
            actions += [(socket.accept, ()), (socket.reject, (denial,))]
        if state != "open":
            actions.append((lambda: anext(aiter(socket)), ()))
        flags = {"pending": _PENDING, "open": _OPEN, "rejected": _UNACCEPTED_CLOSED,
                 "local-closed": _ACCEPTED_CLOSED}[state]
        before = received.copy(), sent.copy(), socket.close_code, socket.close_reason, socket.subprotocol
        for action, args in actions:
            with pytest.raises(RuntimeError) as caught:
                await action(*args)
            assert not isinstance(caught.value, WebSocketDisconnect)
            _assert_flags(socket, flags)
            assert (received, sent, socket.close_code, socket.close_reason, socket.subprotocol) == before

    await _drive(case, scope=_scope(extensions=_DENIAL_EXTENSION),
                 incoming=() if state == "pending" else (_CONNECT,))


class _DenialProducer:
    chunk = b"chunk"

    def __init__(self, activity, *, error=None):
        self.activity = activity
        self.error = error

    def __aiter__(self):
        return self

    async def __anext__(self):
        # Keep the producer live while allowing lookahead and timeout cancellation.
        await asyncio.sleep(0)
        self.activity.append("pull")
        if self.error is not None:
            raise self.error
        return self.chunk

    async def aclose(self):
        self.activity.append("close")


async def _drive(case, *, scope=None, incoming=(_CONNECT,), upstream=False, send=None):
    """Run one ASGI connection with no implicit handshake or extra server messages."""
    received, sent = [], []
    script = iter(incoming)

    async def receive():
        event = next(script, None)
        if event is None:
            pytest.fail("Unexpected receive after the scripted WebSocket events")
        received.append(event)
        if isinstance(event, Exception):
            raise event
        return event.copy()

    async def app(scope, receive, send):
        if upstream:
            from starlette.websockets import WebSocket

            socket = request = WebSocket(scope, receive, send)
        else:
            request = construct_asgi_request(scope, receive, send)
            socket = request.websocket
        await case(request, socket, received, sent)

    async def observe_send(message):
        assert received and received[0] == _CONNECT, "Output before the WebSocket connect event"
        if send is not None:
            await send(message)

    await capture_asgi(app, _scope() if scope is None else scope, receive, sent=sent, send=observe_send)


def _scope(**fields):
    return {
        "type": "websocket", "asgi": {"version": "3.0", "spec_version": "2.0"},
        "scheme": "ws", "http_version": "1.1", "path": "/echo", "root_path": "",
        "query_string": b"", "headers": [],
        "client": ("192.0.2.1", 4567), "server": ("backend", 8000), "subprotocols": [], **fields,
    }


def _message(value):
    text, binary = (value, None) if isinstance(value, str) else (None, value)
    return {"type": "websocket.receive", "text": text, "bytes": binary}


def _payload(event):
    assert event["type"] == "websocket.send"
    assert event.keys() <= {"type", "text", "bytes"}
    [(field, value)] = [(field, event[field]) for field in ("text", "bytes") if event.get(field) is not None]
    assert type(value) is (str if field == "text" else bytes)
    return field, value


def _assert_flags(socket, flags):
    assert socket.is_accepted is flags[0]
    assert socket.is_connected is flags[1]
    assert socket.is_closed is flags[2]


def _assert_accept(sent, *, subprotocol=None, headers=()):
    [accept] = sent
    assert accept["type"] == "websocket.accept"
    assert accept.keys() <= {"type", "subprotocol", "headers"}
    assert accept.get("subprotocol") == subprotocol
    raw_headers = accept.get("headers", ())
    assert all(isinstance(name, bytes) and isinstance(value, bytes) for name, value in raw_headers)
    assert raw_headers == headers


def _assert_denial(events, status, *, complete=True):
    start, *body = events
    assert start.keys() <= {"type", "status", "headers"}
    assert start["type"] == "websocket.http.response.start"
    assert isinstance(start["status"], int) and start["status"] == status
    assert all(isinstance(k, bytes) and k == k.lower() and isinstance(v, bytes)
               for k, v in start.get("headers", ()))
    assert body or not complete
    chunks = []
    for index, event in enumerate(body):
        assert event["type"] == "websocket.http.response.body"
        assert event.keys() <= {"type", "body", "more_body"}
        assert event.get("more_body", False) is (not complete or index < len(body) - 1)
        chunk = event.get("body", b"")
        assert isinstance(chunk, bytes)
        chunks.append(chunk)
    return b"".join(chunks)


async def _assert_terminal_denial(socket, received, sends):
    from webevel.exc import HTTPForbidden, WebSocketDisconnect

    _assert_flags(socket, _UNACCEPTED_CLOSED)
    assert (socket.subprotocol, socket.close_code, socket.close_reason) == (None, None, None)
    before = received.copy(), [event.copy() for event in sends]
    for action, args in [(socket.reject, (HTTPForbidden(),)), (socket.accept, ()), (socket.close, ())]:
        with pytest.raises(RuntimeError) as caught:
            await action(*args)
        assert not isinstance(caught.value, WebSocketDisconnect)
        _assert_flags(socket, _UNACCEPTED_CLOSED)
        assert (socket.subprotocol, socket.close_code, socket.close_reason) == (None, None, None)
        assert (received, sends) == before


def _assert_close(close, code, *, reason=None):
    assert close["type"] == "websocket.close"
    assert close.keys() <= {"type", "code", "reason"}
    # ASGI treats an omitted code as 1000; an explicit code still has to be an integer.
    raw_code = close.get("code", 1000)
    assert isinstance(raw_code, int)
    assert raw_code == code
    assert ("reason" in close) is (reason is not None)
    assert close.get("reason") == reason


def _assert_fallback(sent):
    # The server turns this ASGI 2.0 close into HTTP 403, not a WebSocket close frame.
    [close] = sent
    assert close["type"] == "websocket.close"
    assert close.keys() <= {"type", "code"}
    if "code" in close:
        code = close["code"]
        assert isinstance(code, int) and not isinstance(code, bool)
        assert code not in (1005, 1006)


async def _assert_disconnected(socket, disconnect, expected, flags, received, sends):
    from webevel.exc import HTTPForbidden

    before = received.copy(), sends.copy()

    def assert_unchanged():
        _assert_flags(socket, flags)
        assert (socket.close_code, socket.close_reason) == expected
        assert socket.subprotocol is None
        assert (received, sends) == before

    assert_unchanged()
    for action, args in [(socket.receive, ()), (socket.receive_json, ()), (socket.send, ("data",)),
                         (socket.send_json, ({},))]:
        with pytest.raises(disconnect) as caught:
            await action(*args)
        assert (caught.value.code, caught.value.reason) == expected
        assert_unchanged()
    with pytest.raises(StopAsyncIteration):
        await anext(aiter(socket))
    assert_unchanged()
    for action, args in [(socket.accept, ()), (socket.reject, (HTTPForbidden(),)), (socket.close, ())]:
        with pytest.raises(RuntimeError) as caught:
            await action(*args)
        assert not isinstance(caught.value, disconnect)
        assert_unchanged()
