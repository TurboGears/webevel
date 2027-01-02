"""Standalone response and error behavior, independent of HTTP emission."""

import pytest

from webevel import BodyIO, Response, exc


@pytest.mark.parametrize('chunks', [list, tuple])
def test_materialized_chunks_use_current_charset_and_replace_encoded_length(chunks):
    response = Response(b'old length', content_type='text/plain; charset=latin-1')
    io = response.body_io
    assert isinstance(io, BodyIO)
    response.headers['Content-Length'] = '99'
    io.stream = chunks(['é', b'a', bytearray(b'b'), memoryview(b'c')])
    assert response.body_io is io
    assert response.body == b'\xe9abc'
    assert response.content_length == 4
    assert response.headers['Content-Length'] == '4'
    assert io.is_buffered and not (io.is_async or io.is_streaming or io.is_consumed)
    assert io.fill() is None
    assert io.file.read(2) == b'\xe9a'
    assert io.peek(3) == b'\xe9ab'
    assert b''.join(io.stream) == b'\xe9abc'
    assert b''.join(io.stream) == b'\xe9abc'
    assert io.file.read() == b'bc'
    with pytest.raises(OSError):
        io.file.write(b'no')

    with pytest.raises(TypeError):
        io.stream = [b'new', 3]
    assert response.body == b'\xe9abc'
    assert response.content_length == 4

    io.stream = chunks()
    assert response.body == b''
    assert response.content_length == 0


@pytest.mark.parametrize('declared', ['3', '03'])
def test_materialized_length_keeps_a_matching_raw_field_in_place(declared):
    fields = [('X-Trace', 'first'), ('cOnTeNt-LeNgTh', declared), ('x-trace', 'last')]
    response = Response(text='éa', headerlist=fields)
    assert response.content_length == 3
    assert response.headerlist[:3] == fields

    response.body_io.stream = ('é', b'b')
    assert response.headerlist[:3] == fields
    response.body = b'longer'
    assert response.headers.getall('Content-Length') == ['6']
    assert response.headers.getall('X-Trace') == ['first', 'last']


def test_default_http_error_keeps_a_matching_raw_length_in_place():
    fields = [('cOnTeNt-LeNgTh', '13'), ('X-Trace', 'keep')]
    error = exc.HTTPNotFound(headers=fields)
    assert error.body == b'404 Not Found'
    assert error.headers['Content-Type'] == 'text/plain; charset=UTF-8'
    assert error.headerlist[:2] == fields


def test_dropped_materialized_response_can_be_replaced():
    response = Response('original')
    io = response.body_io
    original_file = io.file
    assert original_file.seek(3) == 3
    assert original_file.read() == b'ginal'
    assert io.drop() is None
    assert original_file.closed
    assert io.drop() is None
    assert io.is_consumed and not (io.is_buffered or io.is_streaming)
    assert 'Content-Length' not in response.headers
    with pytest.raises(exc.BodyConsumedError):
        _ = response.body
    response.json_body = None
    assert response.body_io is io
    assert io.is_buffered and not io.is_consumed
    replacement_file = io.file
    assert replacement_file is not original_file
    assert replacement_file.read() == b'null'
    assert b''.join(io.stream) == b'null'
    assert response.body == b'null'
    assert response.content_length == 4


def test_charset_updates_only_effective_media_field_without_rewriting_parameters():
    fields = [('Content-Type', 'text/unused'), ('X-Keep', 'one'),
              ('content-type', 'text/plain; title="a; charset=not-a-parameter"; charset=UTF-8; x=raw'),
              ('X-Keep', 'two')]
    response = Response(text='café', headerlist=fields, charset='latin-1')
    assert response.body == b'caf\xe9'
    assert response.headerlist[:4] == [*fields[:2], (
        'content-type', 'text/plain; title="a; charset=not-a-parameter"; charset=latin-1; x=raw',
    ), fields[3]]
    del response.charset
    assert response.headers['Content-Type'] == 'text/plain; title="a; charset=not-a-parameter"; x=raw'


def test_json_preserves_explicit_media_from_direct_edits_and_header_view_replacement():
    response = Response()
    # Replacing the default with the same spelling is still an explicit choice.
    response.headers['Content-Type'] = response.headers['Content-Type']
    response.json_body = 1
    assert response.content_type == 'text/html'

    response = Response()
    response.headerlist.append(('cOnTeNt-TyPe', 'application/problem+json; profile="about:blank"'))
    response.json_body = {'error': 'gone'}
    assert response.headers.getall('Content-Type') == [
        'text/html; charset=UTF-8', 'application/problem+json; profile="about:blank"',
    ]
    response.headers = {'X-New': 'yes'}
    response.json_body = None
    assert response.body == b'null'
    assert response.content_type is None


