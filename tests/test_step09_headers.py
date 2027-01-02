"""Ordered and typed fields; upstream case names and notices in step09-headers.md."""
from datetime import datetime, timezone
from functools import partial

import pytest

from conftest import (
    capture_asgi,
    emit_response,
    http_test,
    logical_response,
    make_request,
    starlette_request,
    webob_request,
)
from webevel import Request, Response, exc


@pytest.fixture
def webob_headers_request(proto, pytestconfig):
    if pytestconfig.getoption('--upstream'):
        return webob_request
    return partial(make_request, proto)


@pytest.fixture
def starlette_headers_request(proto, pytestconfig):
    if pytestconfig.getoption('--upstream'):
        return starlette_request
    return partial(make_request, proto)


@pytest.fixture
def webob_response(pytestconfig):
    if pytestconfig.getoption('--upstream'):
        from webob import Response as WebObResponse

        return WebObResponse
    return Response


@pytest.fixture
def starlette_response(pytestconfig):
    if pytestconfig.getoption('--upstream'):
        from starlette.responses import Response as StarletteResponse

        return partial(StarletteResponse, media_type='text/plain')
    return partial(Response, content_type='text/plain')


@pytest.mark.parametrize('initial_type', [
    pytest.param('application/xml+foobar', id='bare'),
    pytest.param('application/xml+foobar;charset="utf8"', id='parameters'),
])
@http_test
async def test_shared_webob_request_media_type(webob_headers_request, initial_type):
    async with webob_headers_request(headers={'Content-Type': initial_type}) as (request, _):
        assert request.content_type == 'application/xml+foobar'
        if ';' in initial_type:
            request.content_type = 'text/xml'
            assert request.content_type == 'text/xml'
            assert request.headers['Content-Type'] == 'text/xml;charset="utf8"'
        request.content_type = None
        assert request.content_type == ''
        assert 'Content-Type' not in request.headers
        request.headers['Content-Type'] = initial_type
        assert request.content_type == 'application/xml+foobar'
        del request.content_type
        assert request.content_type == ''
        assert 'Content-Type' not in request.headers
        del request.content_type
        assert 'Content-Type' not in request.headers


@http_test
async def test_shared_webob_request_length(webob_headers_request):
    async with webob_headers_request(headers={'Content-Length': '1234'}) as (request, _):
        assert request.content_length == 1234
        request.content_length = '3456'
        assert request.content_length == 3456
        assert request.headers['Content-Length'] == '3456'
        del request.content_length
        assert request.content_length is None
        assert 'Content-Length' not in request.headers


@pytest.mark.parametrize('headers,replacement', [
    pytest.param({'Content-Type': 'application/xml+foobar;charset="utf8"', 'Content-Length': '123'},
                 {'Qux': 'Spam'}, id='base'),
    pytest.param({'Flub': 'abc'}, {}, id='flub'),
    pytest.param({'Host': 'www.example.com', 'Accept-Language': 'en-us,en;q=0.5',
                  'Accept-Encoding': 'gzip,deflate', 'Accept-Charset': 'ISO-8859-1,utf-8;q=0.7,*;q=0.7',
                  'Keep-Alive': '115', 'Connection': 'keep-alive', 'Cache-Control': 'max-age=0'},
                 {'Server': 'Apache'}, id='functional'),
])
@http_test
async def test_shared_webob_request_raw_headers(webob_headers_request, headers, replacement):
    async with webob_headers_request(headers=headers) as (request, _):
        for name, value in headers.items():
            assert request.headers[name.lower()] == value
        request.headers.clear()
        request.headers.update(replacement)
        assert len(request.headers) == len(replacement)
        for name, value in replacement.items():
            assert request.headers[name] == value


@http_test
async def test_shared_starlette_request_headers(starlette_headers_request):
    async with starlette_headers_request(headers={'host': 'example.org'}) as (request, _):
        assert request.headers['host'] == 'example.org'


@http_test
async def test_request_header_pairs_and_mutation(proto):
    async with make_request(proto, headers=[('X-A', 'one, two'), ('X-B', 'middle'),
                                           ('x-a', 'last')]) as (request, wire):
        headers = request.headers
        pairs = [(name.lower(), value) for name, value in headers.items()]
        if proto == 'asgi':
            assert pairs == [('x-a', 'one, two'), ('x-b', 'middle'), ('x-a', 'last')]
        else:
            assert pairs == [('x-a', 'one, two, last'), ('x-b', 'middle')]
        headers.add('X-A', 'added')
        assert [(name.lower(), value) for name, value in headers.items()] == pairs + [('x-a', 'added')]
        assert headers['x-a'] == 'added'
        headers['x-a'] = 'replacement'
        assert headers.getall('X-A') == ['replacement']
        del headers['X-A']
        assert [(name.lower(), value) for name, value in headers.items()] == [('x-b', 'middle')]
        assert not hasattr(headers, 'append')
        assert not hasattr(headers, 'getlist')
        assert _body_reads(proto, wire) == 0


