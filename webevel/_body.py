"""Body acquisition, replay and ownership for HTTP requests and responses."""

import asyncio
import re
from collections.abc import AsyncIterable, Iterable
from contextlib import suppress
from functools import cached_property
from io import BufferedReader, RawIOBase, SEEK_CUR, SEEK_END, SEEK_SET, UnsupportedOperation
from operator import index
from tempfile import SpooledTemporaryFile
from threading import Lock
from weakref import WeakSet, ref

_CHUNK_SIZE = 64 * 1024
_SPOOL_SIZE = 1024 * 1024


class BodyIO:
    """A body handle with its own file cursor over shared input and storage."""

    def __init__(self):
        self._attach(_Body())

    @property
    def is_async(self):
        return self._body.is_async

    @property
    def is_buffered(self):
        return not self._released and self._body.phase == 'buffered'

    @property
    def is_streaming(self):
        return not self._released and self._body.phase == 'live'

    @property
    def is_consumed(self):
        return not (self.is_buffered or self.is_streaming)

    @property
    def file(self):
        if self._file is None or self._file.closed:
            self._check_available()
            if self.is_buffered:
                self._file = BufferedReader(_BodyFile(self))
            elif isinstance(self._body.source, _WSGIInput):
                self._file = _BodyFile(self)
            else:
                raise BodyNotBufferedError('The body has not been buffered')
        return self._file

    @property
    def stream(self):
        body = self._body
        if self.is_buffered:
            if body.data is not None:
                return (body.data,)
            return _BufferedStream(self, body)
        return self._stream_async(body) if body.is_async else self._stream_sync(body)

    def fill(self):
        return self._acquire_async(None) if self.is_async else self._acquire_sync(None)

    def peek(self, n):
        return self._acquire_async(n) if self.is_async else self._acquire_sync(n)

    def drop(self):
        return self._drop_async() if self.is_async else self._drop_sync()

    @classmethod
    def _incoming(cls, source, lengths, input_terminated, is_asgi, limit):
        io = cls.__new__(cls)
        adapter = _ASGIInput(source, lengths) if is_asgi else _WSGIInput(source, lengths, input_terminated)
        io._attach(_Body(adapter, is_async=is_asgi, limit=limit))
        return io

    def _copy(self):
        clone = BodyIO.__new__(BodyIO)
        clone._attach(self._body)
        if self._released:
            clone._release()
        return clone

    def _close_owner(self):
        return self._drop_async(owner=True) if self.is_async else self._drop_sync(owner=True)

    def _check_replaceable(self):
        if self._body.source is not None or self._body.acquiring:
            raise RuntimeError('Drop the attached response producer before replacing it')

    def _replace(self, data):
        self._replace_with(_Body(data=data))
        self._filled(len(data))

    def _replace_producer(self, producer, encode):
        is_async = isinstance(producer, AsyncIterable)
        if not is_async and not isinstance(producer, Iterable):
            raise TypeError('Expected an iterable of body chunks')
        self._replace_with(_Body(_ProducerInput(producer, encode), is_async=is_async))

    def _replace_with(self, body):
        self._check_replaceable()
        self._body.dispose_sync()
        self._attach(body)

    def _attach(self, body):
        self._body = body
        self._file = None
        # A parsed form belongs to this handle, not to the storage shared by copies.
        self._form_cache = None
        self._released = False
        body.handles.add(self)

    def _clear_views(self):
        self._form_cache = None
        if self._file is not None:
            self._file.close()
            self._file = None

    def _release(self):
        self._clear_views()
        self._released = True
        self._body.handles.discard(self)

    def _drop_sync(self, owner=False):
        self._release()
        if owner or not self._body.handles:
            self._body.dispose_sync()

    async def _drop_async(self, owner=False):
        self._release()
        if owner or not self._body.handles:
            await self._body.dispose_async(explicit=True)

    def _holds(self, body):
        return not self._released and self._body is body

    def _check_available(self, body=None):
        if self.is_consumed or (body is not None and not self._holds(body)):
            raise BodyConsumedError('The body has been consumed')

    def _check_buffered(self):
        self._check_available()
        if not self.is_buffered:
            raise BodyNotBufferedError('The body has not been buffered')

    def _buffered_bytes(self):
        self._check_buffered()
        return self._body.read_at(0, -1)

    def _prepare_acquisition(self, size):
        if size is not None and size < 0:
            raise ValueError('Peek size must not be negative')
        self._check_available()
        body = self._body
        if self.is_buffered or size == 0:
            return False
        if body.acquiring:
            raise RuntimeError('Body acquisition is already in progress')
        if size is not None:
            body.check_limit(size)
        elif body.limit is not None:
            from .exc import HTTPBadRequest

            try:
                length = body.source.length
            except HTTPBadRequest:
                body.dispose_sync()  # Invalid original WSGI framing cannot be retried.
                raise
            if length is not None:
                body.check_limit(length)
        return True

    def _acquire_sync(self, size):
        body = self._body
        if not self._prepare_acquisition(size):
            return None if size is None else body.read_at(0, size)
        body.acquiring = True
        try:
            while size is None or body.size < size:
                chunk = body.source.read(_CHUNK_SIZE if size is None else min(_CHUNK_SIZE, size - body.size))
                if chunk is None:
                    break
                if chunk:
                    body.retain(chunk)
            if size is not None:
                return body.read_at(0, size)
            body.close_source_sync()
            body.phase = 'buffered'
            self._filled(body.size)
        except BaseException:
            with suppress(Exception):
                body.dispose_sync()
            raise
        finally:
            body.acquiring = False

    async def _acquire_async(self, size):
        body = self._body
        if not self._prepare_acquisition(size):
            return None if size is None else body.read_at(0, size)
        body.acquiring = True
        try:
            while size is None or body.size < size:
                chunk = await body.source.receive()
                if body.phase != 'live':
                    raise BodyConsumedError('The body has been consumed')
                if chunk is None:
                    break
                if chunk:
                    await body.retain_async(chunk)
                    if body.phase != 'live':
                        raise BodyConsumedError('The body has been consumed')
            if size is not None:
                prefix = await body.read_at_async(0, size)
                if body.phase != 'live':
                    raise BodyConsumedError('The body has been consumed')
                return prefix
            await body.close_source_async()
            if body.phase != 'live':
                raise BodyConsumedError('The body has been consumed')
            body.phase = 'buffered'
            self._filled(body.size)
        except BaseException:
            with suppress(Exception, asyncio.CancelledError):
                await body.dispose_async()
            raise
        finally:
            body.acquiring = False

    def _filled(self, size):
        pass

    def _stream_sync(self, body):
        self._check_available(body)
        if self.is_buffered:
            yield from self._replay(body)
            return
        reader = object()
        body.reserve(reader)
        try:
            offset = 0
            while offset < body.size:
                self._check_reader(body, reader)
                chunk = body.read_at(offset, _CHUNK_SIZE)
                offset += len(chunk)
                yield chunk
            while True:
                self._check_reader(body, reader)
                chunk = body.source.read(_CHUNK_SIZE)
                if chunk is None:
                    break
                yield chunk
        except Exception:
            if self._holds(body) and body.reader is reader:
                with suppress(Exception):
                    body.dispose_sync()
            raise

    async def _stream_async(self, body):
        self._check_available(body)
        if self.is_buffered:
            for chunk in self._replay(body):
                yield chunk
            return
        reader = object()
        body.reserve(reader)
        try:
            offset = 0
            while offset < body.size:
                self._check_reader(body, reader)
                chunk = await body.read_at_async(offset, _CHUNK_SIZE)
                self._check_reader(body, reader)
                offset += len(chunk)
                yield chunk
            while True:
                self._check_reader(body, reader)
                chunk = await body.source.receive()
                self._check_reader(body, reader)
                if chunk is None:
                    break
                # Empty transport events do not split the stream; producer chunks are application data.
                if chunk or isinstance(body.source, _ProducerInput):
                    yield chunk
        except (Exception, asyncio.CancelledError):
            if self._holds(body) and body.reader is reader:
                with suppress(Exception, asyncio.CancelledError):
                    await body.dispose_async()
            raise

    def _replay(self, body):
        offset = 0
        while self._holds(body) and body.phase == 'buffered':
            if offset >= body.size:
                return
            yield body.read_at(offset, _CHUNK_SIZE)
            offset += _CHUNK_SIZE
        raise BodyConsumedError('The body has been consumed')

    def _check_reader(self, body, reader):
        if not self._holds(body) or body.reader is not reader:
            raise BodyConsumedError('The body has been consumed')


