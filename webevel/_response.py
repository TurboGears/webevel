"""Protocol-independent HTTP response."""

import json
import re
from base64 import b64encode
from contextlib import aclosing, asynccontextmanager, suppress
from email.message import Message
from hashlib import md5

from ._body import BodyIO
from ._collections import _Headers
from ._cookies import _cookie_field
from ._header_values import (
    _TOKEN, _cache_control_property, _date_header, _header_property, _parse_content_range,
    _parse_etag, _serialize_content_range, _serialize_etag, _set_header,
)

_OMITTED = object()


class Response:
    """Protocol-independent HTTP response."""

    _default_status = 200
    _default_content_type = 'text/html'

    def __init__(self, body=_OMITTED, *, status=_OMITTED, status_code=_OMITTED,
                 headers=None, headerlist=None, text=_OMITTED, json_body=_OMITTED,
                 content_type=_OMITTED, charset=_OMITTED):
        if status is not _OMITTED and status_code is not _OMITTED:
            raise TypeError('Specify status or status_code, not both')
        if status is _OMITTED:
            status = self._default_status if status_code is _OMITTED else status_code
        self.status = status

        if sum(value is not _OMITTED for value in (body, text, json_body)) > 1:
            raise TypeError('Specify only one of body, text or json_body')
        if headerlist is not None:
            if headers is not None:
                raise TypeError('Specify headers or headerlist, not both')
            headers = headerlist
        self._headers = _Headers(headers if headers is not None else ())
        self._inferred_media_field = None
        self._inferred_charset_is_explicit = False

        # Default only the effective field, leaving other supplied pairs intact.
        if not self._headers._transform_last('Content-Type', _with_default_charset):
            media = content_type
            if media is _OMITTED:
                media = self._default_content_type if json_body is _OMITTED else 'application/json'
            self.content_type = media
            if content_type is _OMITTED and json_body is _OMITTED:
                self._inferred_media_field = self.headerlist[-1]
        if charset is not _OMITTED:
            self.charset = charset

        self._body_io = _ResponseBodyIO(self._headers)
        if json_body is not _OMITTED:
            self.json_body = json_body
        elif text is not _OMITTED:
            self.text = text
        else:
            self.body = self._default_body() if body is _OMITTED else body

    @property
    def status(self):
        return self._status

    @status.setter
    def status(self, value):
        if isinstance(value, int) and 100 <= value <= 599:
            value = str(int(value))
        if not isinstance(value, str):
            raise ValueError(f'Invalid HTTP status: {value!r}')
        code, separator, reason = value.partition(' ')
        if (not re.fullmatch(r'[1-5][0-9]{2}', code)
                or (separator and (not reason.strip() or '\r' in reason or '\n' in reason))):
            raise ValueError(f'Invalid HTTP status: {value!r}')
        number = int(code)
        if not separator:
            reason = _STATUS_REASONS.get(number, _GENERIC_REASONS[number // 100])
        self._status = f'{code} {reason}'

    @property
    def status_code(self):
        return int(self.status[:3])

    @status_code.setter
    def status_code(self, value):
        self.status = value

    status_int = status_code

    @property
    def headers(self):
        return self._headers

    @headers.setter
    def headers(self, value):
        self.headerlist = value

    @property
    def headerlist(self):
        return self._headers._headerlist

    @headerlist.setter
    def headerlist(self, value):
        # Augmented assignment writes the already-mutated list back to the property.
        if value is self._headers._headerlist:
            return
        self._headers._headerlist = value
        self._inferred_media_field = None

    @headerlist.deleter
    def headerlist(self):
        self._headers.clear()
        self._inferred_media_field = None

    @property
    def content_type(self):
        value = self.headers.get('Content-Type')
        return None if value is None else value.partition(';')[0].strip().lower()

    @content_type.setter
    def content_type(self, value):
        _set_header(self.headers, 'Content-Type', None if value is None else _with_default_charset(value))
        self._inferred_media_field = None

    @content_type.deleter
    def content_type(self):
        self.content_type = None

    @property
    def charset(self):
        return _charset_param(self.headers.get('Content-Type'))

    @charset.setter
    def charset(self, value):
        index = self._headers._last_index('Content-Type')
        if index is not None:
            inferred = self.headerlist[index] is self._inferred_media_field
            self._headers._transform_last('Content-Type', lambda field: _replace_charset(field, value))
            if inferred:
                self._inferred_media_field = self.headerlist[index]
                self._inferred_charset_is_explicit = value is not None
        elif value is not None:
            raise AttributeError('You cannot set the charset when no content-type is defined')

    @charset.deleter
    def charset(self):
        self.charset = None

    @property
    def content_length(self):
        value = self.headers.get('Content-Length')
        return None if value is None else int(value)

    @content_length.setter
    def content_length(self, value):
        _set_header(self.headers, 'Content-Length', None if value is None else str(value))

    @content_length.deleter
    def content_length(self):
        self.content_length = None

    location = _header_property('Location')
    content_disposition = _header_property('Content-Disposition')
    accept_ranges = _header_property('Accept-Ranges')
    date = _date_header('Date')
    last_modified = _date_header('Last-Modified')
    expires = _date_header('Expires')
    cache_control = _cache_control_property()
    content_range = _header_property('Content-Range', parse=_parse_content_range, serialize=_serialize_content_range)
    etag = _header_property('ETag', parse=_parse_etag, serialize=_serialize_etag)

    def md5_etag(self, body=None, set_content_md5=False):
        if body is None:
            body = self.body
        digest = b64encode(md5(body, usedforsecurity=False).digest()).decode('ascii')
        self.etag = digest.rstrip('=')
        if set_content_md5:
            self.headers['Content-MD5'] = digest

    def set_cookie(self, name, value='', max_age=None, path='/', domain=None, secure=False,
                   httponly=False, comment=None, expires=None, overwrite=False, samesite=None):
        field = _cookie_field(name, value, max_age, path, domain, secure, httponly, comment, expires, samesite)
        if overwrite:
            self.headerlist[:] = [pair for pair in self.headerlist
                                  if not (pair[0].lower() == 'set-cookie'
                                          and pair[1].partition('=')[0].strip(' \t') == name)]
        self.headers.add('Set-Cookie', field)

    def delete_cookie(self, name, path='/', domain=None):
        self.set_cookie(name, None, path=path, domain=domain)

    @property
    def body_io(self):
        return self._body_io

    @property
    def body(self):
        return self.body_io._buffered_bytes()

    @body.setter
    def body(self, value):
        self.body_io._check_replaceable()
        self.body_io._replace(_encode_body(value, self.charset))

    @property
    def text(self):
        return self.body.decode(self.charset or 'UTF-8')

    @text.setter
    def text(self, value):
        if not isinstance(value, str):
            raise TypeError('text must be str')
        self.body = value

    @property
    def json_body(self):
        return json.loads(self.body.decode('UTF-8'))

    @json_body.setter
    def json_body(self, value):
        self.body_io._check_replaceable()
        self.body = json.dumps(value).encode('UTF-8')
        index = self._headers._last_index('Content-Type')
        # Only the original inferred field may change; raw edits can explicitly
        # choose even the same spelling, and a removed field stays absent.
        if index is not None and self.headerlist[index] is self._inferred_media_field:
            media = 'application/json'
            if self._inferred_charset_is_explicit:
                media = _replace_charset(media, self.charset)
            self._headers._transform_last('Content-Type', lambda _: media)
            self._inferred_media_field = None

    def __call__(self, environ, start_response):
        length, stream = self.body_io._wsgi_stream()
        try:
            suppressed, headers = self._wire_headers(environ.get('REQUEST_METHOD'), self.status_code, length)
            status = self.status
            status.encode('latin-1')
            for _, value in headers:
                value.encode('latin-1')
            start_response(status, headers)
        except BaseException:
            with suppress(BaseException):
                stream.close()
            raise
        if suppressed:
            stream.close()
            return ()
        return stream

    async def asgi(self, scope, receive, send):
        async with self.body_io._asgi_stream() as (length, stream):
            status = self.status_code
            suppressed, headers = self._wire_headers(scope.get('method'), status, length)
            await send({'type': 'http.response.start', 'status': status, 'headers': [
                (name.lower().encode('ascii'), value.encode('latin-1')) for name, value in headers
            ]})
            if not suppressed:
                async for chunk in stream:
                    await send({'type': 'http.response.body', 'body': chunk, 'more_body': True})
            await send({'type': 'http.response.body', 'body': b'', 'more_body': False})

    def _default_body(self):
        return b''

    def _wire_headers(self, method, status, known_length):
        if status < 200 or status == 204 or (method == 'CONNECT' and status < 300):
            suppressed, length = True, None
        elif status == 205:
            suppressed, length = True, '0'
        elif status == 304:
            suppressed, length = True, None
        else:
            suppressed = method == 'HEAD'
            length = _OMITTED if known_length is None else str(known_length)

        # Project wire-only length changes without rewriting the ordered header view.
        fields = []
        for name, value in self.headerlist:
            if (not isinstance(name, str) or not re.fullmatch(_TOKEN, name)
                    or not isinstance(value, str) or any(c in value for c in '\r\n\0')):
                raise ValueError(f'Invalid HTTP header: {name!r}')
            if name.lower() == 'content-length' and length is not _OMITTED:
                if length is None:
                    continue
                value, length = length, None
            fields.append((name, value))
        if isinstance(length, str):
            fields.append(('Content-Length', length))
        return suppressed, fields


class _ResponseBodyIO(BodyIO):
    def __init__(self, headers):
        super().__init__()
        # Share only the headers so the body view cannot keep the response alive.
        self._headers = headers

    @BodyIO.stream.setter
    def stream(self, value):
        self._check_replaceable()
        if isinstance(value, (list, tuple)):
            charset = _charset_param(self._headers.get('Content-Type'))
            self._replace(b''.join(_encode_body(chunk, charset) for chunk in value))
        else:
            self._replace_producer(value, self._encode)
            _set_header(self._headers, 'Content-Length', None)

    def _wsgi_stream(self):
        body = self._prepare_emission(is_async=False)
        if body.reader is None:
            return body.size, self._replay(body)
        return None, _WSGIResponseIterator(self, body)

    @asynccontextmanager
    async def _asgi_stream(self):
        body = self._prepare_emission(is_async=True)
        reader = body.reader
        try:
            async with aclosing(self._stream_async(body, reader=reader)) as stream:
                yield body.size if reader is None else None, stream
        except BaseException:
            if reader is not None:
                with suppress(BaseException):
                    await body.dispose_async()
            raise
        else:
            if reader is not None:
                await body.dispose_async()

    def _prepare_emission(self, *, is_async):
        self._check_available()
        body = self._body
        if not self.is_buffered:
            if self.is_async != is_async:
                raise TypeError('WSGI requires a synchronous producer; ASGI requires an asynchronous producer')
            body.reserve(object())
        return body

    def _encode(self, chunk):
        return _encode_body(chunk, _charset_param(self._headers.get('Content-Type')))

    def _release(self):
        super()._release()
        _set_header(self._headers, 'Content-Length', None)

    def _filled(self, size):
        length = str(size)
        existing = self._headers.getall('Content-Length')
        if len(existing) == 1 and existing[0] and (existing[0].lstrip('0') or '0') == length:
            return
        _set_header(self._headers, 'Content-Length', length)


class _WSGIResponseIterator:
    def __init__(self, io, body):
        self._body = body
        self._chunks = io._stream_sync(body, reader=body.reader)

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return next(self._chunks)
        except StopIteration:
            self.close()
            raise
        except BaseException:
            with suppress(BaseException):
                self.close()
            raise

    def close(self):
        # The producer, unlike the chunk generator, needs closing even before iteration.
        if self._body is not None:
            body, self._body = self._body, None
            self._chunks.close()
            body.dispose_sync()


def _encode_body(value, charset):
    if isinstance(value, str):
        return value.encode(charset or 'UTF-8')
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value)
    raise TypeError('Body content must be str, bytes, bytearray or memoryview')


def _with_default_charset(value):
    if not isinstance(value, str):
        raise TypeError('Content-Type must be str')
    if value.lstrip().lower().startswith('text/') and _charset_param(value) is None:
        return f'{value}; charset=UTF-8'
    return value


def _charset_param(value):
    if value is None:
        return None
    # Inspect parameters without reserializing the caller's header value.
    message = Message()
    message['Content-Type'] = value
    return message.get_param('charset')


def _replace_charset(field, charset):
    # Match entire parameters so a semicolon in a quoted value is not a separator.
    replacement = '' if charset is None else f'; charset={charset}'

    def replace(match):
        nonlocal replacement
        if not re.match(r';\s*charset\s*=', match[0], re.IGNORECASE):
            return match[0]
        parameter, replacement = replacement, ''
        return parameter

    field = re.sub(r';(?:[^;"\r\n]|"(?:[^"\\]|\\.)*")*', replace, field)
    return field + replacement


# WebOb 1.8.11 reason phrases (see LICENSE for attribution).
_STATUS_REASONS = {
    100: 'Continue', 101: 'Switching Protocols', 102: 'Processing',
    200: 'OK', 201: 'Created', 202: 'Accepted', 203: 'Non-Authoritative Information',
    204: 'No Content', 205: 'Reset Content', 206: 'Partial Content', 207: 'Multi Status',
    226: 'IM Used',
    300: 'Multiple Choices', 301: 'Moved Permanently', 302: 'Found', 303: 'See Other',
    304: 'Not Modified', 305: 'Use Proxy', 307: 'Temporary Redirect', 308: 'Permanent Redirect',
    400: 'Bad Request', 401: 'Unauthorized', 402: 'Payment Required', 403: 'Forbidden',
    404: 'Not Found', 405: 'Method Not Allowed', 406: 'Not Acceptable',
    407: 'Proxy Authentication Required', 408: 'Request Timeout', 409: 'Conflict',
    410: 'Gone', 411: 'Length Required', 412: 'Precondition Failed',
    413: 'Request Entity Too Large', 414: 'Request URI Too Long', 415: 'Unsupported Media Type',
    416: 'Requested Range Not Satisfiable', 417: 'Expectation Failed', 418: "I'm a teapot",
    422: 'Unprocessable Entity', 423: 'Locked', 424: 'Failed Dependency', 426: 'Upgrade Required',
    428: 'Precondition Required', 429: 'Too Many Requests', 431: 'Request Header Fields Too Large',
    451: 'Unavailable for Legal Reasons',
    500: 'Internal Server Error', 501: 'Not Implemented', 502: 'Bad Gateway',
    503: 'Service Unavailable', 504: 'Gateway Timeout', 505: 'HTTP Version Not Supported',
    507: 'Insufficient Storage', 510: 'Not Extended', 511: 'Network Authentication Required',
}
_GENERIC_REASONS = ('', 'Continue', 'Success', 'Multiple Choices', 'Unknown Client Error',
                    'Unknown Server Error')
