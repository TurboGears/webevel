"""Public multipart and upload lifetime cases.

WebOb examples: Copyright (c) 2007 Ian Bicking and Contributors (MIT).
Full notice: reference/webob/LICENSE.txt.
"""

import asyncio
import io
from contextlib import closing
from pathlib import Path

import pytest

from conftest import (asgi_http_scope, asgi_receive, assert_asgi_start, capture_asgi,
                      capture_wsgi, construct_asgi_request, http_test, logical_response,
                      make_request, webob_request, wsgi_environ)
from test_request_body_params import _body_reads
from webevel import Request, Response, exc


MEDIA_TYPE = 'multipart/form-data; boundary="step10"'
FIRST = b"ab\x00\r\n--step10-x\r\ncd"
SECOND = b"\xffxyz"
TEXT_PART = b'--step10\r\nContent-Disposition: form-data; name="tag"\r\n\r\ncaf\xc3\xa9\r\n'
BODY = (
    TEXT_PART
    + b'--step10\r\nContent-Disposition: form-data; name="tag"\r\n\r\n\r\n'
    b'--step10\r\nContent-Disposition: form-data; name="a"; filename="../a.bin"\r\n'
    b'Content-Type: application/x-test\r\nX-Part: first\r\nx-part: second\r\n\r\n'
    + FIRST + b'\r\n--step10\r\nContent-Disposition: form-data; name="b"; filename=""\r\n\r\n'
    + SECOND + b'\r\n--step10--\r\n'
)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
@http_test
async def test_shared_webob_multipart_fields(proto, pytestconfig, method):
    # WebOb 1.8.11 tests/test_request.py::TestRequestCommon::test_POST_multipart.
    upstream = pytestconfig.getoption("--upstream")
    delimiter = b"------------------------------deb95b63e42a"
    payload = b'these are the contents of the file "bar.txt"\n'
    wire_body = b"\r\n".join((
        delimiter,
        b'Content-Disposition: form-data; name="foo"',
        b"",
        b"foo",
        delimiter,
        b'Content-Disposition: form-data; name="bar"; filename="bar.txt"',
        b"Content-type: application/octet-stream",
        b"",
        payload,
        delimiter + b"--",
        b"",
    ))
    media_type = "multipart/form-data; boundary=----------------------------deb95b63e42a"
    request = webob_request if upstream else lambda **kw: make_request(proto, **kw)
    context = request(body=wire_body, method=method, headers=_headers(wire_body, media_type))
    async with context as (req, _):
        if not upstream:
            await _acquire(proto, req)
        assert req.POST["foo"] == "foo"
        upload = req.POST["bar"]
        try:
            assert upload.filename == "bar.txt"
            if upstream:
                assert upload.name == "bar"
            assert upload.file.read() == payload
        finally:
            if upstream:
                upload.file.close()


