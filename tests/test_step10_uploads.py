"""Public multipart and upload lifetime cases.

WebOb examples: Copyright (c) 2007 Ian Bicking and Contributors (MIT).
Full notice: reference/webob/LICENSE.txt.
"""

import asyncio
import io
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from errno import ENOSPC
from pathlib import Path
from tempfile import NamedTemporaryFile, SpooledTemporaryFile
from threading import Event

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
    pytest.param(MEDIA_TYPE, BODY.removesuffix(b"\r\n") + b"unexpected", id="false-closing-suffix"),
    pytest.param(MEDIA_TYPE, BODY.replace(b"name=\"tag\"", b"name=\"tag\"junk"), id="invalid-disposition"),
    pytest.param(MEDIA_TYPE, BODY.replace(b"X-Part: first", b"X-Part: fir\x00st"), id="invalid-header-value"),
    pytest.param(MEDIA_TYPE + "; charset=latin-1", BODY, id="invalid-outer-charset"),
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
async def test_managed_materialization_closes_writer_before_returning_path(proto, monkeypatch):
    writers = []

    def capture_writer(**options):
        writer = NamedTemporaryFile(**options)
        writers.append(writer)
        return writer

    monkeypatch.setattr("webevel._body.NamedTemporaryFile", capture_writer)
    async with make_request(proto, body=BODY, method="POST", headers=_headers(BODY)) as (req, _):
        await _acquire(proto, req)
        path = req.POST["a"].materialize()
        [writer] = writers
        assert writer.closed
        assert path.read_bytes() == FIRST
    assert not path.exists()


@http_test
async def test_asgi_cancellation_does_not_leave_unpublished_managed_file(tmp_path, monkeypatch):
    loop = asyncio.get_running_loop()
    writer_exiting, resume_writer = asyncio.Event(), Event()

    class PausedWriter:
        def __init__(self, **options):
            self.writer = NamedTemporaryFile(dir=tmp_path, **options)
            self.name = self.writer.name
            self.write = self.writer.write

        def __enter__(self):
            return self.writer.__enter__()

        def __exit__(self, *exc_info):
            loop.call_soon_threadsafe(writer_exiting.set)
            try:
                assert resume_writer.wait(15), "test did not release the paused writer"
            finally:
                self.writer.__exit__(*exc_info)

    monkeypatch.setattr("webevel._body.NamedTemporaryFile", PausedWriter)
    async with make_request("asgi", body=BODY, method="POST", headers=_headers(BODY)) as (req, _):
        await req.read_params()
        worker = asyncio.create_task(asyncio.to_thread(req.POST["a"].materialize))

        async def controller():
            try:
                await asyncio.shield(worker)
            finally:
                await req.close()

        task = asyncio.create_task(controller())
        try:
            await asyncio.wait_for(writer_exiting.wait(), 5)
            [path] = tmp_path.iterdir()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 5)
        finally:
            resume_writer.set()
            if not task.done():
                task.cancel()
            await asyncio.gather(task, worker, return_exceptions=True)
        with pytest.raises(ValueError, match="closed upload"):
            worker.result()
        assert not path.exists()


@pytest.mark.parametrize("managed", [False, True], ids=["caller-path", "managed-path"])
@http_test
async def test_materialize_removes_partial_output_on_write_failure(proto, managed, tmp_path, monkeypatch):
    failure = OSError(ENOSPC, "simulated full disk")

    def fail_after_partial_write(output):
        write = output.write

        def write_partial(data):
            write(data[:3])
            output.flush()
            with open(output.name, "rb") as partial:
                assert partial.read() == FIRST[:3]
            raise failure

        output.write = write_partial
        return output

    async with make_request(proto, body=BODY, method="POST", headers=_headers(BODY)) as (req, _):
        await _acquire(proto, req)
        upload = req.POST["a"]
        owned = upload.materialize(tmp_path / "owned")
        assert upload.file.read(2) == FIRST[:2]
        with monkeypatch.context() as filesystem:
            if managed:
                filesystem.setattr("webevel._body.NamedTemporaryFile", lambda **options:
                                   fail_after_partial_write(NamedTemporaryFile(dir=tmp_path, **options)))
            else:
                open_path = Path.open
                filesystem.setattr(Path, "open", lambda path, *args, **kwargs:
                                   fail_after_partial_write(open_path(path, *args, **kwargs)))
            with pytest.raises(OSError) as caught:
                upload.materialize(None if managed else tmp_path / "partial")
            assert caught.value is failure
        assert list(tmp_path.iterdir()) == [owned]
        assert req.body == BODY
        assert upload.file.tell() == 2
        assert upload.file.read() == FIRST[2:]
    assert owned.read_bytes() == FIRST


