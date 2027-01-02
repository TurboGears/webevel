"""Standalone Response contract and clean public upstream fragments.

WebOb 1.8.11, tests/test_response.py: Copyright (c) 2007 Ian Bicking and
Contributors; MIT notice in reference/webob/LICENSE.txt.
Starlette 1.11.2, tests/test_responses.py: Copyright © 2018 Encode OSS Ltd;
BSD 3-Clause notice in reference/starlette/LICENSE.md.
"""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie
from math import isnan

import pytest

from webevel import Response


@pytest.fixture
def webob_response(pytestconfig):
    if pytestconfig.getoption('--upstream'):
        from webob import Response as WebObResponse

        return WebObResponse
    return Response


# WebOb: test_set_response_status_{str_no_reason,str_generic_reason,code_generic_reason},
# test_set_status, test_status_code_set (public view only).
@pytest.mark.parametrize('operation,value,code,status', [
    pytest.param('default', None, 200, '200 OK', id='default'),
    pytest.param('construct', 201, 201, '201 Created', id='numeric-constructor'),
    pytest.param('construct', '200', 200, '200 OK', id='numeric-string-constructor'),
    pytest.param('construct', '218 A custom reason', 218, '218 A custom reason', id='custom-constructor'),
    pytest.param('construct', 100, 100, '100 Continue', id='lower-bound'),
    pytest.param('construct', 599, 599, '599 Unknown Server Error', id='upper-bound'),
    pytest.param('alias', 201, 201, '201 Created', id='status-code-constructor'),
    pytest.param('status', 404, 404, '404 Not Found', id='numeric-assignment'),
    pytest.param('status', '200', 200, '200 OK', id='numeric-string-assignment'),
    pytest.param('status', '299', 299, '299 Success', id='generic-success'),
    pytest.param('status', '218 Keep this  spacing', 218, '218 Keep this  spacing', id='custom-assignment'),
    pytest.param('status_code', 299, 299, '299 Success', id='status-code-assignment'),
    pytest.param('status_int', 499, 499, '499 Unknown Client Error', id='status-int-assignment'),
])
def test_shared_webob_status(webob_response, operation, value, code, status):
    if operation == 'construct':
        response = webob_response(status=value)
    elif operation == 'alias':
        response = webob_response(status_code=value)
    elif operation == 'default':
        response = webob_response()
    else:
        response = webob_response(status=400)
        setattr(response, operation, value)
    assert response.status == status
    assert type(response.status_int) is type(response.status_code) is int
    assert response.status_int == response.status_code == code


# WebOb: test_set_response_status_bad.
def test_shared_webob_bad_status_assignment(webob_response):
    response = webob_response()
    with pytest.raises(ValueError):
        response.status = 'ThisShouldFail'


# WEBOB-RESP-001: WebOb's status_code setter is not a full constructor alias.
@pytest.mark.parametrize('value,code,status', [
    pytest.param('299', 299, '299 Success', id='numeric-string'),
    pytest.param('218 Local reason', 218, '218 Local reason', id='custom-reason'),
])
def test_status_code_constructor_accepts_all_status_spellings(value, code, status):
    response = Response(status_code=value)
    assert response.status == status
    assert response.status_int == response.status_code == code


def test_status_constructor_rejects_both_aliases():
    with pytest.raises(TypeError):
        Response(status=200, status_code=200)


# WEBOB-RESP-001: WebOb does not apply the same validation to full strings.
@pytest.mark.parametrize('value', [
    pytest.param(99, id='below-range'),
    pytest.param(600, id='above-range'),
    pytest.param('099 Too low', id='full-string-below-range'),
    pytest.param('600 Too high', id='full-string-above-range'),
    pytest.param('ThisShouldFail', id='not-a-code'),
    pytest.param('200OK', id='missing-separator'),
    pytest.param('200.5 OK', id='non-integer-code'),
    pytest.param('0200 OK', id='not-three-digits'),
])
def test_malformed_status_rejected_on_construction_and_assignment(value):
    with pytest.raises(ValueError):
        Response(status=value)
    with pytest.raises(ValueError):
        Response(status_code=value)
    response = Response(status=201)
    with pytest.raises(ValueError):
        response.status = value


