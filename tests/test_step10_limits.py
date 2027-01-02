"""Public request limits: REQUIREMENTS.md#webevel-limit-001 and #webevel-limit-002.

Starlette 1.11.2: tests/test_formparsers.py::test_max_fields_is_customizable_high.
Copyright © 2018 Encode OSS Ltd (BSD 3-Clause); reference/starlette/LICENSE.md.
"""

import inspect
from contextlib import asynccontextmanager
from io import RawIOBase

import pytest

from conftest import asgi_http_scope, asgi_receive, http_test, starlette_request, wsgi_environ
from webevel import Request, exc


TOTAL = {"MAX_BUFFERED_BODY_SIZE": 6}


def test_request_limit_defaults():
    assert Request.MAX_BUFFERED_BODY_SIZE == 1_073_741_824
    assert Request.MAX_FILES == 1_000
    assert Request.MAX_FIELDS == 1_000
    assert Request.MAX_FIELD_SIZE == 1_048_576


@pytest.mark.parametrize("size", [5, 6, 7], ids=["below", "at", "above"])
@pytest.mark.parametrize("framing", ["known", "unknown", "unknown-after-peek"])
@http_test
async def test_total_limit_is_inclusive(proto, framing, size):
    body = b"abcdefg"[:size]
    chunks = [body[:3], body[3:]]
    if size > 6:
        chunks.append(b"")  # ASGI must fail without awaiting this final event.
    length = size if framing == "known" else None
    async with _limited_request(proto, chunks, TOTAL, length=length) as (req, reads):
        assert reads() == 0
        if framing == "unknown-after-peek":
            assert await _peek(proto, req, 2) == b"ab"
            assert req.body_io.is_streaming and not req.body_io.is_buffered
            _assert_reads(proto, reads(), events=1)

        if size <= 6:
            await _acquire(proto, req)
            assert req.body == body
            assert req.body_io.is_buffered
            _assert_reads(proto, reads(), events=2)
        else:
            with pytest.raises(exc.HTTPRequestEntityTooLarge) as error:
                await _acquire(proto, req)
            assert error.value.status_code == 413
            if framing == "known":
                assert reads() == 0
                assert req.body_io.is_streaming and not req.body_io.is_consumed
            else:
                _assert_reads(proto, reads(), events=2)
                _assert_consumed(req)


@http_test
async def test_known_oversized_multipart_rejected_before_form_reads(proto):
    body, media_type = _multipart([("field", None, b"x")])
    limits = {"MAX_BUFFERED_BODY_SIZE": len(body) - 1}
    async with _limited_request(proto, [body], limits, length=len(body), content_type=media_type) as (req, reads):
        assert reads() == 0
        with pytest.raises(exc.HTTPRequestEntityTooLarge):
            await _acquire(proto, req, parse=True)
        assert reads() == 0
        if proto == "wsgi":
            streamed = b"".join(req.body_io.stream)
        else:
            streamed = b"".join([chunk async for chunk in req.body_io.stream])
        assert streamed == body


@http_test
async def test_small_peek_precedes_known_oversized_fill(proto):
    async with _limited_request(proto, [b"abc", b"defg"], TOTAL, length=7) as (req, reads):
        assert reads() == 0
        assert await _peek(proto, req, 2) == b"ab"
        after_peek = reads()
        _assert_reads(proto, after_peek, events=1)
        with pytest.raises(exc.HTTPRequestEntityTooLarge):
            await _acquire(proto, req)
        assert reads() == after_peek
        assert req.body_io.is_streaming and not req.body_io.is_buffered and not req.body_io.is_consumed
        if proto == "wsgi":
            cursor = req.body_io.file
            assert cursor.read(2) == b"ab"
            assert cursor.read() == b"cdefg"
        else:
            assert b"".join([chunk async for chunk in req.body_io.stream]) == b"abcdefg"
            assert reads() == 2


@http_test
async def test_oversized_peek_request_leaves_direct_reader_available(proto):
    async with _limited_request(proto, [b"abcd", b"efgh"], TOTAL) as (req, reads):
        assert reads() == 0
        with pytest.raises(exc.HTTPRequestEntityTooLarge):
            await _peek(proto, req, 7)
        assert reads() == 0
        if proto == "wsgi":
            cursor = req.body_io.file
            assert cursor.read(4) == b"abcd"
            assert cursor.read() == b"efgh"
        else:
            assert b"".join([chunk async for chunk in req.body_io.stream]) == b"abcdefgh"
            assert reads() == 2


