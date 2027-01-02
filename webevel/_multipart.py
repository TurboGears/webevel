"""Interpret multipart framing over an already retained request body."""

import re
from codecs import lookup

from ._collections import _Headers
from .exc import HTTPBadRequest, HTTPRequestEntityTooLarge

_TOKEN = r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"
_QUOTED = r'"(?:[\t !#-\[\]-~\x80-\xff]|\\[\t -~\x80-\xff])*"'
_MEDIA_TYPE = re.compile(rf'{_TOKEN}/{_TOKEN}(?:[ \t]*;(?:[ \t]*{_TOKEN}=(?:{_TOKEN}|{_QUOTED}))?)*')
_PARAMETER = re.compile(rf'[ \t]*;[ \t]*(?:({_TOKEN})[ \t]*=[ \t]*({_TOKEN}|{_QUOTED}))?')
_DISPOSITION = re.compile(_TOKEN)
_FIELD_VALUE = r'[\t -~\x80-\xff]*'
_FIELD = re.compile(rf'({_TOKEN}):({_FIELD_VALUE})')
_BOUNDARY = re.compile(r"[0-9A-Za-z'()+_,./:=? -]{0,69}[0-9A-Za-z'()+_,./:=?-]")
_PADDING = re.compile(rb'[ \t]*')
_SCAN_SIZE = 64 * 1024


def _parse_multipart(media, *, read_at, body_size, make_upload, max_files, max_fields, max_field_size):
    params = _parameters(media)
    boundary = params.get('boundary', '')
    if not _BOUNDARY.fullmatch(boundary):
        raise HTTPBadRequest('Missing or invalid multipart boundary')
    _require_utf8(params.get('charset', 'UTF-8'))
    scan = _MultipartScan(read_at, body_size, b'--' + boundary.encode('ascii'))
    offset, closing = scan.first_part()
    pairs = []
    files = fields = 0
    while not closing:
        headers, start = scan.part_headers(offset)
        disposition = _singleton(headers, 'Content-Disposition', '')
        kind = _DISPOSITION.match(disposition)
        if kind is None or kind[0].lower() != 'form-data':
            raise HTTPBadRequest('Expected a form-data disposition')
        params = _parameters(disposition, kind.end())
        if 'name' not in params:
            raise HTTPBadRequest('Missing multipart field name')
        name = _decode_metadata(params['name'])
        content_type = _singleton(headers, 'Content-Type', None)
        part_params = {}
        if content_type is not None:
            if not _MEDIA_TYPE.fullmatch(content_type):
                raise HTTPBadRequest('Invalid multipart Content-Type')
            part_params = _parameters(content_type)
        if 'filename' in params:
            files += 1
            _check_limit(files, max_files, 'files')
            filename = _decode_metadata(params['filename'])
        else:
            fields += 1
            _check_limit(fields, max_fields, 'fields')
            _require_utf8(part_params.get('charset', 'UTF-8'))

        end, offset, closing = scan.next_part(start)
        size = end - start
        if 'filename' in params:
            media_type = content_type.partition(';')[0].strip() if content_type else 'application/octet-stream'
            value = (start, size, filename, media_type, headers)
        else:
            _check_limit(size, max_field_size, 'field bytes')
            try:
                value = read_at(start, size).decode('utf-8')
            except UnicodeDecodeError as exc:
                raise HTTPBadRequest('Invalid UTF-8 in multipart field') from exc
        pairs.append((name, value))

    # Publish views only after the entire envelope has validated.
    return [(name, value if isinstance(value, str) else make_upload(*value)) for name, value in pairs]


def _require_utf8(charset):
    try:
        encoding = lookup(charset).name
    except LookupError as exc:
        raise HTTPBadRequest('Unknown form charset') from exc
    if encoding != 'utf-8':
        raise HTTPBadRequest('Forms require UTF-8')