def test_headerlist_in_place_append_keeps_media_inference():
    response = Response()
    response.headerlist += [('X-Trace', 'one')]
    response.json_body = {'ok': True}
    assert response.headers['Content-Type'] == 'application/json'
    assert response.headers['X-Trace'] == 'one'


def test_setting_charset_requires_a_content_type_but_clearing_does_not():
    response = Response(content_type=None)
    with pytest.raises(AttributeError):
        response.charset = 'ISO-8859-1'
    response.charset = None
    del response.charset
    assert response.charset is None
    assert 'Content-Type' not in response.headers


def test_inferred_json_preserves_explicit_charset_but_uses_utf8():
    response = Response(json_body='café', charset='UTF-16')
    assert response.headers['Content-Type'] == 'application/json; charset=UTF-16'
    assert response.body == b'"caf\\u00e9"'
    response.json_body = 'été'
    assert response.charset == 'UTF-16'
    assert response.json_body == 'été'


def test_json_assignment_retains_explicit_charset_when_promoting_inferred_media():
    response = Response(charset='ISO-8859-1')
    response.json_body = {'name': 'café'}
    assert response.headers['Content-Type'] == 'application/json; charset=ISO-8859-1'
    assert response.body == b'{"name": "caf\\u00e9"}'
    assert response.json_body == {'name': 'café'}

    response.text = 'é'
    assert response.charset == 'ISO-8859-1'
    assert response.body == b'\xe9'
    assert response.content_length == 1


@pytest.mark.parametrize('status', ['200 ', '200 bad\nreason', '200 bad\rreason', 200.0, None])
def test_invalid_status_preserves_previous_status(status):
    response = Response(status='218 Local reason')
    with pytest.raises(ValueError):
        response.status_code = status
    assert response.status == '218 Local reason'
    assert response.status_int == 218


def test_named_http_exception_raises_and_retains_response_and_diagnostics():
    error = exc.HTTPNotFound('café', comment='private', headers=[
        ('X-Trace', 'first'), ('x-trace', 'second'),
        ('Content-Type', 'text/plain; charset=latin-1'),
    ])
    with pytest.raises(exc.HTTPException) as caught:
        raise error
    response = caught.value
    assert response is error
    assert isinstance(response, Response)
    assert response.detail == str(response) == 'café'
    assert response.comment == 'private'
    assert response.body == b'404 Not Found\ncaf\xe9'
    assert response.headers.getall('X-Trace') == ['first', 'second']
    assert response.content_length == len(response.body)


@pytest.mark.parametrize('representation, expected', [({}, b''), ({'body': b'kept'}, b'kept'),
                                                      ({'json_body': None}, b'null')])
def test_not_modified_only_defaults_to_empty_in_process(representation, expected):
    response = exc.HTTPNotModified(**representation)
    assert response.body == expected
    assert response.location is None


@pytest.mark.parametrize('alias', ['status', 'status_code'])
@pytest.mark.parametrize('construct', [exc.HTTPNotFound, exc.HTTPNotModified, exc.HTTPFound])
def test_named_http_exception_owns_constructor_status_but_is_mutable(construct, alias):
    fields = {'location': '/target'} if construct is exc.HTTPFound else {}
    with pytest.raises(TypeError):
        construct(**fields, **{alias: 499})

    error = construct(**fields)
    error.status_code = 499
    assert error.status == '499 Unknown Client Error'


def test_explicit_error_representations_and_generic_status():
    error = exc.HTTPException(status_code='499 Local failure', json_body=None, detail='diagnostic')
    assert str(error) == 'diagnostic'
    assert error.status == '499 Local failure'
    assert error.body == b'null'
    assert error.content_type == 'application/json'
    assert str(exc.HTTPException(status_code='499 Local failure', json_body=None)) == '499 Local failure'
    assert exc.HTTPBadRequest(body=b'', detail='diagnostic').body == b''


def test_http_exception_constructor_rejects_conflicting_representations():
    with pytest.raises(TypeError):
        exc.HTTPBadRequest(text='', json_body=None)


def test_only_named_redirects_require_exact_explicit_destination():
    destination = './next%2Fpage?item=1#part'
    redirect = exc.HTTPFound(destination, headers=[('Location', '/ignored'), ('X-Trace', 'yes')])
    assert redirect.location == destination
    assert redirect.headers.getall('Location') == [destination]
    assert redirect.headers['X-Trace'] == 'yes'
    assert exc.HTTPMultipleChoices().location is None
    assert exc.HTTPException(status_code=302).location is None
    assert Response(status=302).location is None
    with pytest.raises(ValueError):
        exc.HTTPFound(headers={'Location': destination})