@pytest.mark.parametrize('property_name,header,assigned,raw,expected', [
    pytest.param('authorization', 'Authorization', 'Digest uri="/?a=b"', 'Digest uri="/?a=b"',
                 ('Digest', {'uri': '/?a=b'}), id='authorization'),
    pytest.param('user_agent', 'User-Agent', 'client/1.0', 'client/1.0', 'client/1.0', id='user-agent'),
    pytest.param('referer', 'Referer', 'https://example.org/source', 'https://example.org/source',
                 'https://example.org/source', id='referer'),
    *[pytest.param(prop.replace('-', '_'), prop, datetime(2006, 1, 1, 12),
                   'Sun, 01 Jan 2006 12:00:00 GMT', datetime(2006, 1, 1, 12, tzinfo=timezone.utc),
                   id=prop) for prop in ('date', 'if-modified-since', 'if-unmodified-since')],
])
@http_test
async def test_shared_webob_request_typed_fields(webob_headers_request, property_name, header,
                                                  assigned, raw, expected):
    async with webob_headers_request() as (request, _):
        assert getattr(request, property_name) is None
        setattr(request, property_name, assigned)
        assert request.headers[header] == raw
        parsed = getattr(request, property_name)
        assert parsed == expected
        if property_name == 'authorization':
            assert (parsed.authtype, parsed.params) == expected
        delattr(request, property_name)
        assert header not in request.headers
        assert getattr(request, property_name) is None


@http_test
async def test_shared_webob_request_header_values(webob_headers_request):
    headers = {'If-Modified-Since': 'Sat, 29 Oct 1994 19:43:31 GMT', 'Cookie': 'var1=value1',
               'User-Agent': 'Mozilla 4.0 (compatible; MSIE)', 'If-None-Match': '"etag001", "etag002"',
               'X-Requested-With': 'XMLHttpRequest'}
    async with webob_headers_request(query_string='foo=bar&baz', headers=headers) as (request, _):
        assert request.if_modified_since == datetime(1994, 10, 29, 19, 43, 31, tzinfo=timezone.utc)
        assert request.user_agent == 'Mozilla 4.0 (compatible; MSIE)'
        assert request.is_xhr
        assert request.cookies == {'var1': 'value1'}
        assert 'etag001' in request.if_none_match and 'etag002' in request.if_none_match


@http_test
async def test_shared_webob_xhr(webob_headers_request):
    async with webob_headers_request() as (request, _):
        assert request.is_xhr is False
        request.headers['X-Requested-With'] = 'notAnXMLHTTPRequest'
        assert request.is_xhr is False
        request.headers['X-Requested-With'] = 'XMLHttpRequest'
        assert request.is_xhr is True


@http_test
async def test_request_missing_media_and_mutable_charset(proto):
    async with make_request(proto) as (request, wire):
        assert request.content_type == ''
        assert request.charset == 'UTF-8'
        request.headers['Content-Type'] = 'text/plain; charset=ascii'
        assert request.charset == 'ascii'
        request.charset = 'iso-8859-1'
        assert request.charset == 'iso-8859-1'
        assert 'iso-8859-1' in request.headers['Content-Type']
        assert request.content_type == 'text/plain'
        assert _body_reads(proto, wire) == 0


@http_test
async def test_shared_webob_request_cache_control(webob_headers_request):
    async with webob_headers_request(headers={'Cache-Control': 'max-age=5'}) as (request, _):
        assert request.cache_control.max_age == 5
        request.headers['Cache-Control'] = 'max-age=10'
        assert request.cache_control.max_age == 10
        request.headers['Cache-Control'] = ''
        assert request.cache_control.max_age is None
        for age in (5, 10):
            request.cache_control.max_age = age
            assert request.headers['Cache-Control'] == f'max-age={age}'
        request.cache_control = {'max-age': 5}
        assert request.cache_control.max_age == 5
        request.cache_control = None
        assert request.cache_control.max_age is None
        del request.cache_control
        assert 'Cache-Control' not in request.headers
        request.headers['Cache-Control'] = 'max-age'
        assert request.cache_control.max_age == -1


@http_test
async def test_request_cache_control_mapping_and_ordered_input(proto):
    async with make_request(proto, headers=[('Cache-Control', 'no-store'),
                                           ('Cache-Control', 'max-age=5')]) as (request, wire):
        cache = request.cache_control
        assert dict(cache) == {'no-store': None, 'max-age': 5}
        assert cache.no_store and cache.max_age == 5
        assert request.headers.getall('Cache-Control') == (
            ['no-store, max-age=5'] if proto == 'wsgi' else ['no-store', 'max-age=5']
        )
        cache['max-age'] = 10
        assert request.cache_control.max_age == 10
        assert 'max-age=10' in request.headers['Cache-Control']
        del cache['no-store']
        assert request.headers['Cache-Control'] == 'max-age=10'
        assert _body_reads(proto, wire) == 0


