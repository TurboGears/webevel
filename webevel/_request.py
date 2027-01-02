"""Protocol-independent HTTP request metadata."""

import json
import re
from copy import copy
from io import BytesIO
from ipaddress import IPv6Address
from urllib.parse import parse_qsl, quote, unquote_to_bytes, urlencode, urlsplit

from ._accept import _EncodingPreferences, _LanguagePreferences, _MediaPreferences
from ._body import BodyIO, _parse_content_length
from ._collections import MultiDict, _Headers, _MISSING, _Params
from ._cookies import _parse_cookies
from ._header_values import (
    _cache_control_property, _conditional_tags, _date_header, _header_property,
    _parse_authorization, _parse_if_range, _parse_range, _request_header,
    _serialize_authorization, _serialize_if_range, _serialize_range, _set_header,
)
from ._multipart import _MEDIA_TYPE, _parse_multipart, _require_utf8
from ._response import _charset_param, _replace_charset
from .exc import HTTPBadRequest

REQUEST_STATE = 'webevel.state'
_PATH_SAFE = "/~!$&'()*+,;=:@"
_URLENCODED = 'application/x-www-form-urlencoded'
_MULTIPART = 'multipart/form-data'
# Keep delimiters and whitespace as given so parsing cannot change the reference boundaries.
_URI_REFERENCE = re.compile(r'([A-Za-z][A-Za-z0-9+.-]*:)?(//[^/?#]*)?([^?#]*)(\?[^#]*)?(#.*)?', re.DOTALL)
_HOST = re.compile(
    r"(\[[0-9A-Fa-f:.]+\]|(?:[A-Za-z0-9._~!$&'()*+;=\-]|%[0-9A-Fa-f]{2})+)(?::([0-9]+))?"
)