class BodyConsumedError(RuntimeError):
    """The complete body is no longer available."""


class BodyNotBufferedError(RuntimeError):
    """The body has not been buffered."""


class DisconnectionError(RuntimeError):
    """The incoming body ended before the transport completed it."""


class _Body:
    """The one source, reservation and retained store shared by all body handles."""

    def __init__(self, source=None, *, is_async=False, limit=None, data=None):
        self.source = source
        self.is_async = is_async
        self.limit = limit
        self.data = data
        self.phase = 'live' if source is not None else 'consumed' if data is None else 'buffered'
        self.size = 0 if data is None else len(data)
        self.handles = WeakSet()
        self.reader = None
        self.acquiring = False
        self.spool = None
        self.disk_backed = False
        self.pending = None

    def reserve(self, reader):
        if self.phase != 'live':
            raise BodyConsumedError('The body has been consumed')
        if self.acquiring:
            raise RuntimeError('Body acquisition is already in progress')
        self.reader = reader
        self.phase = 'consumed'

    def check_limit(self, size):
        if self.limit is not None and size > self.limit:
            from .exc import HTTPRequestEntityTooLarge

            raise HTTPRequestEntityTooLarge('The body exceeds the buffering limit')

    def retain(self, chunk):
        size = self._prepare_write(chunk)
        self.spool.write(chunk)
        self.size = size

    async def retain_async(self, chunk):
        size = self._prepare_write(chunk)
        if self.disk_backed:
            await self._disk(self.spool.write, chunk)
        else:
            self.spool.write(chunk)
        self.size = size

    def _prepare_write(self, chunk):
        size = self.size + len(chunk)
        self.check_limit(size)
        if self.spool is None:
            self._spool_read_lock = Lock()
            self.spool = SpooledTemporaryFile(max_size=_SPOOL_SIZE)
        self.disk_backed = size > _SPOOL_SIZE
        return size

    def read_at(self, offset, size, *, line=False):
        if self.data is not None:
            end = len(self.data) if size < 0 else offset + size
            if line:
                newline = self.data.find(b'\n', offset, end)
                if newline >= 0:
                    end = newline + 1
            return self.data[offset:end]
        if self.spool is None or size == 0:
            return b''
        return _read_spool(self.spool, self._spool_read_lock, offset, size, line=line)

    async def read_at_async(self, offset, size):
        if self.disk_backed:
            return await self._disk(_read_spool, self.spool, self._spool_read_lock, offset, size)
        return self.read_at(offset, size)

    def close_source_sync(self):
        source, self.source = self.source, None
        if isinstance(source, _ProducerInput):
            source.close()

    async def close_source_async(self, *, explicit=False):
        source, self.source = self.source, None
        if isinstance(source, _ProducerInput):
            if explicit and source.last_task_ref is not None:
                task = _current_task()
                if task is not None and task is not source.last_task_ref():
                    # Wait out cancellation only when drop crosses tasks after a completed pull.
                    await _settle(asyncio.create_task(source.aclose()))
                    return
            # Inline close preserves task-owned resources and native cancellation.
            await source.aclose()

    def _discard(self):
        for handle in list(self.handles):
            handle._clear_views()
        self.phase = 'consumed'
        self.reader = None
        self.data = None
        spool, self.spool = self.spool, None
        return spool

    def dispose_sync(self):
        spool = self._discard()
        try:
            if spool is not None:
                spool.close()
        finally:
            self.close_source_sync()

    async def dispose_async(self, *, explicit=False):
        spool = self._discard()
        try:
            if spool is not None and self.disk_backed:
                # Explicit close may overlap acquisition. Invalidate first, then settle the file operation.
                try:
                    if self.pending is not None:
                        with suppress(Exception):
                            await _settle(self.pending)
                finally:
                    await self._disk(spool.close)
            elif spool is not None:
                spool.close()
        finally:
            await self.close_source_async(explicit=explicit)

    async def _disk(self, operation, *args):
        future = asyncio.get_running_loop().run_in_executor(None, operation, *args)
        self.pending = future
        try:
            return await _settle(future)
        finally:
            if self.pending is future:
                self.pending = None