@pytest.mark.parametrize('header,attribute,value', [
    pytest.param('Host', 'host', 'example.org:bad', id='host'),
    pytest.param('Content-Length', 'content_length', '12oops', id='length'),
    pytest.param('Content-Type', 'content_type', 'text', id='media'),
    pytest.param('Authorization', 'authorization', '@@ invalid', id='auth'),
    pytest.param('Date', 'date', 'not an HTTP date', id='date'),
    pytest.param('If-Modified-Since', 'if_modified_since', 'yesterday', id='if-modified-since'),
    pytest.param('If-Unmodified-Since', 'if_unmodified_since', 'yesterday', id='if-unmodified-since'),
    pytest.param('If-Match', 'if_match', '"unterminated', id='if-match'),
    pytest.param('If-None-Match', 'if_none_match', '"unterminated', id='if-none-match'),
    pytest.param('If-Range', 'if_range', '"unterminated', id='if-range'),
    pytest.param('Cache-Control', 'cache_control', 'public, max-age=abc', id='cache-control'),
    pytest.param('Range', 'range', 'bytes=10-5', id='reversed-range'),
    pytest.param('Range', 'range', 'bytes 5-10', id='missing-range-separator'),
])
@http_test
async def test_nonnegotiation_parse_is_lazy(proto, header, attribute, value):
    async with make_request(proto, method='POST', body=b'abc', headers={header: value}) as (request, wire):
        assert request.method == 'POST'
        assert request.headers[header] == value
        with pytest.raises(exc.HTTPBadRequest):
            getattr(request, attribute)
        assert request.headers[header] == value
        assert _body_reads(proto, wire) == 0


@pytest.mark.parametrize('header,values,attribute,expected', [
    pytest.param('Host', ['one.example', 'two.example'], 'host', None, id='duplicate-host'),
    pytest.param('Host', ['one.example', 'one.example'], 'host', None, id='identical-host'),
    pytest.param('Content-Type', ['text/plain', 'application/json'], 'content_type', None, id='duplicate-media'),
    pytest.param('Content-Length', ['3', '4'], 'content_length', None, id='conflicting-lengths'),
    pytest.param('Content-Length', ['3', '3'], 'content_length', 3, id='identical-lengths'),
])
@http_test
async def test_structured_singleton_duplicates(proto, header, values, attribute, expected):
    async with make_request(proto, headers=[(header, value) for value in values]) as (request, wire):
        assert request.headers.getall(header) == ([', '.join(values)] if proto == 'wsgi' else values)
        if expected is None:
            with pytest.raises(exc.HTTPBadRequest):
                getattr(request, attribute)
        else:
            assert getattr(request, attribute) == expected
        assert _body_reads(proto, wire) == 0


@pytest.mark.parametrize('raw,endpoints,length,interval', [
    pytest.param('bytes=0-99', (0, 100), 1, (0, 1), id='clipped'),
    pytest.param('bytes=0-99', (0, 100), 200, (0, 100), id='bounded'),
    pytest.param('BYTES=0-99', (0, 100), 200, (0, 100), id='uppercase-unit'),
    pytest.param('bytes=0-', (0, None), 100, (0, 100), id='open'),
    pytest.param('bytes=-5', (-5, None), 100, (95, 100), id='suffix'),
    pytest.param('bytes=100-', (100, None), 50, None, id='out-of-bounds'),
    pytest.param('words=10-5', None, 50, None, id='unsupported-unit'),
])
@http_test
async def test_shared_webob_range_calculation(webob_headers_request, raw, endpoints, length, interval):
    async with webob_headers_request() as (request, _):
        assert request.range is None
        request.range = raw
        parsed = request.range
        assert request.headers['Range'] == raw
        if endpoints is None:
            assert parsed is None
        else:
            assert (parsed.start, parsed.end) == endpoints
            assert parsed.range_for_length(length) == interval
            content_range = parsed.content_range(length)
            if interval is None:
                assert content_range is None
            else:
                assert (content_range.start, content_range.stop, content_range.length) == (*interval, length)
        del request.range
        assert request.range is None
        assert 'Range' not in request.headers


@pytest.mark.parametrize('raw,length,expected', [
    pytest.param('bytes=-0', 50, None, id='zero-suffix'),
    pytest.param('bytes=-100', 0, None, id='empty-representation'),
    pytest.param('bytes=50-', 50, None, id='at-length'),
])
@http_test
async def test_range_suffix_and_boundaries(proto, raw, length, expected):
    async with make_request(proto, headers={'Range': raw}) as (request, _):
        parsed = request.range
        assert parsed.range_for_length(length) == expected
        del request.headers['Range']
        request.range = parsed
        assert request.headers['Range'] == raw
        assert request.range.range_for_length(length) == expected


@http_test
async def test_multiple_ranges_are_data_not_a_single_range(proto):
    async with make_request(proto, headers={'Range': 'bytes=1-3, 5-7'}) as (request, _):
        assert request.range is None
        assert request.headers['Range'] == 'bytes=1-3, 5-7'
        request.headers['Range'] = 'bytes=1-3'
        assert (request.range.start, request.range.end) == (1, 4)


@pytest.mark.parametrize('reference,raw,length', [
    pytest.param('webob', 'bytes=-100', 50, id='webob'),
    pytest.param('starlette', 'bytes=-1000', 526, id='starlette'),
])
@http_test
async def test_shared_oversized_suffix(proto, pytestconfig, tmp_path, reference, raw, length):
    headers = {'Range': raw}
    if not pytestconfig.getoption('--upstream'):
        async with make_request(proto, headers=headers) as (request, _):
            parsed = request.range
            assert parsed.range_for_length(length) == (0, length)
            content_range = parsed.content_range(length)
            assert (content_range.start, content_range.stop, content_range.length) == (0, length, length)
    elif reference == 'webob':
        async with webob_request(headers=headers) as (request, _):
            assert request.range.range_for_length(length) is None
    else:
        from starlette.responses import FileResponse

        path = tmp_path / 'README.txt'
        path.write_bytes('''\
# BáiZé

Powerful and exquisite WSGI/ASGI framework/toolkit.

The minimize implementation of methods required in the Web framework. No redundant implementation means that you can freely customize functions without considering the conflict with baize's own implementation.

Under the ASGI/WSGI protocol, the interface of the request object and the response object is almost the same, only need to add or delete `await` in the appropriate place. In addition, it should be noted that ASGI supports WebSocket but WSGI does not.
'''.encode('utf-8'))
        # Starlette exposes the calculation on the wire, not on its Request.
        async with starlette_request(headers=headers) as (_, wire):
            capture = await capture_asgi(FileResponse(path), *wire)
        _, response_headers, _ = logical_response('asgi', capture)
        assert dict(response_headers)['content-range'] == 'bytes 0-525/526'