@pytest.mark.parametrize('attribute', [
    pytest.param('status_int', id='status-int'),
    pytest.param('status_code', id='status-code'),
])
@pytest.mark.parametrize('value', [pytest.param(99, id='below-range'), pytest.param(600, id='above-range')])
def test_status_integer_aliases_reject_out_of_range(attribute, value):
    response = Response()
    with pytest.raises(ValueError):
        setattr(response, attribute, value)


# WebOb: test_content_type (default fields), test_body_set_under_body_doesnt_exist,
# test_text_set_no_charset, test_text_set_not_unicode,
# test_body_set_not_unicode_or_str. Typed media changes are in test_step09_headers.py.
def test_shared_webob_default_empty_representation(webob_response):
    response = webob_response()
    assert response.body == b''
    assert response.content_length == 0
    assert response.headers['Content-Length'] == '0'
    assert response.content_type == 'text/html'
    assert response.charset == 'UTF-8'
    assert response.headers['Content-Type'] == 'text/html; charset=UTF-8'


def test_shared_webob_body_length_and_text(webob_response):
    response = webob_response('abc')
    assert response.body == b'abc'
    assert response.content_length == 3
    response.charset = 'utf-8'
    response.body = b'La Pe\xc3\xb1a'
    assert response.text == 'La Peña'
    response.charset = None
    response.text = 'abc'
    assert response.text == 'abc'
    with pytest.raises(TypeError):
        response.text = b'La Pe\xc3\xb1a'
    with pytest.raises(TypeError):
        response.body = object()


# Starlette: test_empty_response, test_non_empty_response, test_text_response,
# test_bytes_response, test_response{,_typed,_non_contiguous}_memoryview.
# WEBEVEL-RESP-001: the shared default claim is about empty bytes, not media type.
@pytest.mark.parametrize('body,media,expected,length', [
    pytest.param(b'', None, b'', '0', id='empty'),
    pytest.param('hi', None, b'hi', '2', id='non-empty'),
    pytest.param('hello, world', 'text/plain', b'hello, world', '12', id='text'),
    pytest.param(b'xxxxx', 'image/png', b'xxxxx', '5', id='bytes'),
    pytest.param(memoryview(b'\xc0'), None, b'\xc0', '1', id='memoryview'),
    pytest.param(memoryview(b'01234567').cast('I'), None, b'01234567', '8', id='typed-memoryview'),
    pytest.param(memoryview(b'01234567')[::2], None, b'0246', '4', id='strided-memoryview'),
])
def test_shared_starlette_body_octets(pytestconfig, body, media, expected, length):
    if pytestconfig.getoption('--upstream'):
        from starlette.responses import Response as StarletteResponse

        response = StarletteResponse(body, media_type=media)
    else:
        response = Response(body) if media is None else Response(body, content_type=media)
    assert response.body == expected
    assert response.headers['Content-Length'] == length


# Starlette: test_json_none_response. Explicit None is JSON, not an omitted body.
def test_shared_starlette_json_none_response(pytestconfig):
    if pytestconfig.getoption('--upstream'):
        from starlette.responses import JSONResponse

        response = JSONResponse(None)
    else:
        response = Response(json_body=None)
    assert response.body == b'null'
    assert response.headers['Content-Type'] == 'application/json'