class _BufferedStream:
    def __init__(self, body_io, body):
        self._io = body_io
        self._body = body

    def __iter__(self):
        if self._body.is_async:
            raise TypeError('This body requires asynchronous iteration')
        return self._io._replay(self._body)

    def __aiter__(self):
        if not self._body.is_async:
            raise TypeError('This body requires synchronous iteration')
        return self._iterate_async()

    async def _iterate_async(self):
        for chunk in self._io._replay(self._body):
            yield chunk


class _BodyFile(RawIOBase):
    def __init__(self, body_io):
        self._io = body_io
        self._offset = 0
        self._reader = object()

    def readable(self):
        return True

    def seekable(self):
        return self._io.is_buffered

    def tell(self):
        if self.closed:
            raise ValueError('I/O operation on closed file')
        if not self.seekable():
            raise UnsupportedOperation('The body is not seekable')
        return self._offset

    def seek(self, offset, whence=SEEK_SET):
        if self.closed:
            raise ValueError('I/O operation on closed file')
        if not self.seekable():
            raise UnsupportedOperation('The body is not seekable')
        offset = index(offset)
        if whence == SEEK_CUR:
            offset += self._offset
        elif whence == SEEK_END:
            offset += self._io._body.size
        elif whence != SEEK_SET:
            raise ValueError('Invalid whence')
        if offset < 0:
            raise ValueError('Negative seek position')
        self._offset = offset
        return offset

    def read(self, size=-1):
        return self._read(size)

    def readline(self, size=-1):
        return self._read(size, line=True)

    def readinto(self, buffer):
        chunk = self.read(len(buffer))
        buffer[:len(chunk)] = chunk
        return len(chunk)

    def _read(self, size, *, line=False):
        if self.closed:
            raise ValueError('I/O operation on closed file')
        size = -1 if size is None else index(size)
        if size == 0:
            return b''
        io = self._io
        body = io._body
        if io.is_buffered:
            result = body.read_at(self._offset, size, line=line)
            self._offset += len(result)
            return result
        if body.reader is not self._reader:
            io._check_available()
            body.reserve(self._reader)
        io._check_reader(body, self._reader)
        try:
            prefix = body.read_at(self._offset, size, line=line)
            self._offset += len(prefix)
            if line and prefix.endswith(b'\n'):
                return prefix
            chunks = [prefix]
            remaining = -1 if size < 0 else size - len(prefix)
            while remaining != 0:
                count = remaining if line else (_CHUNK_SIZE if remaining < 0 else min(_CHUNK_SIZE, remaining))
                chunk = body.source.read(count, line=line)
                if chunk is None:
                    break
                chunks.append(chunk)
                if line and chunk.endswith(b'\n'):
                    break
                if remaining > 0:
                    remaining -= len(chunk)
            return b''.join(chunks)
        except BaseException:
            with suppress(Exception):
                body.dispose_sync()
            raise