@pytest.mark.parametrize('attribute,header,value,matches,misses', [
    pytest.param('if_match', 'If-Match', '"ETAGS"', ['ETAGS'], ['WEAK', 'BEER', None], id='strong'),
    pytest.param('if_match', 'If-Match', '"ETAG1", "ETAG2"', ['ETAG1', 'ETAG2'], ['ETAGS'], id='strong-list'),
    pytest.param('if_match', 'If-Match', 'W/"opaque-token"', [], ['opaque-token'], id='strong-weak-input'),
    pytest.param('if_none_match', 'If-None-Match', 'opaque-token', ['opaque-token'], ['other-token'], id='bare-typed-setter'),
    pytest.param('if_none_match', 'If-None-Match', 'W/"opaque-token"', ['opaque-token'], ['other-token'], id='weak'),
])
@http_test
async def test_shared_webob_conditional_tags(webob_headers_request, attribute, header, value, matches, misses):
    async with webob_headers_request() as (request, _):
        assert 'opaque-token' in request.if_match
        assert 'opaque-token' not in request.if_none_match
        setattr(request, attribute, value)
        assert getattr(request, attribute)
        # Bare setter input is compared by membership, not raw serialization.
        if value != 'opaque-token':
            assert request.headers[header] == value
        assert all(tag in getattr(request, attribute) for tag in matches)
        assert all(tag not in getattr(request, attribute) for tag in misses)
        request.headers[header] = '"changed"'
        assert 'changed' in getattr(request, attribute)
        assert all(tag not in getattr(request, attribute) for tag in matches)
        delattr(request, attribute)
        assert header not in request.headers
        assert ('changed' in getattr(request, attribute)) == (attribute == 'if_match')


@http_test
async def test_shared_webob_bare_if_match_refresh(webob_headers_request):
    async with webob_headers_request() as (request, _):
        assert 'opaque-token' in request.if_match
        request.if_match = 'opaque-token'
        assert 'opaque-token' in request.if_match
        assert 'other-token' not in request.if_match
        request.if_match = 'other-token'
        assert 'other-token' in request.if_match
        assert 'opaque-token' not in request.if_match


@pytest.mark.parametrize('validator,candidates', [
    pytest.param(None, [({}, True), ({'etag': 'foo'}, True), ({'etag': 'foo GMT'}, True),
                        ({'etag': 'some-etag', 'last_modified': datetime(2005, 1, 1, 12)}, True)], id='absent'),
    pytest.param('Fri, 09 Nov 2001 01:08:47 GMT', [
        ({}, False), ({'etag': 'etag'}, False), ({'etag': 'Fri, 09 Nov 2001 01:08:47 GMT'}, False),
        ({'last_modified': 'Fri, 09 Nov 2001 01:00:00 GMT'}, True),
        ({'last_modified': 'Fri, 10 Nov 2001 01:00:00 GMT'}, False),
    ], id='date'),
    pytest.param('ETAG', [({}, False), ({'etag': 'other'}, False), ({'etag': 'ETAG'}, True),
                          ({'etag': 'W/"ETAG"'}, False)], id='strong'),
    pytest.param('W/"ETAG"', [({'etag': 'ETAG'}, False), ({'etag': 'W/"ETAG"'}, False)], id='weak'),
    pytest.param('opaque-etag', [({'etag': 'other-etag'}, False), ({'etag': 'opaque-etag'}, True)], id='put-tag'),
])
@http_test
async def test_shared_webob_if_range(webob_headers_request, webob_response, validator, candidates):
    async with webob_headers_request() as (request, _):
        if validator is not None:
            request.if_range = validator
            assert request.if_range
        else:
            assert not request.if_range
        for kwargs, expected in candidates:
            response = webob_response()
            for name, value in kwargs.items():
                setattr(response, name, value)
            assert (response in request.if_range) == expected
        if validator is not None:
            del request.if_range
            assert 'If-Range' not in request.headers
            assert webob_response() in request.if_range


@pytest.mark.parametrize('header,attribute,initial', [
    ('Range', 'range', 'bytes=1-3'),
    ('If-Range', 'if_range', '"v1"'),
])
@http_test
async def test_shared_webob_empty_typed_range_fields_clear_header(
        webob_headers_request, webob_response, header, attribute, initial):
    async with webob_headers_request(headers={header: initial}) as (request, _):
        setattr(request, attribute, '')
        assert header not in request.headers
        if attribute == 'range':
            assert request.range is None
        else:
            assert not request.if_range
            assert webob_response() in request.if_range