# WEBEVEL-RESP-001 / WEBEVEL-RESP-003: all supported values produce bytes and
# length changes with encoded octets, regardless of the previous representation.
@pytest.mark.parametrize('value,expected', [
    pytest.param('été', b'\xc3\xa9t\xc3\xa9', id='str'),
    pytest.param(b'\x00\xff', b'\x00\xff', id='bytes'),
    pytest.param(bytearray(b'abc'), b'abc', id='bytearray'),
    pytest.param(memoryview(b'01234567').cast('I'), b'01234567', id='typed-memoryview'),
    pytest.param(memoryview(b'01234567')[::2], b'0246', id='strided-memoryview'),
])
def test_body_types_on_construction_and_assignment(value, expected):
    previous = Response(json_body={'old': True})
    previous.body = value
    for response in (Response(value), Response(body=value), previous):
        assert type(response.body) is bytes
        assert response.body == expected
        assert response.content_length == len(expected)
        assert response.headers['Content-Length'] == str(len(expected))


@pytest.mark.parametrize('args,kwargs', [
    pytest.param((b'',), {'body': b''}, id='positional-and-keyword-body'),
    pytest.param((b'',), {'text': ''}, id='positional-body-and-text'),
    pytest.param((), {'body': b'', 'text': ''}, id='keyword-body-and-text'),
    pytest.param((), {'body': b'', 'json_body': None}, id='body-and-json-null'),
    pytest.param((), {'text': '', 'json_body': None}, id='text-and-json-null'),
    pytest.param((), {'body': None}, id='null-body'),
    pytest.param((), {'body': [b'x']}, id='chunks-not-a-body'),
    pytest.param((), {'text': b'x'}, id='bytes-not-text'),
    pytest.param((), {'json_body': object()}, id='non-serializable-json'),
])
def test_rejects_conflicting_or_invalid_representations(args, kwargs):
    with pytest.raises(TypeError):
        Response(*args, **kwargs)


# WEBEVEL-RESP-001: initial headers merge with defaults, and their Content-Type
# wins over the content_type argument. Unlike WebOb, supplying fields does not
# turn off inferred media types.
@pytest.mark.parametrize('kwargs,raw,media,charset,body', [
    pytest.param({'content_type': 'text/plain'}, 'text/plain; charset=UTF-8', 'text/plain',
                 'UTF-8', b'caf\xc3\xa9', id='text-default-charset'),
    pytest.param({'content_type': 'text/plain; charset=ISO-8859-1'},
                 'text/plain; charset=ISO-8859-1', 'text/plain', 'ISO-8859-1', b'caf\xe9', id='type-charset'),
    pytest.param({'headers': {'Content-Type': 'text/plain; charset=ISO-8859-1'},
                  'content_type': 'application/json'},
                 'text/plain; charset=ISO-8859-1', 'text/plain', 'ISO-8859-1', b'caf\xe9', id='header-wins'),
    pytest.param({'headerlist': [('Content-Type', 'text/plain; charset=UTF-8')],
                  'content_type': 'application/json', 'charset': 'ISO-8859-1'},
                 'text/plain; charset=ISO-8859-1', 'text/plain', 'ISO-8859-1', b'caf\xe9', id='charset-overrides-header'),
    pytest.param({'content_type': 'text/plain; charset=UTF-8', 'charset': 'ISO-8859-1'},
                 'text/plain; charset=ISO-8859-1', 'text/plain', 'ISO-8859-1', b'caf\xe9', id='charset-overrides-argument'),
    pytest.param({'headers': [('Content-Type', 'text/plain')]},
                 'text/plain; charset=UTF-8', 'text/plain', 'UTF-8', b'caf\xc3\xa9', id='header-default-charset'),
    pytest.param({'content_type': None}, None, None, None, b'caf\xc3\xa9', id='suppress-default-type'),
])
def test_text_constructor_media_precedence(kwargs, raw, media, charset, body):
    response = Response(text='café', **kwargs)
    assert response.headers.getall('Content-Type') == ([] if raw is None else [raw])
    assert response.content_type == media
    assert response.charset == charset
    assert response.body == body
    assert response.text == 'café'
    assert response.content_length == len(body)
    assert response.headers['Content-Length'] == str(len(body))


