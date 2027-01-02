"""Conversions for typed HTTP fields, independent of body and response policy."""

import re
from calendar import timegm
from collections import namedtuple
from collections.abc import MutableMapping
from datetime import date, datetime, time, timedelta, timezone
from email.utils import formatdate, parsedate_to_datetime
from functools import partial

_TOKEN = r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"
_QUOTED = r'"(?:[\t !#-\[\]-~\x80-\xff]|\\[\t -~\x80-\xff])*"'
_PARAMETER = re.compile(rf'({_TOKEN})[ \t]*=[ \t]*({_TOKEN}|{_QUOTED})')
_TAG_PATTERN = r'(?P<raw>(?P<weak>W/)?"(?P<opaque>(?:\\"|[\x21\x23-\x7e\x80-\xff])*?)")'
_TAG = re.compile(_TAG_PATTERN)
_LIST_TAG = re.compile(rf'{_TAG_PATTERN}[ \t]*(?:,|$)')
# Response ETags retain WebOb's opaque value conversion without widening request validation.
_RESPONSE_TAG = re.compile(r'(?:W/)?"(?P<opaque>(?:\\"|[^"\r\n])*?)"')
_WEEKDAY = r'(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)'
_WEEKDAY_LONG = r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)'
_MONTH = r'(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)'
_CLOCK = r'[0-9]{2}:[0-9]{2}:[0-9]{2}'
_HTTP_DATE = re.compile(
    rf'(?:{_WEEKDAY}, [0-9]{{2}} {_MONTH} [0-9]{{4}} {_CLOCK} GMT|'
    rf'{_WEEKDAY_LONG}, [0-9]{{2}}-{_MONTH}-[0-9]{{2}} {_CLOCK} GMT|'
    rf'{_WEEKDAY} {_MONTH} (?: [0-9]|[0-9]{{2}}) {_CLOCK} [0-9]{{4}})', re.IGNORECASE,
)
_Authorization = namedtuple('Authorization', 'authtype params')


def _header_property(name, *, parse=None, serialize=None, request=False, list_field=False):
    def get(owner):
        if parse is None:
            return owner.headers.get(name)
        if request:
            return _request_header(owner.headers, name, parse, list_field=list_field)
        value = owner.headers.get(name)
        if value is not None:
            try:
                return parse(value.strip(' \t'))
            except ValueError:
                return None

    def set(owner, value):
        _set_header(owner.headers, name, value if value is None or serialize is None else serialize(value))

    return property(get, set, partial(set, value=None))


def _request_header(headers, name, parse, *, list_field=False):
    fields = headers.getall(name)
    try:
        if not fields:
            return parse(None)
        if not list_field and len(fields) != 1:
            raise ValueError('Repeated singleton field')
        return parse(', '.join(fields).strip(' \t'))
    except ValueError as exc:
        from .exc import HTTPBadRequest

        raise HTTPBadRequest(f'Invalid {name}') from exc


def _set_header(headers, name, value):
    if value is not None:
        headers[name] = value
    elif name in headers:
        del headers[name]