@pytest.mark.parametrize('header,attribute', [
    pytest.param('If-Match', 'if_match', id='if-match'),
    pytest.param('If-None-Match', 'if_none_match', id='if-none-match'),
    pytest.param('If-Range', 'if_range', id='if-range'),
])
@http_test
async def test_bare_conditional_tags_quote_on_assignment_and_validate_on_access(proto, header, attribute):
    async with make_request(proto) as (request, _):
        setattr(request, attribute, 'opaque-token')
        assert request.headers[header] == '"opaque-token"'

    async with make_request(proto, headers={header: 'opaque-token'}) as (request, _):
        assert request.headers[header] == 'opaque-token'
        with pytest.raises(exc.HTTPBadRequest):
            getattr(request, attribute)
        assert request.headers[header] == 'opaque-token'


@http_test
async def test_list_fields_combine_for_parsing_without_changing_raw_storage(proto):
    values = ['"first"', 'W/"second"']
    async with make_request(proto, headers=[('If-None-Match', value) for value in values]) as (request, wire):
        assert 'first' in request.if_none_match and 'second' in request.if_none_match
        assert 'other' not in request.if_none_match
        assert request.headers.getall('If-None-Match') == ([', '.join(values)] if proto == 'wsgi' else values)
        assert _body_reads(proto, wire) == 0


@pytest.mark.parametrize('headers,policy', [
    pytest.param({'Accept': 'image/png'}, 'negotiate', id='no-406'),
    pytest.param({'Range': 'bytes=1-3', 'If-Range': '"v1"'}, 'range', id='no-206'),
    pytest.param({'If-None-Match': '"v1"'}, 'conditional', id='no-304'),
])
@http_test
async def test_typed_preferences_and_conditionals_do_not_change_ordinary_wire(proto, headers, policy):
    payload = b'abcdef'
    async with make_request(proto, headers=headers) as (request, wire):
        response = Response(payload, content_type='text/plain')
        response.etag = 'v1'
        if policy == 'negotiate':
            assert request.accept.best_match(['text/plain']) is None
        elif policy == 'range':
            assert response in request.if_range
            assert request.range.range_for_length(len(payload)) == (1, 4)
        else:
            assert response.etag in request.if_none_match
        emitted = await emit_response(proto, response, wire)
        status, fields, body = logical_response(proto, emitted)
        assert (status, body) == (200, payload)
        assert ('content-type', 'text/plain; charset=UTF-8') in fields
        assert ('content-length', '6') in fields
        assert all(name != 'content-range' for name, _ in fields)
        if proto == 'wsgi':
            [(start, _)], _ = emitted
            assert start == '200 OK'
        assert _body_reads(proto, wire) == 0


@http_test
async def test_shared_webob_cookie_refresh(webob_headers_request):
    async with webob_headers_request() as (request, _):
        assert request.cookies == {}
        for raw, expected in (
            ('a=b', {'a': 'b'}),
            ('070-it-:><?0', {}),
            ('foo=bar', {'foo': 'bar'}),
            ('...', {}),
            ('=foo', {}),
            ('dismiss-top=6; CP=null*; PHPSESSID=0a539d42abc001cdc762809248d4beed; a=42',
             {'CP': 'null*', 'PHPSESSID': '0a539d42abc001cdc762809248d4beed', 'a': '42', 'dismiss-top': '6'}),
            ('fo234{=bar blub=Blah', {'blub': 'Blah'}),
            ('foo="?foo"; Path=/', {'foo': '?foo'}),
            ('test=value', {'test': 'value'}),
        ):
            request.headers['Cookie'] = raw
            assert request.cookies == expected, raw
        del request.headers['Cookie']
        assert request.cookies == {}


@http_test
async def test_cookie_recovers_after_malformed_pair(proto):
    raw = 'first=one; \tbad{=skip next=two\tlast=three;end=four'
    async with make_request(proto, headers={'Cookie': raw}) as (request, _):
        assert request.cookies == {'first': 'one', 'next': 'two', 'last': 'three', 'end': 'four'}


# Edge inputs in Starlette's suite are derived from Tornado.
@pytest.mark.parametrize('pairs,expected', [
    pytest.param([('Cookie', r'mycookie="Hello\054 cookies!"')], {'mycookie': 'Hello, cookies!'}, id='quoted'),
    pytest.param([('Cookie', 'chips=ahoy; vienna=finger')], {'chips': 'ahoy', 'vienna': 'finger'}, id='ordinary'),
    pytest.param([('Cookie', 'keebler=E=mc2')], {'keebler': 'E=mc2'}, id='equals-in-value'),
    pytest.param([('Cookie', 'a=b; h=i; a=c')], {'a': 'c', 'h': 'i'}, id='repeated-name'),
])
@http_test
async def test_shared_starlette_request_cookies(starlette_headers_request, pairs, expected):
    async with starlette_headers_request(headers=pairs) as (request, _):
        assert request.cookies == expected


@http_test
async def test_shared_repeated_cookie_fields_are_raw_and_reparse(starlette_headers_request, proto, pytestconfig):
    pairs = [('Cookie', 'a=abc'), ('Cookie', 'b=def'), ('Cookie', 'c=ghi')]
    async with starlette_headers_request(headers=pairs) as (request, wire):
        assert request.cookies == {'a': 'abc', 'b': 'def', 'c': 'ghi'}

        if pytestconfig.getoption('--upstream'):
            return
        values = [value for _, value in pairs]
        assert request.headers.getall('Cookie') == (['; '.join(values)] if proto == 'wsgi' else values)
        request.headers.add('Cookie', 'b=replaced')
        assert request.cookies == {'a': 'abc', 'b': 'replaced', 'c': 'ghi'}
        request.headers['Cookie'] = 'a=only'
        assert request.cookies == {'a': 'only'}
        assert _body_reads(proto, wire) == 0