@pytest.mark.parametrize('kwargs,custom_header', [
    pytest.param({'headers': {'X-A': 'yes'}}, 'yes', id='mapping'),
    pytest.param({'headers': [('X-A', 'yes')]}, 'yes', id='ordered-pairs'),
    pytest.param({'headerlist': [('X-A', 'yes')]}, 'yes', id='headerlist'),
    pytest.param({'headerlist': []}, None, id='empty-headerlist'),
])
def test_initial_fields_merge_with_generated_defaults(kwargs, custom_header):
    response = Response('hi', **kwargs)
    assert response.headers['Content-Type'] == 'text/html; charset=UTF-8'
    assert response.headers['Content-Length'] == '2'
    assert response.headers.get('X-A') == custom_header


def test_rejects_both_header_constructor_inputs():
    with pytest.raises(TypeError):
        Response(headers={}, headerlist=[])


@pytest.mark.parametrize('attribute,replacement', [
    pytest.param('headers', {'X-B': 'new'}, id='headers'),
    pytest.param('headerlist', [('X-B', 'new')], id='headerlist'),
])
def test_replacing_header_view_does_not_restore_default_media_type(attribute, replacement):
    response = Response('hi', headers={'X-A': 'old'})
    setattr(response, attribute, replacement)
    assert len(response.headerlist) == 1
    assert response.headers['X-B'] == 'new'
    assert 'X-A' not in response.headers
    assert response.content_type is None
    assert response.charset is None
    response.text = 'été'
    assert response.body == b'\xc3\xa9t\xc3\xa9'
    assert 'Content-Type' not in response.headers
    assert response.headers['Content-Length'] == '5'


def test_text_assignment_invalidates_old_length_and_uses_current_charset():
    response = Response(b'old length', content_type='text/plain')
    response.charset = 'ISO-8859-1'
    response.text = 'été'
    assert response.body == b'\xe9t\xe9'
    assert response.text == 'été'
    assert response.content_length == 3
    assert response.headers['Content-Length'] == '3'
    response.charset = 'UTF-8'
    response.text = 'été'
    assert response.body == b'\xc3\xa9t\xc3\xa9'
    assert response.text == 'été'
    assert response.content_length == 5
    assert response.headers['Content-Length'] == '5'
    response.body = b''
    assert response.body == b''
    assert response.content_length == 0
    assert response.headers['Content-Length'] == '0'


# WEBEVEL-RESP-001: unlike WebOb test_response_json_body, use json.dumps default
# spacing and infer JSON on assignment too. Starlette JSONResponse rejects the
# nonfinite extensions and uses compact, unescaped-Unicode JSON (not parity).
@pytest.mark.parametrize('value,encoded', [
    pytest.param({'name': 'café', 'numbers': [1, 2]}, b'{"name": "caf\\u00e9", "numbers": [1, 2]}', id='object'),
    pytest.param([True, None], b'[true, null]', id='array'),
    pytest.param('café', b'"caf\\u00e9"', id='string'),
    pytest.param(42, b'42', id='number'),
    pytest.param(None, b'null', id='null'),
    pytest.param(float('nan'), b'NaN', id='nan'),
    pytest.param(float('inf'), b'Infinity', id='infinity'),
    pytest.param(float('-inf'), b'-Infinity', id='negative-infinity'),
])
def test_json_representation_and_length_on_construction_and_assignment(value, encoded):
    previous = Response('old bytes')
    previous.json_body = value
    for response in (Response(json_body=value), previous):
        assert response.body == encoded
        assert response.content_length == len(encoded)
        assert response.headers['Content-Length'] == str(len(encoded))
        assert response.headers['Content-Type'] == 'application/json'
        assert response.content_type == 'application/json'
        assert response.charset is None
        if encoded == b'NaN':
            assert isnan(response.json_body)
        else:
            assert response.json_body == value