class _WSGIInput:
    def __init__(self, source, lengths, input_terminated):
        self.source = source
        self.lengths = lengths
        self.input_terminated = input_terminated
        self._sized_readline = True
        self._lookahead = b''
        self._lookahead_offset = 0

    @cached_property
    def length(self):
        if self.lengths in ((), ('',)):
            return None if self.input_terminated else 0
        if len(self.lengths) == 1 and re.fullmatch(r'[0-9]+', self.lengths[0]):
            try:
                return int(self.lengths[0])
            except ValueError:
                pass
        from .exc import HTTPBadRequest

        raise HTTPBadRequest('Invalid Content-Length')

    @cached_property
    def remaining(self):
        return self.length

    def read(self, size, *, line=False):
        chunk, start = self._lookahead, self._lookahead_offset
        if not chunk:
            chunk = self._read_block(size, line=line)
            if chunk is None or not line or self._sized_readline:
                return chunk
            start = 0

        # Already framed: bytes left by a fallback read do not count against the boundary again.
        end = len(chunk) if size < 0 else min(len(chunk), start + size)
        if line:
            newline = chunk.find(b'\n', start, end)
            if newline >= 0:
                end = newline + 1
        self._lookahead = chunk if end < len(chunk) else b''
        self._lookahead_offset = end
        return chunk[start:end]

    def _read_block(self, size, *, line):
        if self.remaining == 0:
            return None
        if self.remaining is not None:
            size = self.remaining if size < 0 else min(size, self.remaining)
        chunk = self._readline(size) if line else self.source.read(size)
        if self.remaining is not None:
            if not chunk:
                raise DisconnectionError('The request body ended before Content-Length bytes arrived')
            self.remaining -= len(chunk)
        return chunk or None

    def _readline(self, size):
        if self._sized_readline:
            try:
                return self.source.readline(size)
            except TypeError:
                self._sized_readline = False
        # WSGI makes sized readline optional. Never use an unsized call to probe a framed body.
        return self.source.read(_CHUNK_SIZE if size < 0 else min(size, _CHUNK_SIZE))