@http_test
async def test_shared_webob_quoted_cookie_with_semicolons(webob_headers_request):
    raw = r'keebler="E=mc2; L=\"Loves\"; fudge=\012;"'
    async with webob_headers_request(headers={'Cookie': raw}) as (request, _):
        assert request.cookies == {'keebler': 'E=mc2; L="Loves"; fudge=\n;'}


def test_response_header_views_stay_in_sync():
    response = Response()
    response.headerlist = [('X-A', 'one'), ('X-B', 'middle'), ('x-a', 'last')]
    assert response.headers['X-A'] == 'last'
    assert response.headers.getall('X-A') == ['one', 'last']
    response.headerlist.insert(1, ('x-a', 'inserted'))
    assert response.headers.getall('x-a') == ['one', 'inserted', 'last']
    response.headers.add('X-B', 'added')
    assert [(k.lower(), v) for k, v in response.headerlist] == [
        ('x-a', 'one'), ('x-a', 'inserted'), ('x-b', 'middle'), ('x-a', 'last'), ('x-b', 'added'),
    ]
    response.headers['x-a'] = 'replacement'
    assert response.headers.getall('X-A') == ['replacement']
    assert [v for k, v in response.headerlist if k.lower() == 'x-a'] == ['replacement']
    del response.headers['X-B']
    [(name, value)] = response.headerlist
    assert (name.lower(), value) == ('x-a', 'replacement')
    del response.headerlist[0]
    assert 'X-A' not in response.headers


def test_shared_webob_response_header_views(webob_response):
    response = webob_response()
    response.headers.update({'content-type': 'application/x-test'})
    assert response.headers.getall('content-type') == ['application/x-test']
    response.headers.clear()
    assert not response.headerlist
    response.headerlist = (('Content-Type', 'text/html; charset=UTF-8'),)
    assert response.headerlist == [('Content-Type', 'text/html; charset=UTF-8')]
    del response.headerlist
    assert response.headerlist == []
    response.headers = {'content-type': 'text/html'}
    [(name, value)] = response.headerlist
    assert (name.lower(), value) == ('content-type', 'text/html')


def test_shared_starlette_response_headers(starlette_response):
    response = starlette_response('hello, world', headers={'x-header-1': '123', 'x-header-2': '456'})
    response.headers['x-header-2'] = '789'
    assert response.headers['x-header-1'] == '123'
    assert response.headers['x-header-2'] == '789'


@pytest.mark.parametrize('content_type,raw,media,charset', [
    ('text/plain;charset=ISO-8859-1', 'text/plain;charset=ISO-8859-1', 'text/plain', 'ISO-8859-1'),
    ('text/plain', 'text/plain; charset=UTF-8', 'text/plain', 'UTF-8'),
    ('application/json', 'application/json', 'application/json', None),
    ('application/json; charset=ISO-8859-1', 'application/json; charset=ISO-8859-1', 'application/json', 'ISO-8859-1'),
    ('application/foo; charset=UTF-8', 'application/foo; charset=UTF-8', 'application/foo', 'UTF-8'),
])
def test_shared_webob_response_media_types(webob_response, content_type, raw, media, charset):
    response = webob_response(content_type=content_type, body=b'test')
    assert response.headers['Content-Type'] == raw
    assert response.content_type == media
    assert response.charset == charset
    assert response.body == b'test'
    response.content_type = None
    assert response.content_type is None
    assert response.charset is None
    assert 'Content-Type' not in response.headers
    response.content_type = None
    assert response.content_type is None


def test_shared_webob_response_charset_mutation(webob_response):
    response = webob_response(charset='UTF-16')
    assert response.content_type == 'text/html'
    assert response.charset == 'UTF-16'
    response.charset = 'iso8859-1'
    assert response.headers['Content-Type'] == 'text/html; charset=iso8859-1'
    del response.charset
    assert response.charset is None
    assert response.content_type == 'text/html'
    response = webob_response(content_type='application/json')
    response.content_type = 'application/foo'
    assert response.content_type == 'application/foo'
    assert response.headers['Content-Type'] == 'application/foo'
    response.content_type = 'text/html'
    assert isinstance(response.headers['Content-Type'], str)
    with pytest.raises(TypeError):
        response.content_type = b'text/html'
    del response.content_type
    assert response.content_type is None
    assert 'Content-Type' not in response.headers