@pytest.mark.parametrize('kwargs,media', [
    pytest.param({'content_type': 'application/problem+json'}, 'application/problem+json', id='argument'),
    pytest.param({'headers': {'Content-Type': 'application/vnd.example+json'},
                  'content_type': 'application/problem+json'}, 'application/vnd.example+json', id='header-wins'),
    pytest.param({'content_type': 'text/html'}, 'text/html; charset=UTF-8', id='explicit-default-html'),
    pytest.param({'content_type': 'application/json; charset=UTF-16'},
                 'application/json; charset=UTF-16', id='json-still-utf8'),
])
def test_explicit_media_type_survives_json_construction_and_assignment(kwargs, media):
    response = Response(json_body=['é', 'x'], **kwargs)
    assert response.headers['Content-Type'] == media
    assert response.body == b'["\\u00e9", "x"]'
    response.json_body = None
    assert response.headers['Content-Type'] == media
    assert response.body == b'null'
    assert response.content_length == 4
    assert response.headers['Content-Length'] == '4'


def test_json_constructor_can_suppress_inferred_media_type():
    response = Response(json_body=None, content_type=None)
    assert response.body == b'null'
    assert response.content_type is None
    assert 'Content-Type' not in response.headers


def test_media_type_set_after_construction_survives_json_assignment():
    response = Response('hi')
    response.content_type = 'application/problem+json'
    response.json_body = {'error': 'gone'}
    assert response.content_type == 'application/problem+json'
    assert response.body == b'{"error": "gone"}'


# WebOb: test_cookies, test_http_only_cookie, test_set_cookie_overwrite.
def test_shared_webob_cookie_append_and_overwrite(webob_response):
    response = webob_response()
    response.set_cookie('x', 'test')
    assert response.headers.getall('Set-Cookie') == ['x=test; Path=/']
    response.set_cookie('other', 'keep')
    response.set_cookie('x', '2', overwrite=True)
    assert response.headers.getall('Set-Cookie') == ['other=keep; Path=/', 'x=2; Path=/']
    response.set_cookie('foo', 'foo', httponly=True)
    assert response.headers.getall('Set-Cookie') == [
        'other=keep; Path=/', 'x=2; Path=/', 'foo=foo; Path=/; HttpOnly',
    ]


# WebOb: test_set_cookie_expires_is_None_and_max_age_is_int and the pinned
# test_set_cookie_expires_is_timedelta_and_max_age_is_None.
@pytest.mark.parametrize('kwargs,ages', [
    pytest.param({'max_age': 100}, ('100',), id='max-age'),
    pytest.param({'expires': timedelta(days=1)}, ('86399', '86400'), id='expires'),
])
def test_shared_webob_cookie_expiration(webob_response, kwargs, ages):
    response = webob_response()
    response.set_cookie('a', '1', **kwargs)
    [field] = response.headers.getall('Set-Cookie')
    cookie = SimpleCookie(field)['a']
    assert cookie.value == '1'
    assert cookie['path'] == '/'
    assert cookie['max-age'] in ages
    assert parsedate_to_datetime(cookie['expires']) > datetime.now(timezone.utc)


# WebOb: test_delete_cookie, test_delete_cookie_with_path, test_delete_cookie_with_domain.
@pytest.mark.parametrize('scope,path,domain', [
    pytest.param({}, '/', '', id='default'),
    pytest.param({'path': '/abc'}, '/abc', '', id='path'),
    pytest.param({'path': '/abc', 'domain': 'example.com'}, '/abc', 'example.com', id='path-and-domain'),
])
def test_shared_webob_cookie_deletion_scope(webob_response, scope, path, domain):
    response = webob_response()
    response.headers['Set-Cookie'] = 'a=2; Path=/'
    response.delete_cookie('a', **scope)
    original, deleted = response.headers.getall('Set-Cookie')
    assert original == 'a=2; Path=/'
    cookie = SimpleCookie(deleted)['a']
    assert cookie.value == ''
    assert cookie['path'] == path
    assert cookie['domain'] == domain
    assert cookie['max-age'] == '0'
    assert parsedate_to_datetime(cookie['expires']) < datetime.now(timezone.utc)