@http_test
async def test_shared_webob_multipart_legacy_charset(proto, pytestconfig):
    # WebOb 1.8.11 tests/test_request.py::TestRequestMultipart::test_multipart_with_charset
    # (_test_req_multipart_charset).
    body = (
        b'--000e0ce0b196b4ee6804c6c8af94\r\n'
        b'Content-Type: text/plain; charset=ISO-2022-JP\r\n'
        b'Content-Disposition: form-data; name=title\r\n'
        b'Content-Transfer-Encoding: 7bit\r\n\r\n'
        b'\x1b$B$3$s$K$A$O\x1b(B\r\n'
        b'--000e0ce0b196b4ee6804c6c8af94\r\n'
        b'Content-Type: text/plain; charset=ISO-8859-1\r\n'
        b'Content-Disposition: form-data; name=submit\r\n\r\n'
        b'Submit\r\n'
        b'--000e0ce0b196b4ee6804c6c8af94\r\n'
        b'Content-Type: message/external-body; charset=ISO-8859-1; '
        b'blob-key=AMIfv94TgpPBtKTL3a0U9Qh1QCX7OWSsmdkIoD2ws45kP9zQAGTOfGNz4U18j7CVXzODk85WtiL5'
        b'gZUFklTGY3y4G0Jz3KTPtJBOFDvQHQew7YUymRIpgUXgENS_fSEmInAIQdpSc2E78MRBVEZY392uhph3r-In96t8Z58WIRc-Yikx1bnarWo\r\n'
        b'Content-Disposition: form-data; name=file; filename="photo.jpg"\r\n\r\n'
        b'Content-Type: image/jpeg\r\n'
        b'Content-Length: 38491\r\n'
        b'X-AppEngine-Upload-Creation: 2012-08-08 15:32:29.035959\r\n'
        b'Content-MD5: ZjRmNGRhYmNhZTkyNzcyOWQ5ZGUwNDgzOWFkNDAxN2Y=\r\n'
        b'Content-Disposition: form-data; name=file; filename="photo.jpg"\r\n\r\n\r\n'
        b'--000e0ce0b196b4ee6804c6c8af94--'
    )
    media_type = "multipart/form-data; boundary=000e0ce0b196b4ee6804c6c8af94"
    if pytestconfig.getoption("--upstream"):
        from webob import Request as WebObRequest

        head = (
            b'POST /upload/ HTTP/1.1\r\n'
            b'Host: foo.com\r\n'
            b'User-Agent: Mozilla/5.0 (X11; U; Linux i686; en-US; rv:1.9.2.13) Gecko/20101206 Ubuntu/10.04 (lucid) Firefox/3.6.13\r\n'
            b'Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8\r\n'
            b'Accept-Language: en-US,en;q=0.8,ja;q=0.6\r\n'
            b'Accept-Encoding: gzip,deflate\r\n'
            b'Accept-Charset: ISO-8859-1,utf-8;q=0.7,*;q=0.7\r\n'
            + f'Content-Type: {media_type}\r\nContent-Length: 926\r\n\r\n'.encode('ascii')
        )
        req = WebObRequest.from_bytes(head + body)
        with req.body_file:
            form = req.POST
            with form["file"].file:
                assert form["title"] == "こんにちは"
    else:
        # The source declares 926 bytes but contains 925. Supply correct transport
        # framing so PARAM-002 is tested without introducing premature WSGI EOF.
        async with make_request(proto, body=body, method="POST", path="/upload/",
                                headers=_headers(body, media_type)) as (req, _):
            await _acquire(proto, req, fill_only=True)
            assert req.body == body
            with pytest.raises(exc.HTTPBadRequest):
                _ = req.POST


@pytest.mark.parametrize("fill_only", [pytest.param(False, id="read-params"), pytest.param(True, id="fill")])
@http_test
async def test_split_multipart_replay_and_upload_cursors(proto, fill_only):
    if proto == "wsgi":
        wire = wsgi_environ(method="POST", headers=_headers(BODY))
        source = wire["wsgi.input"] = _SplitInput(BODY)
        with source:
            req = Request.from_wsgi(wire)
            try:
                await _assert_multipart(proto, req, lambda: source.reads, fill_only)
                assert source.tell() == len(BODY)
            finally:
                req.close()
            assert not source.closed
    else:
        chunks = [BODY[i:i + 7] for i in range(0, len(BODY), 7)]
        async with make_request(proto, body_chunks=chunks, method="POST", headers=_headers(BODY)) as (req, wire):
            receive = wire[1]
            await _assert_multipart(proto, req, lambda: receive.calls, fill_only)
            assert receive.calls == len(chunks)


@pytest.mark.parametrize("media_type, body", [
    pytest.param("multipart/form-data", BODY, id="missing-boundary"),
    pytest.param(MEDIA_TYPE, b'--step10\nContent-Disposition: form-data; name="tag"\n\ncaf\xc3\xa9\n--step10--\n',
                 id="lf-only-envelope"),
    pytest.param(MEDIA_TYPE, BODY.removesuffix(b"--step10--\r\n"), id="missing-terminator"),
    pytest.param(MEDIA_TYPE, TEXT_PART + b"--step10\r\nnot a header\r\n\r\nx\r\n--step10--\r\n",
                 id="malformed-header"),
    pytest.param(MEDIA_TYPE, TEXT_PART + b"--step10\r\nContent-Type: text/plain\r\n\r\nx\r\n--step10--\r\n",
                 id="missing-disposition"),
    pytest.param(MEDIA_TYPE, TEXT_PART + b'--step10\r\nContent-Disposition: attachment; name="x"\r\n\r\nx\r\n--step10--\r\n',
                 id="wrong-disposition"),
    # WebOb 1.8.11 tests/test_request.py::TestRequest_functional::test_none_field_name
    # tolerates this envelope in its legacy decode path; UPLOAD-001 rejects it.
    pytest.param("multipart/form-data; boundary=FOO", b"--FOO\r\nContent-Disposition: form-data\r\n\r\n123\r\n--FOO--",
                 id="missing-name"),
    pytest.param(MEDIA_TYPE, BODY.replace(b"caf\xc3\xa9", b"caf\xff"), id="invalid-utf8"),
])
@http_test
async def test_invalid_multipart_fails_at_parse_without_partial_form(proto, media_type, body):
    async with make_request(proto, body=body, method="POST", headers=_headers(body, media_type)) as (req, _):
        await _acquire(proto, req, fill_only=True)
        assert req.body == body
        for attribute in ("POST", "params"):
            with pytest.raises(exc.HTTPBadRequest):
                getattr(req, attribute)
        with pytest.raises(exc.HTTPBadRequest):
            await _acquire(proto, req)
        assert req.body == body


