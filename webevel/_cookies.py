"""Read cookie pairs and serialize individual Set-Cookie fields."""

import re
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.cookies import SimpleCookie

from ._header_values import _QUOTED, _TOKEN

_COOKIE_OCTET_CHARS = r'\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e'
_COOKIE_OCTETS = rf'[{_COOKIE_OCTET_CHARS}]*'
# Check the boundary without rescanning delimiter runs when a pair fails to match.
_COOKIE_PAIR = re.compile(rf'(?:^|(?<=[; \t]))({_TOKEN})[ \t]*=[ \t]*({_QUOTED}|{_COOKIE_OCTETS})(?=$|[; \t])')
_COOKIE_ESCAPE = re.compile(r'\\([0-3][0-7]{2}|.)')
_COOKIE_ATTRIBUTES = {'path', 'domain', 'comment', 'max-age', 'expires', 'secure', 'httponly', 'samesite'}


def _parse_cookies(fields):
    cookies = {}
    for match in _COOKIE_PAIR.finditer('; '.join(fields)):
        name, value = match.groups()
        if name.startswith('$') or name.lower() in _COOKIE_ATTRIBUTES:
            continue
        if value.startswith('"'):
            value = _COOKIE_ESCAPE.sub(lambda m: chr(int(m[1], 8)) if len(m[1]) == 3 else m[1], value[1:-1])
            try:
                value = value.encode('latin-1').decode('utf-8')
            except UnicodeError:
                pass
        cookies[name] = value
    return cookies


def _cookie_field(name, value, max_age, path, domain, secure, httponly, comment, expires, samesite):
    if (not re.fullmatch(_TOKEN, name) or name.startswith('$') or name.lower() in _COOKIE_ATTRIBUTES):
        raise ValueError('Invalid cookie name')
    now = datetime.now(timezone.utc)
    if value is None:
        value, max_age, expires = '', 0, datetime(1970, 1, 1, tzinfo=timezone.utc)
    elif max_age is not None:
        if isinstance(max_age, timedelta):
            max_age = int(max_age.total_seconds())
        max_age = int(max_age)
        expires = now + timedelta(seconds=max_age)
    elif isinstance(expires, timedelta):
        max_age, expires = int(expires.total_seconds()), now + expires
    elif isinstance(expires, datetime):
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        max_age = int((expires - now).total_seconds())
    if samesite is not None:
        same_site_mode = samesite.lower()
        if same_site_mode not in ('strict', 'lax', 'none'):
            raise ValueError('Invalid SameSite cookie attribute')
        if same_site_mode == 'none' and not secure:
            raise ValueError('SameSite=None requires Secure')

    def coded(value):
        if isinstance(value, bytes):
            value = value.decode('utf-8')
        if re.fullmatch(_COOKIE_OCTETS, value):
            return value
        # The standard cookie serializer quotes separators and escapes octets.
        return SimpleCookie({'value': value.encode('utf-8').decode('latin-1')})['value'].coded_value

    parts = [f'{name}={coded(value)}']
    if comment:
        parts.append(f'Comment={coded(comment)}')
    if domain:
        parts.append(f'Domain={_escape_scope(domain)}')
    if max_age is not None:
        parts.append(f'Max-Age={max_age}')
    if path:
        parts.append(f'Path={_escape_scope(path)}')
    if isinstance(expires, datetime):
        parts.append(f'expires={format_datetime(expires.astimezone(timezone.utc), usegmt=True)}')
    if secure:
        parts.append('Secure')
    if httponly:
        parts.append('HttpOnly')
    if samesite is not None:
        parts.append(f'SameSite={samesite}')
    return '; '.join(parts)


def _escape_scope(value):
    # WebOb escapes scope octets without quoting the entire Path or Domain.
    if isinstance(value, str):
        value = value.encode('latin-1')
    return re.sub(rf'[^ {_COOKIE_OCTET_CHARS}]'.encode('ascii'),
                  lambda match: b'\\%03o' % match[0][0], value).decode('ascii')