@pytest.mark.parametrize("copy_destination", [False, True], ids=["same-scope", "copy-scope"])
@http_test
async def test_explicit_materialization_survives_reuse_of_former_managed_path(
        proto, copy_destination, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    async with make_request(proto, body=BODY, method="POST", headers=_headers(BODY)) as (req, _):
        await _acquire(proto, req)
        former_managed = req.POST["a"].materialize()
        moved = former_managed.rename(tmp_path / "moved")
        alias_dir = tmp_path / "alias"
        alias_dir.mkdir()
        destination = alias_dir / ".." / former_managed.name
        writer = req.copy() if copy_destination else req
        assert writer.POST["b"].materialize(destination) == destination
    assert former_managed.read_bytes() == SECOND
    assert moved.read_bytes() == FIRST


@http_test
async def test_explicit_upload_from_independent_request_survives_managed_path_reuse(proto, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    async with make_request(proto, body=BODY, method="POST", headers=_headers(BODY)) as (owner, _):
        await _acquire(proto, owner)
        destination = owner.POST["a"].materialize()
        moved = destination.rename(tmp_path / "moved")
        async with make_request(proto, body=BODY, method="POST", headers=_headers(BODY)) as (writer, _):
            await _acquire(proto, writer)
            assert writer.POST["b"].materialize(destination) == destination
        assert destination.read_bytes() == SECOND
    assert destination.read_bytes() == SECOND
    assert moved.read_bytes() == FIRST


def test_explicit_upload_retires_former_owner_before_writing(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    with (closing(Request.blank(method="POST", content_type=MEDIA_TYPE, body=BODY)) as owner,
          closing(Request.blank(method="POST", content_type=MEDIA_TYPE, body=BODY)) as writer):
        owner.read_params()
        writer.read_params()
        destination = owner.POST["a"].materialize()
        destination.unlink()
        open_path = Path.open

        def close_owner_during_write(path, *args, **kwargs):
            output = open_path(path, *args, **kwargs)
            write = output.write

            def write_after_close(data):
                executor.submit(owner.close).result(timeout=5)
                return write(data)

            output.write = write_after_close
            return output

        with ThreadPoolExecutor(max_workers=1) as executor, monkeypatch.context() as filesystem:
            filesystem.setattr(Path, "open", close_owner_during_write)
            assert writer.POST["b"].materialize(destination) == destination
        assert destination.read_bytes() == SECOND


@http_test
async def test_upload_type_excludes_parameters_without_changing_content_type_header(proto):
    content_type = "Text/Plain ; charset=UTF-8"
    envelope = BODY.replace(b"application/x-test", content_type.encode("ascii"))
    async with make_request(proto, body=envelope, method="POST", headers=_headers(envelope)) as (req, _):
        await _acquire(proto, req)
        upload = req.POST["a"]
        assert upload.type == "Text/Plain"
        assert upload.headers["Content-Type"] == content_type
        assert upload.value == FIRST


@http_test
async def test_multipart_accepts_headers_spanning_scan_windows(proto):
    large = b'x' * (128 * 1024)
    envelope = (b'--step10\r\nContent-Disposition: form-data; name="a"; filename="a"\r\n'
                b'X-Large: ' + large + b'\r\n--step10-like: header\r\n\r\n' + FIRST + b'\r\n--step10--\r\n')
    async with make_request(proto, body=envelope, method="POST", headers=_headers(envelope)) as (req, _):
        await _acquire(proto, req)
        assert req.POST["a"].headers["x-large"] == large.decode()
        assert req.POST["a"].headers["--step10-like"] == "header"
        assert req.POST["a"].value == FIRST


@pytest.mark.parametrize("tail", [
    pytest.param(b'\r\n--step10--\r\n', id="final"),
    pytest.param(b'\r\n' + TEXT_PART + b'--step10--\r\n', id="next-part"),
    pytest.param(b'\r\n\r\n--step10--\r\n', id="blank-line-in-payload"),
])
@http_test
async def test_multipart_rejects_missing_header_separator_before_large_payload(proto, tail):
    envelope = (b'--step10\r\nContent-Disposition: form-data; name="a"; filename="a"\r\n'
                + b'x' * (2 * 1024 * 1024) + tail)
    async with make_request(proto, body=envelope, method="POST", headers=_headers(envelope)) as (req, _):
        await _acquire(proto, req, fill_only=True)
        with pytest.raises(exc.HTTPBadRequest):
            _ = req.POST
        assert req.body == envelope


@http_test
async def test_drop_closes_spool_when_only_managed_path_remains(proto, monkeypatch):
    def capture_spool(**options):
        spool = SpooledTemporaryFile(**options)
        spools.append(spool)
        return spool

    spools = []
    monkeypatch.setattr("webevel._body.SpooledTemporaryFile", capture_spool)
    payload = b'a' * (2 * 1024 * 1024)
    envelope = BODY.replace(FIRST, payload)
    async with make_request(proto, body=envelope, method="POST", headers=_headers(envelope)) as (req, _):
        await _acquire(proto, req)
        path = req.POST["a"].materialize()
        [spool] = spools
        assert not spool.closed
        if proto == "wsgi":
            req.body_io.drop()
        else:
            await req.body_io.drop()
        assert spool.closed
        assert path.read_bytes() == payload
    assert not path.exists()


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


@http_test
async def test_disk_backed_multipart_views_survive_reparse_and_drop(proto):
    first_head = b'--step10\r\nContent-Disposition: form-data; name="a"; filename="a"\r\n\r\n'
    # Put a false close across a scan window, and the next part beyond spool rollover.
    first = b'a' * (65536 - len(first_head) - 3) + b'\r\n--step10--wrong\r\n' + b'b' * (1024 * 1024) + b'end'
    second_head = b'\r\n--step10 \t\r\nContent-Disposition: form-data; name="a"; filename="b"\r\n\r\n'
    envelope = first_head + first + second_head + SECOND + b'\r\n--step10--'
    async with make_request(proto, body=envelope, method="POST", headers=_headers(envelope)) as (req, wire):
        await _acquire(proto, req, fill_only=True)
        reads = _body_reads(proto, wire)
        a, b = req.POST.getall("a")
        assert (a.size, b.size) == (len(first), len(SECOND))
        assert a.file.seek(-3, io.SEEK_END) == len(first) - 3
        assert b.file.read(2) == SECOND[:2]
        assert req.body_io.file.read(len(first_head)) == first_head
        assert a.file.read(20) == b'end'
        assert b.file.read(20) == SECOND[2:]
        assert b"".join(a.stream) == first
        assert a.file.read(1) == b""

        req.headers["Content-Type"] = "application/x-www-form-urlencoded"
        with pytest.raises(exc.HTTPBadRequest):
            _ = req.POST
        req.headers["Content-Type"] = MEDIA_TYPE + "; charset=utf8"
        new_a, _ = req.POST.getall("a")
        assert new_a.file.read(2) == b"aa"
        assert a.file.tell() == len(first)
        assert _body_reads(proto, wire) == reads

        path = new_a.materialize()
        cursor = new_a.file
        del new_a
        copy = req.copy()
        copied_path = copy.POST["a"].materialize()
        assert copied_path.read_bytes() == SECOND
        if proto == "wsgi":
            copy.body_io.drop()
            copy.close()
            req.body_io.drop()
        else:
            await copy.body_io.drop()
            await copy.close()
            await req.body_io.drop()
        assert not copied_path.exists()
        assert path.read_bytes() == first
        assert cursor.read(2) == b"aa"
        assert b.peek(4) == SECOND
    _assert_upload_released(path, cursor)
    assert a.file.closed and b.file.closed


@http_test
async def test_multipart_accepts_mime_framing_and_folded_part_headers(proto):
    media_type = 'multipart/form-data; boundary="part : one"'
    envelope = (
        b'preamble\r\n--part : one \t\r\n'
        b'Content-Disposition: form-data;\r\n\tname="key;\\\"quoted"\r\n'
        b'Content-Type: text/plain;\r\n charset="utf8"\r\n\r\n'
        b'line 1\nline 2\r\n--part : one--\t\r\nepilogue'
    )
    async with make_request(proto, body=envelope, method="POST", headers=_headers(envelope, media_type)) as (req, _):
        await _acquire(proto, req)
        assert list(req.POST.items()) == [('key;"quoted', 'line 1\nline 2')]
        assert req.body == envelope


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


def test_wsgi_response_producer_keeps_upload_alive_on_start_failure():
    primary = OSError("start failed")
    activity = []
    starts = []

    def start_response(status, headers, exc_info=None):
        starts.append(status)
        raise primary

    wire = wsgi_environ(method="POST", body=BODY, headers=_headers(BODY))
    with wire["wsgi.input"] as source:
        req = Request.from_wsgi(wire)
        try:
            req.read_params()
            upload = req.POST["a"]
            cursor = upload.file
            path = upload.materialize()

            class Producer:
                def __iter__(self):
                    return iter(lambda: cursor.read(4), b"")

                def close(self):
                    assert upload.peek(2) == FIRST[:2]
                    assert path.read_bytes() == FIRST
                    activity.append("producer-closed")
                    raise RuntimeError("producer cleanup failed")

            response = Response()
            response.body_io.stream = Producer()
            with pytest.raises(OSError) as caught:
                with closing(response(wire, start_response)) as iterable:
                    list(iterable)
            assert caught.value is primary
        finally:
            req.close()
            activity.append("request-closed")
        assert not source.closed
    assert starts == ["200 OK"]
    assert activity == ["producer-closed", "request-closed"]
    _assert_upload_released(path, cursor)


@pytest.mark.parametrize("ending", ["complete", "cancel", "send-failure"])
@http_test
async def test_asgi_response_producer_keeps_upload_alive_until_finalization(ending):
    first_payload, resume = asyncio.Event(), asyncio.Event()
    primary = OSError("send failed")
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
            if ending == "send-failure":
                raise primary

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
        elif ending == "send-failure":
            resume.set()
            with pytest.raises(OSError) as caught:
                await task
            assert caught.value is primary
            assert sent == [start, *interim]
        else:
            resume.set()
            assert logical_response("asgi", await task)[2] == FIRST
        assert activity[-2:] == ["producer-closed", "request-closed"]
        if ending != "complete":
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


@http_test
async def test_multipart_after_content_type_change_and_restore(proto):
    async with make_request(proto, method="POST", body=BODY, headers=_headers(BODY)) as (req, wire):
        await _acquire(proto, req, fill_only=True)
        reads = _body_reads(proto, wire)
        old = req.POST['a'].file
        assert old.read(1) == FIRST[:1]
        req.headers['X-Unrelated'] = 'kept'
        assert req.POST['a'].file.read(1) == FIRST[1:2]

        req.content_type = 'text/plain'
        req.headers['Content-Type'] = MEDIA_TYPE
        fresh = req.params['a'].file
        assert fresh.read() == FIRST
        assert old.read() == FIRST[2:]
        assert _body_reads(proto, wire) == reads