@http_test
async def test_interrupted_multipart_is_transport_disconnection(proto):
    partial = BODY.removesuffix(b"--step10--\r\n")
    headers = _headers(BODY)
    if proto == "wsgi":
        async with make_request(proto, body=partial, method="POST", headers=headers) as (req, wire):
            assert wire["wsgi.input"].reads == 0
            with pytest.raises(exc.DisconnectionError):
                await _acquire(proto, req)
            assert wire["wsgi.input"].tell() == len(partial)
            assert not req.body_io.is_buffered
    else:
        scope = asgi_http_scope(method="POST", headers=headers)
        receive = asgi_receive([partial], disconnect=True)

        async def send(message):
            pytest.fail(f"Unexpected response during multipart acquisition: {message!r}")

        req = construct_asgi_request(scope, receive, send)
        try:
            assert receive.calls == 0
            with pytest.raises(exc.DisconnectionError):
                await _acquire(proto, req)
            assert receive.calls == 2
            assert not req.body_io.is_buffered
        finally:
            await req.close()


@http_test
async def test_materialize_full_upload_and_preserve_explicit_destinations(proto, tmp_path):
    async with make_request(proto, body=BODY, method="POST", headers=_headers(BODY)) as (req, _):
        await _acquire(proto, req)
        upload = req.POST["a"]
        assert upload.file.read(2) == FIRST[:2]
        managed = [upload.materialize(), upload.materialize()]
        assert managed[0] != managed[1]
        for path in managed:
            assert isinstance(path, Path)
            assert path.read_bytes() == FIRST

        explicit = [tmp_path / "explicit-path", tmp_path / "explicit-string"]
        assert upload.materialize(explicit[0]) == explicit[0]
        assert upload.materialize(str(explicit[1])) == explicit[1]
        collision = tmp_path / "existing"
        collision.write_bytes(b"caller contents")
        with pytest.raises(FileExistsError):
            upload.materialize(collision)
        assert collision.read_bytes() == b"caller contents"
        assert upload.file.tell() == 2
        assert upload.filename == "../a.bin"
        assert not hasattr(upload, "save")

        req.headers["Content-Type"] = "multipart/form-data; boundary=wrong"
        with pytest.raises(exc.HTTPBadRequest):
            _ = req.POST
        assert upload.file.read() == FIRST[2:]
    assert all(not path.exists() for path in managed)
    assert [path.read_bytes() for path in explicit] == [FIRST, FIRST]
    assert collision.read_bytes() == b"caller contents"


@http_test
async def test_drop_and_copy_close_keep_other_upload_views_alive(proto):
    async with make_request(proto, body=BODY, method="POST", query_string="tag=query",
                            headers=_headers(BODY)) as (req, wire):
        await _acquire(proto, req)
        reads = _body_reads(proto, wire)
        original = req.POST["a"]
        assert req.params.getall("tag") == ["query", "café", ""]
        original_path = original.materialize()
        copied, remaining = req.copy(), req.copy()
        closed_copy = copied.POST["a"].file
        orphan = remaining.POST["a"]
        orphan_path = orphan.materialize()
        original_file, orphan_file = original.file, orphan.file
        assert closed_copy.read(1) == FIRST[:1]
        assert original_file.read(2) == FIRST[:2]
        assert orphan_file.read(3) == FIRST[:3]

        if proto == "wsgi":
            assert req.body_io.drop() is None
            assert copied.close() is None
        else:
            assert await req.body_io.drop() is None
            assert await copied.close() is None
        with pytest.raises(exc.BodyConsumedError):
            _ = req.POST
        with pytest.raises(exc.BodyConsumedError):
            _ = req.params
        assert _body_reads(proto, wire) == reads
        # The contract does not specify the exception type for a released view.
        with pytest.raises(Exception):
            closed_copy.read(1)
        assert original_file.read(1) == FIRST[2:3]
        assert orphan_file.read(1) == FIRST[3:4]
        assert original_path.read_bytes() == orphan_path.read_bytes() == FIRST
        assert remaining.body == BODY

        if proto == "wsgi":
            assert not wire["wsgi.input"].closed
            assert req.close() is None
            assert not wire["wsgi.input"].closed
        else:
            assert await req.close() is None
        with pytest.raises(Exception):
            _ = remaining.body
        for cursor in (original_file, orphan_file):
            with pytest.raises(Exception):
                cursor.read(1)
        assert not original_path.exists()
        assert not orphan_path.exists()
    # make_request closes the original again, even after it finalized the remaining copy.