# Starlette: test_set_cookie_samesite_none (no test client required).
def test_shared_starlette_cookie_samesite_none(pytestconfig):
    if pytestconfig.getoption('--upstream'):
        from starlette.responses import Response as StarletteResponse

        response = StarletteResponse('Hello, world!', media_type='text/plain')
    else:
        response = Response('Hello, world!', content_type='text/plain')
    response.set_cookie('mycookie', 'myvalue', samesite=None)
    assert response.headers['Set-Cookie'] == 'mycookie=myvalue; Path=/'


def test_same_name_cookies_and_scoped_deletion_preserve_separate_fields():
    response = Response(headers=[('Set-Cookie', 'sess=root; Path=/')])
    response.set_cookie('sess', 'nested', path='/area', domain='example.com', comment='login',
                        max_age=60, secure=True, httponly=True, samesite='lax')
    response.delete_cookie('sess', path='/area', domain='example.com')
    root, nested, deleted = response.headers.getall('Set-Cookie')
    assert root == 'sess=root; Path=/'
    cookie = SimpleCookie(nested)['sess']
    assert cookie.value == 'nested'
    assert cookie['path'] == '/area'
    assert cookie['domain'] == 'example.com'
    assert cookie['comment'] == 'login'
    assert cookie['max-age'] == '60'
    assert cookie['secure'] is True
    assert cookie['httponly'] is True
    assert cookie['samesite'] == 'lax'
    expired = SimpleCookie(deleted)['sess']
    assert expired.value == ''
    assert expired['path'] == '/area'
    assert expired['domain'] == 'example.com'
    assert expired['max-age'] == '0'
    assert parsedate_to_datetime(expired['expires']) < datetime.now(timezone.utc)
    assert [value for name, value in response.headerlist if name.lower() == 'set-cookie'] == [root, nested, deleted]


def test_cookie_overwrite_uses_live_headerlist_without_rewriting_other_fields():
    response = Response()
    response.set_cookie('sess', 'old')
    kept = ('set-cookie', 'other="keep; quoted"; Path=/')
    response.headerlist.extend([kept, ('SET-COOKIE', 'sess=direct; Path=/area')])
    response.set_cookie('sess', 'new; quoted', overwrite=True)
    other, new = response.headers.getall('Set-Cookie')
    assert other == kept[1]
    assert SimpleCookie(new)['sess'].value == 'new; quoted'
    assert kept in response.headerlist

    response.headers['Set-Cookie'] = 'sess=raw; Path=/'
    response.delete_cookie('sess', path='/area')
    raw, deleted = [value for name, value in response.headerlist if name.lower() == 'set-cookie']
    assert raw == 'sess=raw; Path=/'
    assert SimpleCookie(deleted)['sess']['path'] == '/area'


def test_shared_webob_cookie_samesite_none_requires_secure(webob_response):
    response = webob_response()
    with pytest.raises(ValueError):
        response.set_cookie('sess', 'new', samesite='none')
    response.set_cookie('sess', 'new', samesite='none', secure=True)
    [field] = response.headers.getall('Set-Cookie')
    cookie = SimpleCookie(field)['sess']
    assert cookie['samesite'] == 'none'
    assert cookie['secure'] is True



def test_shared_webob_cookie_scope_escapes_attribute_delimiters(webob_response):
    response = webob_response()
    scope = {'path': '/team;mode=beta', 'domain': 'example.com;flag'}
    response.set_cookie('sess', 'new', **scope)
    response.delete_cookie('sess', **scope)
    original, expired = response.headers.getall('Set-Cookie')
    for value in (original, expired):
        attributes = value.split('; ')
        assert r'Path=/team\073mode=beta' in attributes
        assert r'Domain=example.com\073flag' in attributes
    assert 'Max-Age=0' in expired.split('; ')