@pytest.mark.parametrize("length", [6, None], ids=["known", "unknown"])
@pytest.mark.parametrize("event_body", [b"abcdef", b"abcdefg"], ids=["at", "above"])
@http_test
async def test_asgi_peek_counts_whole_event(event_body, length):
    async with _limited_request("asgi", [event_body, b""], TOTAL, length=length) as (req, reads):
        assert reads() == 0
        if len(event_body) == 6:
            assert await req.body_io.peek(1) == b"a"
            assert await req.body_io.peek(6) == event_body
            assert reads() == 1
            assert req.body_io.is_streaming and not req.body_io.is_buffered
            await req.body_io.fill()
            assert req.body == event_body
            assert reads() == 2
        else:
            with pytest.raises(exc.HTTPRequestEntityTooLarge):
                await req.body_io.peek(1)
            assert reads() == 1
            _assert_consumed(req)


@http_test
async def test_asgi_peek_rejects_cumulative_overrun():
    async with _limited_request("asgi", [b"abc", b"defg", b"h"], TOTAL) as (req, reads):
        assert reads() == 0
        assert await req.body_io.peek(2) == b"ab"
        assert reads() == 1
        with pytest.raises(exc.HTTPRequestEntityTooLarge) as error:
            await req.body_io.peek(4)
        assert error.value.status_code == 413
        _assert_consumed(req)
        assert reads() == 2  # The final event must stay unread.


def test_wsgi_fill_leaves_tail_unread_after_unknown_length_overrun():
    class LimitedRequest(Request):
        MAX_BUFFERED_BODY_SIZE = 6

    overrun = b"abcdef\n"
    tail = b"pending tail"
    body = overrun + tail

    class ShortReadInput(RawIOBase):
        def __init__(self):
            self.offset = 0
            self.reads = 0

        def readable(self):
            return True

        def readinto(self, buffer):
            self.reads += 1
            # Keep the tail pending at the cap crossing, even for large reads.
            end = len(overrun) if self.offset < len(overrun) else len(body)
            chunk = body[self.offset:min(end, self.offset + len(buffer))]
            buffer[:len(chunk)] = chunk
            self.offset += len(chunk)
            return len(chunk)

    env = wsgi_environ(method="POST", input_terminated=True)
    source = env["wsgi.input"] = ShortReadInput()
    with source:
        req = LimitedRequest.from_wsgi(env)
        try:
            assert source.reads == 0
            with pytest.raises(exc.HTTPRequestEntityTooLarge) as error:
                req.body_io.fill()
            assert error.value.status_code == 413
            _assert_consumed(req)
            assert source.read() == tail
        finally:
            req.close()


@http_test
async def test_asgi_fill_rejects_underdeclared_body_over_limit():
    async with _limited_request("asgi", [b"abc", b"defg", b"h"], TOTAL, length=6) as (req, reads):
        assert reads() == 0
        with pytest.raises(exc.HTTPRequestEntityTooLarge) as error:
            await req.body_io.fill()
        assert error.value.status_code == 413
        assert reads() == 2  # The second event crosses the cap; the final event stays unread.
        _assert_consumed(req)


@pytest.mark.parametrize("cap", [1_048_672, 1_048_640], ids=["at", "above"])
@http_test
async def test_total_limit_on_disk_sized_input(proto, cap):
    chunks = [b"p" * 1_048_608, b"last" * 16]
    async with _limited_request(proto, chunks, {"MAX_BUFFERED_BODY_SIZE": cap}) as (req, reads):
        assert reads() == 0
        if sum(map(len, chunks)) == cap:
            await _acquire(proto, req)
            assert req.body == b"".join(chunks)
        else:
            with pytest.raises(exc.HTTPRequestEntityTooLarge):
                await _acquire(proto, req)
            _assert_consumed(req)
        _assert_reads(proto, reads(), events=2)