@pytest.mark.parametrize("limit", [pytest.param(None, id="complete"), pytest.param(1, id="early-close"),
                                   pytest.param(0, id="close-before-pull")])
def test_wsgi_response_producer_keeps_upload_alive_until_close(limit):
    activity = []
    managed = []

    def app(environ, start_response):
        req = Request.from_wsgi(environ)
        try:
            req.read_params()
            upload = req.POST["a"]
            cursor = upload.file
            path = upload.materialize()
            managed.append((path, cursor))

            class Producer:
                def __iter__(self):
                    return self

                def __next__(self):
                    chunk = cursor.read(4)
                    if not chunk:
                        raise StopIteration
                    activity.append(chunk)
                    return chunk

                def close(self):
                    assert upload.peek(2) == FIRST[:2]
                    assert path.read_bytes() == FIRST
                    activity.append("producer-closed")

            response = Response()
            response.body_io.stream = Producer()
            iterable = response(environ, start_response)
        except BaseException:
            req.close()
            raise

        # The WSGI application owns the request, including if the server never pulls.
        class RequestLifetime:
            def __iter__(self):
                return iter(iterable)

            def close(self):
                try:
                    iterable.close()
                finally:
                    req.close()
                    activity.append("request-closed")

        return RequestLifetime()

    wire = wsgi_environ(method="POST", body=BODY, headers=_headers(BODY))
    with wire["wsgi.input"] as source:
        if limit == 1:
            with closing(app(wire, lambda status, headers, exc_info=None: None)) as iterable:
                # Keep the iterator alive through the cleanup check so GC cannot close it first.
                response_iterator = iter(iterable)
                delivered = b""
                for delivered in response_iterator:
                    if delivered:
                        break
                assert "producer-closed" not in activity
        else:
            _, chunks = capture_wsgi(app, wire, limit=limit)
            delivered = b"".join(chunks)
        assert not source.closed

    *pulls, producer_closed, request_closed = activity
    assert (producer_closed, request_closed) == ("producer-closed", "request-closed")
    produced = b"".join(pulls)
    if limit is None:
        assert delivered == produced == FIRST
    elif limit == 1:
        assert 0 < len(delivered) <= len(produced) < len(FIRST)
        assert FIRST.startswith(produced) and produced.startswith(delivered)
    else:
        assert delivered == produced == b""
    [(path, cursor)] = managed
    _assert_upload_released(path, cursor)


@pytest.mark.parametrize("ending", ["complete", "cancel"])
@http_test
async def test_asgi_response_producer_keeps_upload_alive_until_finalization(ending):
    first_payload, resume = asyncio.Event(), asyncio.Event()
    scope = asgi_http_scope(method="POST", headers=_headers(BODY))
    receive = asgi_receive([BODY])
    managed, sent, activity = [], [], []

    async def send(message):
        payload = message.get("body", b"")
        if message["type"] == "http.response.body" and payload and not first_payload.is_set():
            assert isinstance(payload, bytes)
            assert len(payload) < len(FIRST) and FIRST.startswith(payload)
            assert message.get("more_body") is True
            first_payload.set()
            await resume.wait()

    async def app(scope, receive, send):
        req = construct_asgi_request(scope, receive, send)
        try:
            await req.read_params()
            upload = req.POST["a"]
            cursor = upload.file
            path = upload.materialize()
            managed.append((path, cursor))

            async def producer():
                try:
                    while chunk := cursor.read(4):
                        activity.append(chunk)
                        yield chunk
                finally:
                    assert upload.peek(2) == FIRST[:2]
                    assert path.read_bytes() == FIRST
                    activity.append("producer-closed")

            response = Response()
            # Keep the producer alive through request cleanup so GC cannot close it first.
            stream = producer()
            response.body_io.stream = stream
            await response.asgi(scope, receive, send)
        finally:
            await req.close()
            activity.append("request-closed")

    task = asyncio.create_task(capture_asgi(app, scope, receive, sent=sent, send=send))
    progress = asyncio.create_task(first_payload.wait())
    try:
        done, _ = await asyncio.wait((task, progress), timeout=2, return_when=asyncio.FIRST_COMPLETED)
        if task in done:
            await task  # Diagnose factory or emitter failures before waiting for progress.
        assert progress in done, "response did not reach the first payload send"
        start, *interim = sent
        assert_asgi_start(start)
        assert all(event["type"] == "http.response.body" and event.get("body", b"") == b""
                   and event.get("more_body") is True for event in interim)
        [(path, cursor)] = managed
        assert path.read_bytes() == FIRST
        # Lookahead can pull bytes, but the producer must still be in progress.
        checkpoint = activity.copy()
        assert all(isinstance(chunk, bytes) for chunk in checkpoint)
        assert 0 < len(b"".join(checkpoint)) < len(FIRST)

        if ending == "cancel":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert sent == [start, *interim]  # The blocked payload and terminal success were not sent.
        else:
            resume.set()
            assert logical_response("asgi", await task)[2] == FIRST
        assert activity[-2:] == ["producer-closed", "request-closed"]
        if ending == "cancel":
            assert activity[:-2] == checkpoint
        else:
            assert b"".join(activity[:-2]) == FIRST
        _assert_upload_released(path, cursor)
    finally:
        for pending in (task, progress):
            if not pending.done():
                pending.cancel()
        await asyncio.gather(task, progress, return_exceptions=True)