@pytest.mark.parametrize('property_name,header,assigned,raw,expected', [
    pytest.param('content_length', 'Content-Length', 12, '12', 12, id='length'),
    pytest.param('location', 'Location', '/test.html', '/test.html', '/test.html', id='location'),
    pytest.param('content_disposition', 'Content-Disposition', 'attachment; filename="a.txt"',
                 'attachment; filename="a.txt"', 'attachment; filename="a.txt"', id='disposition'),
    pytest.param('accept_ranges', 'Accept-Ranges', 'bytes', 'bytes', 'bytes', id='accept-ranges'),
    *[pytest.param(prop.replace('-', '_'), prop, datetime(2006, 1, 1, 12),
                   'Sun, 01 Jan 2006 12:00:00 GMT', datetime(2006, 1, 1, 12, tzinfo=timezone.utc),
                   id=prop) for prop in ('date', 'last-modified', 'expires')],
])
def test_shared_webob_response_typed_fields(webob_response, property_name, header, assigned, raw, expected):
    response = webob_response()
    response.headerlist = []
    assert getattr(response, property_name) is None
    response.headers[header] = raw
    assert getattr(response, property_name) == expected
    del response.headers[header]
    setattr(response, property_name, assigned)
    assert getattr(response, property_name) == expected
    assert response.headers[header] == raw
    delattr(response, property_name)
    assert getattr(response, property_name) is None
    assert header not in response.headers


@pytest.mark.parametrize('assigned,raw,expected', [
    pytest.param((0, 5, 12), 'bytes 0-4/12', (0, 5, 12), id='bounded'),
    pytest.param((0, 99, None), 'bytes 0-98/*', (0, 99, None), id='unknown-length'),
    pytest.param((None, None, 100), 'bytes */100', (None, None, 100), id='unsatisfied'),
    pytest.param((0, 100, 100), 'bytes 0-99/100', (0, 100, 100), id='full'),
])
def test_shared_webob_response_content_range(webob_response, assigned, raw, expected):
    response = webob_response()
    assert response.content_range is None
    response.headers['Content-Range'] = raw
    parsed = response.content_range
    assert (parsed.start, parsed.stop, parsed.length) == expected
    del response.headers['Content-Range']
    response.content_range = assigned
    assert response.headers['Content-Range'] == raw
    parsed = response.content_range
    assert (parsed.start, parsed.stop, parsed.length) == expected
    del response.content_range
    assert response.content_range is None
    assert 'Content-Range' not in response.headers


@pytest.mark.parametrize('tag,typed,raw', [
    pytest.param('foo', 'foo', '"foo"', id='plain'),
    pytest.param('release 1', 'release 1', '"release 1"', id='space'),
    pytest.param('W/"release 1"', 'release 1', 'W/"release 1"', id='weak-space'),
    pytest.param('"foo"', 'foo', '"foo"', id='quoted'),
    pytest.param('a"b', 'a"b', r'"a\"b"', id='embedded-quote'),
    pytest.param('W/"foo"', 'foo', 'W/"foo"', id='weak'),
    pytest.param(r'W/"a\"b"', 'a"b', r'W/"a\"b"', id='weak-embedded-quote'),
    pytest.param(('foo', True), 'foo', '"foo"', id='strong-tuple'),
    pytest.param(('foo', False), 'foo', 'W/"foo"', id='weak-tuple'),
    pytest.param(('"foo"', True), '"foo"', r'"\"foo\""', id='quoted-tuple'),
    pytest.param(('W/"foo"', True), 'W/"foo"', r'"W/\"foo\""', id='weak-looking-strong-tuple'),
    pytest.param(('W/"foo"', False), 'W/"foo"', r'W/"W/\"foo\""', id='weak-looking-weak-tuple'),
])
def test_shared_webob_response_etag(webob_response, tag, typed, raw):
    response = webob_response()
    assert response.etag is None
    response.etag = tag
    assert response.etag == typed
    assert response.headers['ETag'] == raw
    del response.etag
    assert response.etag is None
    assert 'ETag' not in response.headers


def test_shared_webob_response_cache_control(webob_response):
    response = webob_response()
    assert response.cache_control.max_age is None
    response.headers['Cache-Control'] = 'public, max-age=315360000'
    assert response.cache_control.public is True
    assert response.cache_control.max_age == 315360000
    response.cache_control = None
    assert response.cache_control.max_age is None
    response.cache_control.max_age = 10
    assert response.headers['Cache-Control'] == 'max-age=10'
    response.cache_control = {'a': 'b'}
    assert response.headers['Cache-Control'] == 'a=b'
    del response.cache_control
    assert 'Cache-Control' not in response.headers
    assert response.cache_control.max_age is None
    response = webob_response()
    response.cache_control = 'abc'
    assert response.headers['Cache-Control'] == 'abc'


@pytest.mark.parametrize('directives,raw', [
    ({'header': 'a'}, 'header=a'), ({'header': None}, 'header'),
])
def test_shared_webob_cache_control_serialization(webob_response, directives, raw):
    response = webob_response()
    response.cache_control = directives
    assert response.headers['Cache-Control'] == raw


def test_cache_control_serialization_escapes_quoted_value():
    response = Response()
    response.cache_control = {'header': '""'}
    assert response.headers['Cache-Control'] == r'header="\"\""'
    assert response.cache_control['header'] == '""'


def test_shared_webob_md5_etag(webob_response):
    response = webob_response()
    body = b"""\
In A.D. 2101
War was beginning.
Captain: What happen ?
Mechanic: Somebody set up us the bomb.
Operator: We get signal.
Captain: What !
Operator: Main screen turn on.
Captain: It's You !!
Cats: How are you gentlemen !!
Cats: All your base are belong to us.
Cats: You are on the way to destruction.
Captain: What you say !!
Cats: You have no chance to survive make your time.
Cats: HA HA HA HA ....
Captain: Take off every 'zig' !!
Captain: You know what you doing.
Captain: Move 'zig'.
Captain: For great justice."""
    response.body = body
    response.md5_etag()
    assert response.etag == 'pN8sSTUrEaPRzmurGptqmw'
    assert response.headers['ETag'] == '"pN8sSTUrEaPRzmurGptqmw"'
    assert 'Content-MD5' not in response.headers
    response.md5_etag(b'The quick brown fox jumps over the lazy dog', set_content_md5=True)
    assert response.etag == 'nhB9nTcrtoJr2B01QqQZ1g'
    assert response.headers['ETag'] == '"nhB9nTcrtoJr2B01QqQZ1g"'
    assert response.headers['Content-MD5'] == 'nhB9nTcrtoJr2B01QqQZ1g=='
    assert response.body == body