@pytest.mark.parametrize("disabled", [False, True], ids=["default", "disabled"])
@http_test
async def test_oversized_declaration_respects_total_cap_setting(proto, disabled):
    limits = {"MAX_BUFFERED_BODY_SIZE": None} if disabled else {}
    # The oversized declaration needs only one source byte to distinguish preflight from EOF.
    async with _limited_request(proto, [b"x"], limits, length=1_073_741_825,
                                disconnect=True) as (req, reads):
        assert reads() == 0
        if disabled:
            with pytest.raises(exc.DisconnectionError):
                await _acquire(proto, req)
            _assert_reads(proto, reads(), events=2)
            _assert_consumed(req)
        else:
            with pytest.raises(exc.HTTPRequestEntityTooLarge) as error:
                await _acquire(proto, req)
            assert error.value.status_code == 413
            assert reads() == 0


@http_test
async def test_truncated_body_within_limit_is_a_disconnect(proto):
    async with _limited_request(proto, [b"a=123"], TOTAL, length=6, disconnect=True,
                                content_type="application/x-www-form-urlencoded") as (req, reads):
        assert reads() == 0
        with pytest.raises(exc.DisconnectionError):
            await _acquire(proto, req, parse=True)
        _assert_reads(proto, reads(), events=2)
        _assert_consumed(req)


@pytest.mark.parametrize("limit", ["MAX_FILES", "MAX_FIELDS", "MAX_FIELD_SIZE"])
@pytest.mark.parametrize("size,cap,parse_during_acquisition", [
    pytest.param(1, 2, False, id="below"),
    pytest.param(2, 2, False, id="at"),
    pytest.param(3, 2, False, id="above"),
    pytest.param(3, 2, True, id="above-read-params"),
    pytest.param(None, None, False, id="disabled"),
])
@http_test
async def test_multipart_limits_are_inclusive(proto, limit, size, cap, parse_during_acquisition):
    file = ("upload", "data.bin", b"\x00\xffbytes")
    field = ("note", None, b"x")
    if limit == "MAX_FILES":
        parts = [field] + [file] * (1_001 if size is None else size)
    elif limit == "MAX_FIELDS":
        parts = [file, ("note", None, b"")] + [field] * (1_000 if size is None else size - 1)
    else:
        # The small over-limit value is two characters but three UTF-8 bytes.
        text = b"x" * 1_048_577 if size is None else (b"x", "é".encode(), "éx".encode())[size - 1]
        parts = [field, ("note", None, text), file]
    body, media_type = _multipart(parts)
    limits = {"MAX_FILES": 2, "MAX_FIELDS": 2, "MAX_FIELD_SIZE": 2, limit: cap}
    async with _limited_request(proto, [body], limits, length=len(body), content_type=media_type) as (req, reads):
        assert reads() == 0
        if parse_during_acquisition:
            with pytest.raises(exc.HTTPRequestEntityTooLarge) as error:
                await _acquire(proto, req, parse=True)
            assert error.value.status_code == 413
        else:
            await _acquire(proto, req)
            assert req.body == body
        after_acquisition = reads()
        _assert_reads(proto, after_acquisition, events=1)

        if size is not None and size > cap:
            # Neither entry point may expose the valid parts parsed before the limit violation.
            for name in ("POST", "params"):
                with pytest.raises(exc.HTTPRequestEntityTooLarge) as error:
                    getattr(req, name)
                assert error.value.status_code == 413
        else:
            assert req.POST.getall("note") == [value.decode() for _, filename, value in parts if filename is None]
            assert [upload.value for upload in req.POST.getall("upload")] == [
                value for _, filename, value in parts if filename is not None
            ]
        assert reads() == after_acquisition


@pytest.mark.parametrize("value,status", [
    pytest.param(b"\xffx", 400, id="at"),
    pytest.param(b"\xffxx", 413, id="above"),
])
@http_test
async def test_multipart_field_limit_precedes_utf8_decoding(proto, value, status):
    body, media_type = _multipart([("note", None, b"ok"), ("note", None, value)])
    limits = {"MAX_FIELD_SIZE": 2}
    async with _limited_request(proto, [body], limits, length=len(body), content_type=media_type) as (req, reads):
        assert reads() == 0
        await _acquire(proto, req)
        assert req.body == body
        after_acquisition = reads()
        _assert_reads(proto, after_acquisition, events=1)

        error_type = exc.HTTPBadRequest if status == 400 else exc.HTTPRequestEntityTooLarge
        for name in ("POST", "params"):
            with pytest.raises(error_type) as error:
                getattr(req, name)
            assert error.value.status_code == status
        assert reads() == after_acquisition