class Request:
    """HTTP request metadata, available before acquiring the incoming body."""

    TRUST_PROXY = True
    MAX_BUFFERED_BODY_SIZE = 1024 ** 3
    MAX_FILES = 1000
    MAX_FIELDS = 1000
    MAX_FIELD_SIZE = 1024 ** 2
    url_encoding = 'UTF-8'
    websocket = None
    _state_snapshot = None

    @classmethod
    def from_wsgi(cls, environ):
        headers = _RequestHeaders(
            (name.removeprefix('HTTP_').replace('_', '-'), value)
            for name, value in environ.items()
            if name.startswith('HTTP_') or (name in ('CONTENT_TYPE', 'CONTENT_LENGTH') and value != '')
        )
        name, port = environ.get('SERVER_NAME'), environ.get('SERVER_PORT')
        listener = (name, int(port)) if name and port else None
        return cls._from_http(
            method=environ['REQUEST_METHOD'], scheme=environ['wsgi.url_scheme'],
            http_version=environ['SERVER_PROTOCOL'], listener=listener, peer=environ.get('REMOTE_ADDR'),
            mount=environ.get('SCRIPT_NAME', '').encode('latin-1'),
            path=environ.get('PATH_INFO', '').encode('latin-1'), raw_path=None,
            query=environ.get('QUERY_STRING', '').encode('latin-1'), headers=headers,
            state=environ.setdefault(REQUEST_STATE, {}), source=environ['wsgi.input'],
            original_lengths=(environ['CONTENT_LENGTH'],) if 'CONTENT_LENGTH' in environ else (),
            input_terminated=environ.get('wsgi.input_terminated', False),
        )

    @classmethod
    def from_asgi(cls, scope, receive, send):
        if scope['type'] != 'http':
            raise NotImplementedError('Only HTTP requests are supported')
        mount = scope.get('root_path', '')
        path = scope['path']
        if mount and (path == mount or path.startswith(mount + '/')):
            path = path[len(mount):]
        listener = scope.get('server')
        client = scope.get('client')
        headers = _RequestHeaders((name.decode('latin-1'), value.decode('latin-1'))
                                  for name, value in scope.get('headers', ()))
        return cls._from_http(
            method=scope['method'], scheme=scope.get('scheme', 'http'),
            http_version=f"HTTP/{scope['http_version']}",
            listener=listener if listener and listener[1] is not None else None,
            peer=client[0] if client else None, mount=mount, path=path, raw_path=scope.get('raw_path'),
            query=scope.get('query_string', b''), headers=headers, state=scope.setdefault('state', {}),
            source=receive, original_lengths=tuple(headers.getall('Content-Length')), is_asgi=True,
        )

    @classmethod
    def blank(cls, path='/', *, base_url=None, method='GET', headers=None, body=b'', content_type=None):
        mount = ''
        origin = ''
        scheme = 'http'
        if not path.startswith('/'):
            parts = urlsplit(path)
            if parts.scheme:
                if parts.scheme not in ('http', 'https') or not parts.netloc:
                    raise ValueError('Expected an HTTP URL')
                scheme, origin = parts.scheme, parts.netloc
                path = parts.path + ('?' + parts.query if parts.query else '')
        if base_url is not None:
            base = urlsplit(base_url)
            if '?' in base_url or '#' in base_url:
                raise ValueError('base_url cannot contain a query or fragment')
            if base.scheme and (base.scheme not in ('http', 'https') or not base.netloc):
                raise ValueError('Expected an HTTP base URL')
            if base.netloc:
                scheme, origin = base.scheme or scheme, base.netloc
            mount = base.path
        path, _, query = path.partition('#')[0].partition('?')
        default_port = _default_port(scheme)
        if origin:
            try:
                name, port = _parse_authority(origin, default_port)
            except HTTPBadRequest as exc:
                raise ValueError('Invalid HTTP origin') from exc
        else:
            name, port = 'localhost', default_port
        headers = _RequestHeaders(() if headers is None else headers)
        if content_type is not None:
            headers.setdefault('Content-Type', content_type)
        headers.setdefault('Content-Length', str(len(body)))
        return cls._from_http(
            method=method, scheme=scheme, http_version='HTTP/1.0', listener=(name, int(port)), peer=None,
            mount=unquote_to_bytes(mount), path=unquote_to_bytes(path), raw_path=(mount + path).encode('utf-8'),
            query=query, headers=headers, state={}, source=BytesIO(body),
            original_lengths=tuple(headers.getall('Content-Length')),
        )

    def copy(self):
        clone = copy(self)
        clone._body_io = self.body_io._copy()
        clone._owns_body = False
        clone._headers = _RequestHeaders(self._headers.items())
        if self._query is not None and self._query._changed:
            clone._query_text = self.query_string
        clone._query = None
        clone._state = dict(self._state)
        state_property = type(self).state
        if (state_property is not Request.state and isinstance(state_property, property)
                and state_property.fset is None):
            clone._state_snapshot = dict(self.state)
        return clone

    def close(self):
        return self.body_io._close(owner=self._owns_body)

    @property
    def headers(self):
        return self._headers

    @property
    def state(self):
        return self._state

    def __getattribute__(self, name):
        if name == 'state':
            # Bypass a copied subclass's read-only property without changing its backing attributes.
            snapshot = super().__getattribute__('_state_snapshot')
            if snapshot is not None:
                return snapshot
        return super().__getattribute__(name)

    @property
    def body_io(self):
        return self._body_io

    @property
    def body(self):
        return self.body_io._buffered_bytes()

    @property
    def text(self):
        body, charset = self.body, self.charset
        try:
            return body.decode(charset)
        except (UnicodeError, LookupError) as exc:
            raise HTTPBadRequest('Invalid text body encoding') from exc

    @property
    def json_body(self):
        body = self.body
        try:
            return json.loads(body)
        except (ValueError, RecursionError) as exc:
            raise HTTPBadRequest('Invalid JSON body') from exc

    @property
    def server_name(self):
        if self._listener is not None:
            return self._listener[0]
        return self._authority()[1]

    @property
    def server_port(self):
        if self._listener is not None:
            return self._listener[1]
        return int(self.host_port)

    @property
    def client_addr(self):
        if self.TRUST_PROXY:
            forwarded = self.headers.getall('X-Forwarded-For')
            if forwarded:
                return forwarded[0].partition(',')[0].strip()
        return self.remote_addr

    @property
    def host(self):
        return self._authority()[0]

    @property
    def host_port(self):
        return self._authority()[2]

    @property
    def host_url(self):
        _, name, port = self._authority()
        authority = _bracket_host(name)
        if int(port) != int(_default_port(self.scheme)):
            authority = f'{authority}:{port}'
        return f'{self.scheme}://{authority}'

    @property
    def script_name(self):
        return self._routing_text(self._mount)

    @script_name.setter
    def script_name(self, value):
        self._mount = value

    @property
    def root_path(self):
        return self.script_name

    @root_path.setter
    def root_path(self, value):
        self.script_name = value

    @property
    def path_info(self):
        return self._routing_text(self._path_info)

    @path_info.setter
    def path_info(self, value):
        self._path_info = value

    @property
    def raw_path(self):
        return self._raw_path

    @property
    def path(self):
        return quote(self.script_name + self.path_info, safe=_PATH_SAFE, encoding=self.url_encoding)

    def path_info_pop(self):
        path = self.path_info
        if not path:
            return None
        rest = path.lstrip('/')
        segment, slash, remaining = rest.partition('/')
        self.script_name += path[:len(path) - len(rest)] + segment
        self.path_info = slash + remaining
        return segment

    @property
    def query_string(self):
        if self._query is not None and self._query._changed:
            return urlencode(list(self._query.items()))
        if isinstance(self._query_text, bytes):
            return self._query_text.decode('latin-1')
        return self._query_text

    @query_string.setter
    def query_string(self, value):
        self._query_text = value
        self._query = None

    @property
    def path_qs(self):
        query = self.query_string
        return f'{self.path}?{query}' if query else self.path

    @property
    def application_url(self):
        return self.host_url + quote(self.script_name, safe=_PATH_SAFE, encoding=self.url_encoding)

    @property
    def path_url(self):
        return self.host_url + self.path

    @property
    def url(self):
        return self.host_url + self.path_qs

    def relative_url(self, other_url, to_application=False):
        base = self.application_url.removesuffix('/') + '/' if to_application else self.path_url
        if not other_url:
            return base

        base_scheme, base_authority, base_path, _, _ = _URI_REFERENCE.fullmatch(base).groups()
        scheme, authority, path, query, fragment = _URI_REFERENCE.fullmatch(other_url).groups()
        suffix = (query or '') + (fragment or '')
        if scheme is None or scheme.lower() == base_scheme.lower():
            scheme = base_scheme
            if authority is None:
                if not path:
                    return base + suffix
                authority = base_authority
                if not path.startswith('/'):
                    path = f"{base_path.rpartition('/')[0]}/{path}"
        return scheme + (authority or '') + _remove_dot_segments(path) + suffix

    @property
    def GET(self):
        if self._query is None:
            try:
                pairs = _urlencoded_pairs(self._query_text)
            except UnicodeDecodeError as exc:
                raise HTTPBadRequest('Invalid UTF-8 in the query string') from exc
            self._query = _Query(pairs)
        return self._query

    @property
    def POST(self):
        media_type = self._form_media_type()
        return self._form(media_type) if media_type else _Params({})

    def read_params(self):
        if self.body_io.is_async:
            return self._read_params_async()
        if media_type := self._form_media_type():
            self.body_io.fill()
            self._form(media_type)

    @property
    def params(self):
        return _Params(self.POST, query=self.GET)

    @property
    def content_type(self):
        field = self._media_field()
        return field.partition(';')[0].strip().lower() if field is not None else ''

    @content_type.setter
    def content_type(self, value):
        if value is not None and ';' not in value:
            _, separator, params = self.headers.get('Content-Type', '').partition(';')
            value += separator + params
        _set_header(self.headers, 'Content-Type', value)

    @content_type.deleter
    def content_type(self):
        self.content_type = None

    @property
    def charset(self):
        charset = _charset_param(self._media_field())
        if charset is None:
            return 'UTF-8'
        if not isinstance(charset, str):
            # The MIME helper can return tuples for extended parameters, not HTTP codec names.
            raise HTTPBadRequest('Invalid Content-Type charset')
        return charset

    @charset.setter
    def charset(self, value):
        field = self._media_field()
        if field is not None:
            self.headers['Content-Type'] = _replace_charset(field, value)
        elif value is not None:
            raise AttributeError('You cannot set the charset when no content-type is defined')

    @property
    def content_length(self):
        return _parse_content_length(self.headers.getall('Content-Length'))

    @content_length.setter
    def content_length(self, value):
        _set_header(self.headers, 'Content-Length', None if value is None else str(value))

    @content_length.deleter
    def content_length(self):
        self.content_length = None

    authorization = _header_property('Authorization', parse=_parse_authorization,
                                     serialize=_serialize_authorization, request=True)
    user_agent = _header_property('User-Agent')
    referer = _header_property('Referer')
    date = _date_header('Date', request=True)
    if_modified_since = _date_header('If-Modified-Since', request=True)
    if_unmodified_since = _date_header('If-Unmodified-Since', request=True)
    cache_control = _cache_control_property(request=True)
    if_match = _conditional_tags('If-Match', strong=True)
    if_none_match = _conditional_tags('If-None-Match', strong=False)
    if_range = _header_property('If-Range', parse=_parse_if_range, serialize=_serialize_if_range, request=True)
    range = _header_property('Range', parse=_parse_range, serialize=_serialize_range, request=True)

    @property
    def is_xhr(self):
        return self.headers.get('X-Requested-With') == 'XMLHttpRequest'

    @property
    def accept(self):
        return _request_header(self.headers, 'Accept', _MediaPreferences, list_field=True)

    @property
    def accept_encoding(self):
        return _request_header(self.headers, 'Accept-Encoding', _EncodingPreferences, list_field=True)

    @property
    def accept_language(self):
        return _request_header(self.headers, 'Accept-Language', _LanguagePreferences, list_field=True)

    @property
    def cookies(self):
        return _parse_cookies(self.headers.getall('Cookie'))

    @classmethod
    def _from_http(cls, *, method, scheme, http_version, listener, peer, mount, path, raw_path,
                   query, headers, state, source, original_lengths, input_terminated=False, is_asgi=False):
        req = cls.__new__(cls)
        # Class defaults may be overridden by properties without setters.
        vars(req).update(method=method, scheme=scheme, http_version=http_version, remote_addr=peer)
        if listener is not None:
            listener = listener[0].removeprefix('[').removesuffix(']'), listener[1]
        req._listener = listener
        req._mount, req._path_info, req._raw_path = mount, path, raw_path
        req._query_text, req._query = query, None
        req._headers, req._state = headers, state
        req._body_io = BodyIO._incoming(source, original_lengths, input_terminated, is_asgi,
                                        cls.MAX_BUFFERED_BODY_SIZE)
        req._owns_body = True
        return req

    async def _read_params_async(self):
        if self._form_media_type():
            await self.body_io.fill()
            if media_type := self._form_media_type():
                self._form(media_type)

    def _form_media_type(self):
        if self.method in ('GET', 'HEAD'):
            return None
        media_type = self.content_type
        if media_type in (_URLENCODED, _MULTIPART):
            return media_type
        if not media_type and self.method == 'POST':
            return _URLENCODED
        return None

    def _form(self, media_type):
        body_io = self.body_io
        body_io._check_buffered()
        if media_type == _URLENCODED:
            _require_utf8(self.charset)
        # A revision also distinguishes edits undone before the next form access.
        key = media_type, self._headers._media_revision
        cached = body_io._form_cache
        if cached is not None and cached[0] == key:
            return cached[1]
        if media_type == _MULTIPART:
            pairs = _parse_multipart(self._media_field(), read_at=body_io._read_buffered_at,
                                     body_size=body_io._buffered_size,
                                     make_upload=body_io._make_upload, max_files=self.MAX_FILES,
                                     max_fields=self.MAX_FIELDS, max_field_size=self.MAX_FIELD_SIZE)
        else:
            try:
                pairs = _urlencoded_pairs(self.body)
            except UnicodeDecodeError as exc:
                raise HTTPBadRequest('Invalid UTF-8 in the form body') from exc
        form = _Params(MultiDict(pairs))
        body_io._form_cache = key, form
        return form

    def _routing_text(self, value):
        if isinstance(value, bytes):
            try:
                return value.decode(self.url_encoding)
            except UnicodeDecodeError as exc:
                raise HTTPBadRequest('Invalid character encoding in the request path') from exc
        return value

    def _authority(self):
        hosts = self.headers.getall('Host')
        default = _default_port(self.scheme)
        if not hosts:
            name, port = self._listener or ('localhost', default)
            return f'{_bracket_host(name)}:{port}', name, str(port)
        if len(hosts) > 1:
            raise HTTPBadRequest('Repeated Host header')
        host = hosts[0].strip(' \t')
        name, port = _parse_authority(host, default)
        return host, name, port

    def _media_field(self):
        fields = self.headers.getall('Content-Type')
        if not fields:
            return None
        field = fields[0].strip(' \t')
        if len(fields) != 1 or not _MEDIA_TYPE.fullmatch(field):
            raise HTTPBadRequest('Invalid Content-Type')
        return field