class _ASGIInput:
    def __init__(self, receive, lengths):
        self._receive = receive
        self.lengths = lengths
        self.done = False

    @cached_property
    def length(self):
        from .exc import HTTPBadRequest

        try:
            return _parse_content_length(self.lengths)
        except HTTPBadRequest:
            return None

    async def receive(self):
        if self.done:
            return None
        event = await self._receive()
        if event['type'] == 'http.disconnect':
            raise DisconnectionError('The client disconnected before the final request event')
        self.done = not event.get('more_body', False)
        return event.get('body', b'')


class _ProducerInput:
    def __init__(self, producer, encode):
        self.producer = producer
        self.iterator = None
        self.encode = encode
        self.last_task_ref = None

    def read(self, size):
        if self.iterator is None:
            self.iterator = iter(self.producer)
        chunk = next(self.iterator, _END)
        return None if chunk is _END else self.encode(chunk)

    async def receive(self):
        # A drop overlapping an active pull must keep native cancellation.
        self.last_task_ref = None
        if self.iterator is None:
            self.iterator = aiter(self.producer)
        chunk = await anext(self.iterator, _END)
        task = _current_task()
        self.last_task_ref = ref(task) if task is not None else None
        return None if chunk is _END else self.encode(chunk)

    def close(self):
        close = getattr(self.producer, 'close', None) or getattr(self.iterator, 'close', None)
        if close is not None:
            close()

    async def aclose(self):
        aclose = getattr(self.producer, 'aclose', None) or getattr(self.iterator, 'aclose', None)
        if aclose is not None:
            await aclose()
        else:
            self.close()


_END = object()


def _read_spool(spool, lock, offset, size, *, line=False):
    # Protect the shared cursor, not the lifetime of the body or its views.
    with lock:
        position = spool.tell()
        try:
            spool.seek(offset)
            return spool.readline(size) if line else spool.read(size)
        finally:
            spool.seek(position)


def _current_task():
    try:
        return asyncio.current_task()
    except RuntimeError:
        return None


async def _settle(future):
    try:
        return await asyncio.shield(future)
    except asyncio.CancelledError:
        # Cancellation stops the waiter, not the work it is waiting for.
        while not future.done():
            with suppress(asyncio.CancelledError, Exception):
                await asyncio.shield(future)
        with suppress(asyncio.CancelledError, Exception):
            future.result()
        raise


def _parse_content_length(lengths):
    from .exc import HTTPBadRequest

    if not lengths:
        return None
    values = [value.strip(' \t') for field in lengths for value in field.split(',')]
    if not all(re.fullmatch(r'[0-9]+', value) for value in values):
        raise HTTPBadRequest('Invalid Content-Length')
    try:
        length = int(values[0])
        if any(int(value) != length for value in values[1:]):
            raise HTTPBadRequest('Conflicting Content-Length values')
    except ValueError as exc:
        raise HTTPBadRequest('Invalid Content-Length') from exc
    return length