class _MultipartScan:
    """Find complete delimiter lines without reading the payload into a form value."""

    def __init__(self, read_at, size, boundary):
        self.read_at = read_at
        self.size = size
        self.boundary = boundary
        self.marker = b'\r\n' + boundary
        self.window = b''
        self.start = 0

    def first_part(self):
        self._window_at(0, len(self.boundary))
        if self.window.startswith(self.boundary):
            suffix = self._delimiter_suffix(len(self.boundary))
            if suffix is not None:
                return suffix
        _, offset, closing = self.next_part(0)
        return offset, closing

    def next_part(self, offset):
        delimiter = self._find_delimiter(offset, self.size)
        if delimiter is None:
            raise HTTPBadRequest('Missing multipart delimiter')
        return delimiter

    def part_headers(self, offset):
        if self.read_at(offset, 2) == b'\r\n':
            return _Headers(), offset + 2
        end = self._find(b'\r\n\r\n', offset, self.size)
        # A later part's blank line must not make us decode the previous payload as headers.
        if end < 0 or self._find_delimiter(offset - 2, end) is not None:
            raise HTTPBadRequest('Incomplete multipart part headers')
        pairs = []
        while offset < end:
            line_end = self._find(b'\r\n', offset, end + 2)
            folded = self.read_at(offset, 1) in (b' ', b'\t')
            # A blank line in the payload is not proof that the preceding bytes are metadata.
            if (folded and not pairs) or (not folded and self._find(b':', offset, line_end) <= offset):
                raise HTTPBadRequest('Invalid multipart part header')
            line = self.read_at(offset, line_end - offset).decode('latin-1')
            if folded and re.fullmatch(_FIELD_VALUE, line):
                pairs[-1][1].append(line)
            else:
                match = _FIELD.fullmatch(line)
                if match is None:
                    raise HTTPBadRequest('Invalid multipart part header')
                name, value = match.groups()
                pairs.append((name, [value]))
            offset = line_end + 2
        return _Headers((name, ''.join(lines).strip(' \t')) for name, lines in pairs), end + 4

    def _find_delimiter(self, offset, stop):
        while (end := self._find(self.marker, offset, stop)) >= 0:
            offset = end + len(self.marker)
            suffix = self._delimiter_suffix(offset)
            if suffix is not None:
                return end, *suffix
        return None

    def _delimiter_suffix(self, offset):
        index = self._window_at(offset, 2)
        closing = self.window.startswith(b'--', index)
        if closing:
            offset += 2
        while offset < self.size:
            index = self._window_at(offset, 2)
            end = _PADDING.match(self.window, index).end()
            offset = self.start + end
            if end < len(self.window):
                index = self._window_at(offset, 2)
                return (offset + 2, closing) if self.window.startswith(b'\r\n', index) else None
        return (offset, True) if closing else None

    def _find(self, marker, offset, stop):
        while offset + len(marker) <= stop:
            index = self._window_at(offset, len(marker))
            found = self.window.find(marker, index, stop - self.start)
            if found >= 0:
                return self.start + found
            if self.start + len(self.window) >= stop:
                break
            # Recheck the overlap so a delimiter can straddle read windows.
            offset = self.start + len(self.window) - len(marker) + 1
        return -1

    def _window_at(self, offset, minimum):
        index = offset - self.start
        if index < 0 or index + minimum > len(self.window):
            self.window = self.read_at(offset, _SCAN_SIZE)
            self.start = offset
            return 0
        return index


def _parameters(value, offset=None):
    if offset is None:
        offset = value.find(';')
        if offset < 0:
            return {}
    params = {}
    while offset < len(value):
        match = _PARAMETER.match(value, offset)
        if match is None:
            raise HTTPBadRequest('Malformed multipart header parameters')
        offset = match.end()
        name, param = match.groups()
        if name is None:
            continue
        name = name.lower()
        if name in params:
            raise HTTPBadRequest('Repeated multipart header parameter')
        params[name] = re.sub(r'\\(.)', r'\1', param[1:-1]) if param.startswith('"') else param
    return params


def _singleton(headers, name, default):
    values = headers.getall(name)
    if len(values) > 1:
        raise HTTPBadRequest(f'Repeated multipart {name}')
    return values[0] if values else default


def _decode_metadata(value):
    try:
        return value.encode('latin-1').decode('utf-8')
    except UnicodeDecodeError as exc:
        raise HTTPBadRequest('Invalid UTF-8 in multipart disposition') from exc


def _check_limit(value, limit, label):
    if limit is not None and value > limit:
        raise HTTPRequestEntityTooLarge(f'Multipart limit exceeded: {label}')