class _RequestHeaders(_Headers):
    """Track edits to the field that controls interpretation of buffered forms."""

    _media_revision = 0

    def add(self, key, value):
        super().add(key, value)
        self._media_revision += key.lower() == 'content-type'

    def __delitem__(self, key):
        super().__delitem__(key)
        self._media_revision += key.lower() == 'content-type'

    def pop(self, key, default=_MISSING):
        changed = key.lower() == 'content-type' and key in self
        value = super().pop(key, default)
        self._media_revision += changed
        return value

    def popitem(self):
        pair = super().popitem()
        self._media_revision += pair[0].lower() == 'content-type'
        return pair

    def clear(self):
        self._media_revision += 'Content-Type' in self
        super().clear()


class _Query(MultiDict):
    """Track edits so reading query pairs does not rewrite the wire spelling."""

    _changed = False

    def add(self, key, value):
        super().add(key, value)
        self._changed = True

    def __delitem__(self, key):
        super().__delitem__(key)
        self._changed = True

    def pop(self, key, *default):
        size = len(self)
        value = super().pop(key, *default)
        self._changed |= len(self) != size
        return value

    def popitem(self):
        pair = super().popitem()
        self._changed = True
        return pair

    def clear(self):
        super().clear()
        self._changed = True


def _urlencoded_pairs(text):
    if isinstance(text, bytes):
        text = text.decode('utf-8')
    return parse_qsl(text, keep_blank_values=True, errors='strict')


def _remove_dot_segments(path):
    segments = path.split('/')
    result = []
    for index, segment in enumerate(segments, 1):
        if segment not in ('.', '..'):
            result.append(segment)
            continue
        if segment == '..' and result:
            result.pop()
            if not result:
                result.append('')  # The slash following the removed segment stays rooted.
        if index == len(segments) and result:
            result.append('')
    return '/'.join(result)


def _default_port(scheme):
    return '443' if scheme in ('https', 'wss') else '80'


def _bracket_host(name):
    return f'[{name}]' if ':' in name else name


def _parse_authority(host, default_port):
    match = _HOST.fullmatch(host)
    if match is None:
        raise HTTPBadRequest('Invalid HTTP authority')
    name, port = match.groups()
    try:
        if name.startswith('['):
            name = name[1:-1]
            IPv6Address(name)
        if port is not None and int(port) > 65535:
            raise ValueError('Port out of range')
    except ValueError as exc:
        raise HTTPBadRequest('Invalid HTTP authority') from exc
    return name, port or default_port