def _parse_date(value):
    if value is None:
        return None
    if not _HTTP_DATE.fullmatch(value):
        raise ValueError('Expected an HTTP date')
    parsed = parsedate_to_datetime(value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _serialize_date(value):
    if isinstance(value, bytes):
        return value.decode('ascii')
    if isinstance(value, str):
        return value
    if isinstance(value, timedelta):
        value = datetime.now(timezone.utc) + value
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        value = value.timestamp()
    elif isinstance(value, date):
        value = timegm(datetime.combine(value, time()).timetuple())
    elif isinstance(value, tuple):
        value = timegm(value)
    return formatdate(value, usegmt=True)


def _date_header(name, *, request=False):
    return _header_property(name, parse=_parse_date, serialize=_serialize_date, request=request)


def _parse_authorization(value):
    if value is None:
        return None
    match = re.fullmatch(rf'({_TOKEN})(?: +(.+))?', value)
    if not match:
        raise ValueError('Expected an authorization scheme')
    scheme, params = match.groups()
    if params is None or re.fullmatch(r'[A-Za-z0-9._~+/-]+=*', params):
        return _Authorization(scheme, params or '')
    directives = {}
    for part in _split_quoted(params, ','):
        if not part:
            continue
        match = _PARAMETER.fullmatch(part)
        if not match or match[1].lower() in directives:
            raise ValueError('Invalid authorization parameter')
        directives[match[1].lower()] = _unquote(match[2])
    return _Authorization(scheme, directives if scheme.lower() in {
        'basic', 'digest', 'wsse', 'hmacdigest', 'googlelogin', 'cookie', 'openid',
    } else params)


def _serialize_authorization(value):
    if isinstance(value, (tuple, list)):
        scheme, params = value
        if isinstance(params, dict):
            params = ', '.join(f'{name}={_quote_escaped(item)}' for name, item in params.items())
        return f'{scheme} {params}' if params else scheme
    return value


def _cache_control_property(*, request=False):
    def get(owner):
        cache = _CacheControl(owner.headers, request)
        cache._read()  # Validate even when the caller doesn't inspect a directive.
        return cache

    def set(owner, value):
        if value is not None and not isinstance(value, str):
            value = _serialize_cache_control(value) or None
        _set_header(owner.headers, 'Cache-Control', value)

    return property(get, set, partial(set, value=None))


class _CacheControl(MutableMapping):
    _flags = {'no-store', 'no-transform', 'only-if-cached', 'public', 'must-revalidate', 'proxy-revalidate'}
    _bare = {'max-age': -1, 'no-cache': '*', 'private': '*', 'max-stale': '*'}
    _delta_seconds = {'max-age', 'min-fresh', 'max-stale', 's-maxage', 'stale-if-error', 'stale-while-revalidate'}
    _value_directives = _delta_seconds | {'no-cache', 'private'}

    def __init__(self, headers, request):
        self._headers = headers
        self._request = request

    def __getitem__(self, key):
        return self._read()[key.lower()]

    def __setitem__(self, key, value):
        directives = self._read()
        directives[key.lower()] = value
        self._write(directives)

    def __delitem__(self, key):
        directives = self._read()
        del directives[key.lower()]
        self._write(directives)

    def __iter__(self):
        return iter(self._read())

    def __len__(self):
        return len(self._read())

    def __str__(self):
        return _serialize_cache_control(self._read())

    @property
    def properties(self):
        return self

    def __getattr__(self, name):
        directive = self._directive(name)
        if directive in self._flags:
            return directive in self
        try:
            value = self[directive]
        except KeyError:
            return None
        return self._bare.get(directive) if value is None else value

    def __setattr__(self, name, value):
        if name.startswith('_'):
            super().__setattr__(name, value)
            return
        directive = self._directive(name)
        if value is None or (directive in self._flags and not value):
            self.pop(directive, None)
        else:
            self[directive] = None if directive in self._flags or value is True else value

    def __delattr__(self, name):
        self.pop(self._directive(name), None)

    def _directive(self, name):
        directive = 's-maxage' if name == 's_max_age' else name.replace('_', '-')
        if directive not in self._flags and directive not in self._value_directives:
            raise AttributeError(name)
        return directive

    def _read(self):
        if self._request:
            return _request_header(self._headers, 'Cache-Control', self._parse, list_field=True)
        return self._parse(', '.join(self._headers.getall('Cache-Control')))

    def _write(self, directives):
        _set_header(self._headers, 'Cache-Control', _serialize_cache_control(directives) or None)

    def _parse(self, value):
        directives = {}
        for part in _split_quoted(value or '', ','):
            if not part:
                continue
            match = _PARAMETER.fullmatch(part)
            if match:
                name, value = match[1].lower(), _unquote(match[2])
                if re.fullmatch(r'[0-9]+', value):
                    value = int(value)
                elif self._request and name in self._delta_seconds:
                    raise ValueError('Expected cache delta-seconds')
            elif re.fullmatch(_TOKEN, part):
                name, value = part.lower(), None
            else:
                raise ValueError('Invalid cache directive')
            directives[name] = value
        return directives


def _serialize_cache_control(directives):
    parts = []
    for key, value in sorted(directives.items()):
        if value is None:
            parts.append(key)
        else:
            value = str(value)
            if not re.fullmatch(r'[A-Za-z0-9._-]+', value):
                value = _quote_escaped(value)
            parts.append(f'{key}={value}')
    return ', '.join(parts)


def _parse_etag(value):
    match = _RESPONSE_TAG.fullmatch(value)
    return _decode_etag(match['opaque']) if match else value or None


def _serialize_etag(value):
    if isinstance(value, tuple):
        value, strong = value
        return ('' if strong else 'W/') + _quote_etag(value)
    return value if _RESPONSE_TAG.fullmatch(value) else _quote_etag(value)


def _conditional_tags(name, *, strong):
    def parse(value):
        if value is None:
            return _TagSet(wildcard=strong)
        if value == '*':
            return _TagSet(wildcard=True)
        return _TagSet(_parse_tags(value), strong=strong)

    return _header_property(name, parse=parse, serialize=_serialize_tags, request=True, list_field=True)


class _TagSet:
    def __init__(self, tags=(), *, strong=True, wildcard=False):
        self._tokens = tuple(raw for raw, _, _ in tags)
        self._tags = {value for _, value, weak in tags if not strong or not weak}
        self._wildcard = wildcard

    def __contains__(self, candidate):
        return self._wildcard or candidate in self._tags

    def __bool__(self):
        return bool(self._tokens)

    def __str__(self):
        return '*' if self._wildcard else ', '.join(self._tokens)


class _IfRange:
    def __init__(self, *, date=None, tags=None):
        self.date = date
        self._tags = tags

    def __contains__(self, response):
        if self.date is not None:
            modified = response.last_modified
            return modified is not None and modified <= self.date
        if self._tags is None:
            return True
        tag = response.headers.get('ETag', '').strip(' \t')
        return not tag.startswith('W/') and response.etag in self._tags

    def __bool__(self):
        return self.date is not None or bool(self._tags)

    def __str__(self):
        return _serialize_date(self.date) if self.date is not None else (str(self._tags) if self._tags is not None else '')


def _parse_if_range(value):
    if value is None:
        return _IfRange()
    if match := _TAG.fullmatch(value):
        return _IfRange(tags=_TagSet([_tag_parts(match)]))
    return _IfRange(date=_parse_date(value))


def _serialize_if_range(value):
    if value == '':
        return None
    if isinstance(value, date):
        return _serialize_date(value)
    if isinstance(value, _IfRange):
        return str(value) or None
    if _HTTP_DATE.fullmatch(value.strip(' \t')) or _TAG.fullmatch(value):
        return value
    return _quote_etag(value)


def _parse_tags(value):
    tags = []
    pos = 0
    while pos < len(value):
        if value[pos] in ' \t,':
            pos += 1
            continue
        match = _LIST_TAG.match(value, pos)
        if not match:
            raise ValueError('Expected a quoted entity tag')
        tags.append(_tag_parts(match))
        pos = match.end()
    return tags


def _tag_parts(match):
    return match['raw'], _decode_etag(match['opaque']), match['weak'] is not None


def _decode_etag(opaque):
    return opaque.replace(r'\"', '"')


def _serialize_tags(value):
    value = str(value)
    if value in ('*', ''):
        return value
    try:
        _parse_tags(value)
    except ValueError:
        return _quote_etag(value)
    return value


def _quote_etag(value):
    return '"' + value.replace('"', r'\"') + '"'


class _Range:
    def __init__(self, start, end):
        self.start, self.end = start, end

    def range_for_length(self, length):
        if length is None or length <= 0 or self.start >= length:
            return None
        if self.start < 0:
            return max(0, length + self.start), length
        stop = length if self.end is None else min(self.end, length)
        return (self.start, stop) if stop > self.start else None

    def content_range(self, length):
        if interval := self.range_for_length(length):
            return _ContentRange(*interval, length)
        return None

    def __str__(self):
        if self.start < 0:
            return f'bytes={self.start}'
        if self.start == self.end == 0:
            return 'bytes=-0'
        return f'bytes={self.start}-' + ('' if self.end is None else str(self.end - 1))


def _parse_range(value):
    if value is None:
        return None
    match = re.fullmatch(rf'({_TOKEN})=([\x20-\x7e\t]+)', value)
    if not match:
        raise ValueError('Expected a range unit and range set')
    unit, ranges = match.groups()
    ranges = [part for part in (item.strip(' \t') for item in ranges.split(',')) if part]
    if not ranges:
        raise ValueError('Expected at least one range')
    if unit.lower() != 'bytes':
        if not all(re.fullmatch(r'[\x21-\x2b\x2d-\x7e]+', part) for part in ranges):
            raise ValueError('Invalid range set')
        return None
    parsed = []
    for part in ranges:
        if not (match := re.fullmatch(r'([0-9]*)-([0-9]*)', part)) or not any(match.groups()):
            raise ValueError('Invalid byte range')
        first, last = match.groups()
        if not first:
            suffix = int(last)
            parsed.append(_Range(-suffix, None) if suffix else _Range(0, 0))
        else:
            start, end = int(first), int(last) + 1 if last else None
            if end is not None and end <= start:
                raise ValueError('Reversed byte range')
            parsed.append(_Range(start, end))
    return parsed[0] if len(parsed) == 1 else None


def _serialize_range(value):
    if isinstance(value, (tuple, list)):
        value = _Range(*value)
    return str(value) or None


class _ContentRange:
    def __init__(self, start, stop, length=None):
        if ((start is None) != (stop is None) or (length is not None and length < 0)
                or (start is not None and not (0 <= start < stop and (length is None or stop <= length)))):
            raise ValueError('Invalid content range')
        self.start, self.stop, self.length = start, stop, length

    def __str__(self):
        interval = '*' if self.start is None else f'{self.start}-{self.stop - 1}'
        length = '*' if self.length is None else self.length
        return f'bytes {interval}/{length}'


def _parse_content_range(value):
    match = re.fullmatch(r'bytes (?:([0-9]+)-([0-9]+)|\*)/([0-9]+|\*)', value, re.IGNORECASE)
    if not match:
        return None
    start, last, length = match.groups()
    return _ContentRange(None if start is None else int(start), None if last is None else int(last) + 1,
                         None if length == '*' else int(length))


def _serialize_content_range(value):
    if isinstance(value, (tuple, list)):
        value = _ContentRange(*value)
    return str(value).strip() or None


def _split_quoted(value, separator):
    """Split an HTTP field on delimiters outside quoted strings."""
    if not re.fullmatch(r'[\t\x20-\x7e\x80-\xff]*', value):
        raise ValueError('Invalid field value')
    separator_pattern = re.escape(separator)
    pattern = rf'{_QUOTED}|{separator_pattern}|[^"{separator_pattern}]+'
    pos = start = 0
    for match in re.finditer(pattern, value):
        if match.start() != pos:
            raise ValueError('Invalid field value')
        pos = match.end()
        if match[0] == separator:
            yield value[start:match.start()].strip(' \t')
            start = pos
    if pos != len(value):
        raise ValueError('Invalid field value')
    yield value[start:].strip(' \t')


def _unquote(value):
    return re.sub(r'\\(.)', r'\1', value[1:-1]) if value.startswith('"') else value


def _quote_escaped(value):
    return '"' + value.replace('\\', '\\\\').replace('"', r'\"') + '"'
