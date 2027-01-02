"""Buffered body replay and request-owned cleanup before emission."""

import pytest

from conftest import http_test, make_request
from webevel import exc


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