@http_test
async def test_shared_multipart_accepts_raised_count_limits(proto, pytestconfig):
    # Preserve the pin's exact fields and envelope; compact cases above cover the boundary math.
    fields = []
    for i in range(2000):
        fields.append(f'--B\r\nContent-Disposition: form-data; name="N{i}";\r\n\r\n\r\n')
        fields.append(f'--B\r\nContent-Disposition: form-data; name="F{i}"; filename="F{i}";\r\n\r\n\r\n')
    body = "".join(fields).encode("utf-8") + b"--B--\r\n"
    media_type = "multipart/form-data; boundary=B"
    if pytestconfig.getoption("--upstream"):
        headers = {"Content-Type": media_type, "Content-Length": str(len(body))}
        async with starlette_request(method="POST", body=body, headers=headers) as (req, _):
            async with req.form(max_fields=2000, max_files=2000) as form:
                field = form["N1999"]
                upload = form["F1999"]
                filename, size, content = upload.filename, upload.size, await upload.read()
                assert upload.content_type is None
    else:
        limits = {"MAX_FIELDS": 2000, "MAX_FILES": 2000}
        async with _limited_request(proto, [body], limits, length=len(body), content_type=media_type) as (req, _):
            await _acquire(proto, req, parse=True)
            field = req.POST["N1999"]
            upload = req.POST["F1999"]
            filename, size, content = upload.filename, upload.size, upload.value
            # REQUIREMENTS.md#webevel-upload-002 supplies a type where the part has none.
            assert upload.type == "application/octet-stream"
    assert field == ""
    assert (filename, size, content.decode()) == ("F1999", 0, "")


def _multipart(parts):
    body = b""
    for name, filename, content in parts:
        disposition = f'form-data; name="{name}"'
        if filename is not None:
            disposition += f'; filename="{filename}"'
        body += f"--B\r\nContent-Disposition: {disposition}\r\n\r\n".encode() + content + b"\r\n"
    return body + b"--B--\r\n", "multipart/form-data; boundary=B"


@asynccontextmanager
async def _limited_request(proto, chunks, limits, *, length=None, content_type="application/octet-stream",
                           disconnect=False):
    request_class = type("LimitedRequest", (Request,), limits)
    headers = {"Content-Type": content_type}
    if length is not None:
        headers["Content-Length"] = str(length)
    if proto == "wsgi":
        env = wsgi_environ(method="POST", body=b"".join(chunks), headers=headers, input_terminated=length is None)
        with env["wsgi.input"] as source:
            req = request_class.from_wsgi(env)
            try:
                yield req, lambda: source.reads
            finally:
                req.close()
    else:
        scope = asgi_http_scope(method="POST", headers=headers)
        receive = asgi_receive(chunks, disconnect=disconnect)

        async def send(message):
            pytest.fail(f"Unexpected message while reading an HTTP request: {message!r}")

        # The harness guard constructs the base Request, not a subclass.
        req = request_class.from_asgi(scope, receive, send)
        if inspect.iscoroutine(req):
            req.close()
            pytest.fail("Request.from_asgi must construct synchronously; it returned a coroutine")
        try:
            yield req, lambda: receive.calls
        finally:
            await req.close()


async def _acquire(proto, req, *, parse=False):
    operation = req.read_params if parse else req.body_io.fill
    result = operation()
    if proto == "asgi":
        result = await result
    assert result is None


async def _peek(proto, req, size):
    return req.body_io.peek(size) if proto == "wsgi" else await req.body_io.peek(size)


def _assert_reads(proto, actual, *, events):
    if proto == "asgi":
        assert actual == events
    else:
        assert actual > 0


def _assert_consumed(req):
    assert req.body_io.is_consumed and not req.body_io.is_buffered and not req.body_io.is_streaming
    with pytest.raises(exc.BodyConsumedError):
        _ = req.body
