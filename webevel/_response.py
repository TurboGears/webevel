"""Protocol-independent HTTP response."""

from email.message import Message

from ._collections import _Headers


class Response:
    """Protocol-independent HTTP response."""

    def __init__(self, body=b'', *, headers=None, headerlist=None, content_type='text/html'):
        if headerlist is not None:
            if headers is not None:
                raise TypeError('Specify headers or headerlist, not both')
            headers = headerlist
        self._headers = _Headers(headers if headers is not None else ())
        self._body = body

        # Default only the effective field, leaving other supplied pairs intact.
        if not self._headers._transform_last('Content-Type', _with_default_charset):
            if content_type is not None:
                self.headers.add('Content-Type', _with_default_charset(content_type))

    @property
    def headers(self):
        return self._headers

    @headers.setter
    def headers(self, value):
        self._headers._headerlist = value

    @property
    def headerlist(self):
        return self._headers._headerlist

    @headerlist.setter
    def headerlist(self, value):
        self._headers._headerlist = value

    @headerlist.deleter
    def headerlist(self):
        self._headers.clear()

    @property
    def content_type(self):
        value = self.headers.get('Content-Type')
        return None if value is None else value.partition(';')[0].strip().lower()

    def __call__(self, environ, start_response):
        raise NotImplementedError

    async def asgi(self, scope, receive, send):
        raise NotImplementedError


def _with_default_charset(value):
    if value.lstrip().lower().startswith('text/'):
        # Inspect parameters without reserializing the caller's header value.
        message = Message()
        message['Content-Type'] = value
        if message.get_param('charset') is None:
            return f'{value}; charset=UTF-8'
    return value