def _assert_upload_released(path, cursor):
    assert not path.exists()
    # EOF is not rejection, and rejecting a rewind must not skip the read check.
    with pytest.raises(Exception):
        cursor.seek(0)
    with pytest.raises(Exception):
        cursor.read(1)


async def _assert_multipart(proto, req, reads, fill_only):
    from webevel import UploadedFile

    assert reads() == 0
    with pytest.raises(exc.BodyNotBufferedError):
        _ = req.POST
    assert reads() == 0
    await _acquire(proto, req, fill_only=fill_only)
    acquired = reads()
    a, b = req.POST["a"], req.POST["b"]
    assert list(req.POST.items()) == [("tag", "café"), ("tag", ""), ("a", a), ("b", b)]
    assert req.POST.getall("tag") == ["café", ""]
    assert req.POST["tag"] == ""
    assert isinstance(a, UploadedFile) and isinstance(b, UploadedFile)
    assert (a.filename, a.type, a.size) == ("../a.bin", "application/x-test", len(FIRST))
    assert (b.filename, b.type, b.size) == ("", "application/octet-stream", len(SECOND))
    assert a.headers.getall("X-PART") == ["first", "second"]
    assert not hasattr(a, "body_io")
    assert req.body == BODY
    if proto == "wsgi":
        assert b"".join(req.body_io.stream) == BODY
    else:
        assert b"".join([chunk async for chunk in req.body_io.stream]) == BODY
    assert await _acquire(proto, req) is None
    assert reads() == acquired

    af, bf = a.file, b.file
    assert af.read(2) == FIRST[:2]
    assert bf.seek(-2, io.SEEK_END) == len(SECOND) - 2
    assert af.tell() == 2
    assert bf.read(99) == SECOND[-2:]
    assert bf.read(1) == b""
    assert af.seek(1, io.SEEK_CUR) == 3
    assert a.value == FIRST and b.value == SECOND
    assert a.peek(5) == FIRST[:5] and b.peek(99) == SECOND
    for _ in range(2):
        assert b"".join(a.stream) == FIRST
        assert b"".join(b.stream) == SECOND
    assert (af.tell(), bf.tell()) == (3, len(SECOND))
    with pytest.raises(ValueError):
        af.seek(-1)
    with pytest.raises((AttributeError, OSError, TypeError)):
        af.write(b"not writable")
    assert af.seek(3) == 3
    assert af.read(99) == FIRST[3:]
    assert af.read(1) == b""
    assert bf.seek(0) == 0
    assert bf.read() == SECOND


async def _acquire(proto, req, *, fill_only=False):
    operation = req.body_io.fill if fill_only else req.read_params
    return operation() if proto == "wsgi" else await operation()


def _headers(body, media_type=MEDIA_TYPE):
    return {"Content-Type": media_type, "Content-Length": str(len(body))}


class _SplitInput(io.RawIOBase):
    """Return short non-EOF reads even when the adapter requests the whole body."""

    def __init__(self, body):
        self.body = body
        self.offset = 0
        self.reads = 0

    def readable(self):
        return True

    def tell(self):
        return self.offset

    def readinto(self, buffer):
        self.reads += 1
        chunk = self.body[self.offset:self.offset + min(7, len(buffer))]
        buffer[:len(chunk)] = chunk
        self.offset += len(chunk)
        return len(chunk)
