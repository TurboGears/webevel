"""Line reads from WSGI input before and after buffering."""

from io import BytesIO

import pytest

from conftest import wsgi_environ
from webevel import Request, exc


def test_live_wsgi_readline_uses_bounded_source_reads():
    first = b'x\n'
    long_line = b'a' * (256 * 1024) + b'\n'
    body = first + long_line + b'tail'
    env = wsgi_environ(method='POST', body=body + b'outside\n', headers={'Content-Length': str(len(body))})
    with env['wsgi.input'] as source:
        req = Request.from_wsgi(env)
        try:
            reader = req.body_io.file
            assert reader.readline(0) == b''
            assert source.reads == 0
            assert req.body_io.peek(64 * 1024) == body[:64 * 1024]
            reads = source.reads

            assert reader.readline() == first
            assert source.reads == reads
            assert reader.readline() == long_line
            assert source.reads == reads + 1
            assert reader.readline(2) == b'ta'
            assert reader.readline() == b'il'
            assert reader.readline() == b''
            assert source.reads == reads + 3
            assert source.read() == b'outside\n'
        finally:
            req.close()


@pytest.mark.parametrize('truncated', [False, True])
def test_wsgi_readline_accepts_an_unsized_gateway(truncated):
    class UnsizedInput(BytesIO):
        def readline(self):
            return super().readline()

    body = b'head\nx\nrest'
    length = len(body) + truncated
    env = wsgi_environ(method='POST', headers={'Content-Length': str(length)})
    with UnsizedInput(body if truncated else body + b'outside\n') as source:
        env['wsgi.input'] = source
        req = Request.from_wsgi(env)
        try:
            assert req.body_io.peek(2) == b'he'
            reader = req.body_io.file
            assert reader.readline() == b'head\n'
            assert reader.read(1) == b'x'
            assert reader.readline() == b'\n'
            if truncated:
                with pytest.raises(exc.DisconnectionError):
                    reader.readline()
            else:
                assert reader.readline() == b'rest'
                assert reader.read() == b''
                assert source.read() == b'outside\n'
        finally:
            req.close()


def test_wsgi_readline_fallback_stays_within_the_gateway_boundary():
    line = b'a' * (256 * 1024) + b'\n'
    body = line + b'tail\n'
    requested_sizes = []

    class UnsizedInput(BytesIO):
        def readline(self, *args):
            return self._readline(*args)

        def _readline(self):
            return super().readline()

        def read(self, size=-1):
            assert 0 < size <= len(body) - self.tell()
            requested_sizes.append(size)
            return super().read(size)

    env = wsgi_environ(method='POST', headers={'Content-Length': str(len(body))})
    with UnsizedInput(body + b'outside\n') as source:
        env['wsgi.input'] = source
        req = Request.from_wsgi(env)
        try:
            reader = req.body_io.file
            assert reader.readline() == line
            assert len(requested_sizes) > 1
            assert reader.read(2) == b'ta'
            assert reader.readline() == b'il\n'
            assert reader.read() == b''
            assert source.readline() == b'outside\n'
        finally:
            req.close()


def test_wsgi_cursor_opened_before_fill_reads_buffered_lines():
    long_line = b'a' * (2 * 1024 * 1024) + b'\n'
    body = long_line + b'tail\nend'
    env = wsgi_environ(method='POST', body=body, headers={'Content-Length': str(len(body))})
    with env['wsgi.input'] as source:
        req = Request.from_wsgi(env)
        try:
            reader = req.body_io.file
            req.body_io.fill()
            reads = source.reads

            assert reader.readline() == long_line
            assert reader.tell() == len(long_line)
            assert reader.readline(2) == b'ta'
            assert reader.readline() == b'il\n'
            assert reader.readline() == b'end'
            assert reader.readline() == b''
            reader.seek(len(long_line))
            assert reader.readline() == b'tail\n'
            assert source.reads == reads
        finally:
            req.close()