@http_test
async def test_md5_etag_uses_body_state_without_pulling_producer(proto):
    response = Response()
    pulled = []

    def producer():
        pulled.append(True)
        yield b'abc'

    async def async_producer():
        pulled.append(True)
        yield b'abc'

    response.body_io.stream = producer() if proto == 'wsgi' else async_producer()
    try:
        with pytest.raises(exc.BodyNotBufferedError):
            response.md5_etag()
        assert 'ETag' not in response.headers
        response.md5_etag(b'abc')
        assert response.headers['ETag'] == '"kAFQmDzST7DWlj99KOF/cg"'
        assert not pulled
        assert response.body_io.is_streaming
        if proto == 'wsgi':
            assert list(response.body_io.stream) == [b'abc']
        else:
            assert [chunk async for chunk in response.body_io.stream] == [b'abc']
        with pytest.raises(exc.BodyConsumedError):
            response.md5_etag()
        assert pulled == [True]
    finally:
        if proto == 'wsgi':
            response.body_io.drop()
        else:
            await response.body_io.drop()


def _body_reads(proto, wire):
    return wire['wsgi.input'].reads if proto == 'wsgi' else wire[1].calls


@http_test
async def test_request_authorization_and_range_accept_typed_tuples(proto):
    async with make_request(proto) as (request, _):
        request.authorization = ('Digest', {'uri': '/?a=b'})
        assert request.authorization.params == {'uri': '/?a=b'}
        assert request.headers['Authorization'] == 'Digest uri="/?a=b"'
        del request.authorization
        assert request.authorization is None

        request.range = (1, 4)
        assert request.headers['Range'] == 'bytes=1-3'
        assert request.range.range_for_length(8) == (1, 4)
        del request.range
        assert 'Range' not in request.headers


def test_response_cache_mapping_reads_and_updates_current_headerlist():
    response = Response(headers={'Cache-Control': 'max-age=5'})
    cache = response.cache_control
    response.headerlist.append(('cache-control', 'no-store'))
    assert cache.max_age == 5
    assert cache.no_store
    cache.max_age = 10
    assert response.headers.getall('Cache-Control') == ['max-age=10, no-store']
    del cache.no_store
    assert response.headers.getall('Cache-Control') == ['max-age=10']


@http_test
async def test_conditional_tag_lists_accept_opaque_trailing_backslashes(proto):
    value = '"first\\","second"'
    async with make_request(proto, headers={'If-None-Match': value}) as (request, _):
        assert request.headers['If-None-Match'] == value
        assert 'first\\' in request.if_none_match
        assert 'second' in request.if_none_match


@pytest.mark.parametrize('owner', [Request.blank, Response], ids=['request', 'response'])
def test_cache_control_edits_preserve_escaped_extension(owner):
    message = owner(headers={'Cache-Control': r'ext="a\"b\\c"'})
    cache = message.cache_control
    assert cache['ext'] == 'a"b\\c'
    cache.max_age = 10
    assert set(message.headers['Cache-Control'].split(', ')) == {r'ext="a\"b\\c"', 'max-age=10'}
    assert cache['ext'] == 'a"b\\c'
    assert cache.max_age == 10


@pytest.mark.parametrize('raw', [
    'Thu, 01 Jan 1970 1:02:003 GMT',
    'Xyz, 01 Jan 1970 01:02:03 GMT',
])
def test_non_http_date_is_rejected_on_typed_access(raw):
    request = Request.blank(headers={'If-Modified-Since': raw})
    assert request.headers['If-Modified-Since'] == raw
    with pytest.raises(exc.HTTPBadRequest):
        _ = request.if_modified_since


def test_response_tag_compatibility_does_not_relax_request_validators():
    request = Request.blank(headers={'If-Match': '"release 1"'})
    with pytest.raises(exc.HTTPBadRequest):
        _ = request.if_match


def test_range_ignores_empty_list_elements_but_requires_a_range():
    request = Request.blank(headers={'Range': 'bytes=0-9, ,20-29'})
    assert request.range is None
    assert request.headers['Range'] == 'bytes=0-9, ,20-29'
    request.headers['Range'] = 'bytes=, ,0-9,'
    assert request.range.range_for_length(40) == (0, 10)
    request.headers['Range'] = 'bytes=, ,'
    with pytest.raises(exc.HTTPBadRequest):
        _ = request.range


def test_digest_authorization_ignores_empty_list_elements():
    request = Request.blank(headers={'Authorization': 'Digest username = "me", , realm="app"'})
    assert request.authorization.params == {'username': 'me', 'realm': 'app'}
    request.headers['Authorization'] += ', invalid'
    with pytest.raises(exc.HTTPBadRequest):
        _ = request.authorization
