"""Buffered body replay and request-owned cleanup before emission."""

from concurrent.futures import ThreadPoolExecutor
from tempfile import SpooledTemporaryFile
from threading import Event

import pytest

from conftest import http_test, make_request
from webevel import Request, exc


@http_test
async def test_saved_buffered_stream_can_be_iterated_twice(proto):
    body = b'first\nsecond'
    async with make_request(proto, method='POST', body=body,
                            headers={'Content-Length': str(len(body))}) as (request, _):
        if proto == 'asgi':
            await request.body_io.fill()
            stream = request.body_io.stream
            for _ in range(2):
                assert b''.join([chunk async for chunk in stream]) == body
        else:
            request.body_io.fill()
            stream = request.body_io.stream
            for _ in range(2):
                assert b''.join(stream) == body


@pytest.mark.parametrize('buffered', [False, True], ids=['live-reader', 'buffered'])
@http_test
async def test_original_close_invalidates_remaining_copies(proto, buffered):
    body = b'a' * 1_048_577
    async with make_request(proto, method='POST', body_chunks=[b'a', body[1:]],
                            headers={'Content-Length': str(len(body))}) as (request, wire):
        clone = request.copy()
        try:
            if buffered:
                if proto == 'asgi':
                    await clone.body_io.fill()
                else:
                    clone.body_io.fill()
                reader = clone.body_io.file
                assert reader.read(1) == b'a'
                if proto == 'asgi':
                    await request.body_io.drop()
                else:
                    request.body_io.drop()
                assert clone.body == body
            elif proto == 'asgi':
                reader = aiter(clone.body_io.stream)
                assert await anext(reader) == b'a'
            else:
                reader = clone.body_io.file
                assert reader.read(1) == b'a'

            reads = wire[1].calls if proto == 'asgi' else wire['wsgi.input'].reads
            if proto == 'asgi':
                assert await request.close() is None
                assert await request.close() is None
            else:
                assert request.close() is None
                assert request.close() is None
                assert not wire['wsgi.input'].closed
            assert clone.body_io.is_consumed
            with pytest.raises(exc.BodyConsumedError):
                _ = clone.body
            if buffered or proto == 'wsgi':
                assert reader.closed
            else:
                with pytest.raises(exc.BodyConsumedError):
                    await anext(reader)
            assert (wire[1].calls if proto == 'asgi' else wire['wsgi.input'].reads) == reads
        finally:
            if proto == 'asgi':
                await clone.close()
            else:
                clone.close()


def test_overlapping_buffered_copy_reads_keep_independent_cursors(monkeypatch):
    first_offset, second_offset = 1, 1_048_576
    first_positioned, second_started, second_positioned, first_done = (Event() for _ in range(4))
    seek = SpooledTemporaryFile.seek

    def interleaved_seek(spool, offset, *args):
        position = seek(spool, offset, *args)
        if offset == first_offset:
            first_positioned.set()
            assert second_started.wait(2)
            # With serialized reads, the second seek cannot run until this read returns.
            second_positioned.wait(1)
        elif offset == second_offset:
            second_positioned.set()
            assert first_done.wait(2)
        return position

    request = Request.blank(body=b'a' * second_offset + b'b' * 8192)
    try:
        request.body_io.fill()
        first, second = request.copy(), request.copy()
        first_file, second_file = first.body_io.file, second.body_io.file
        first_file.seek(first_offset)
        second_file.seek(second_offset)
        monkeypatch.setattr(SpooledTemporaryFile, 'seek', interleaved_seek)

        def read_second():
            second_started.set()
            return second_file.read(16)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first_read = pool.submit(first_file.read, 16)
            first_read.add_done_callback(lambda _: first_done.set())
            assert first_positioned.wait(2)
            second_read = pool.submit(read_second)
            assert first_read.result(3) == b'a' * 16
            assert second_read.result(3) == b'b' * 16
        assert first_file.tell() == first_offset + 16
        assert second_file.tell() == second_offset + 16
    finally:
        request.close()
