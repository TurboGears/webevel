"""HTTP exceptions that can be raised or used as responses."""

from ._body import BodyConsumedError as BodyConsumedError
from ._body import BodyNotBufferedError as BodyNotBufferedError
from ._body import DisconnectionError as DisconnectionError
from ._response import Response as _Response


class HTTPException(_Response, Exception):
    """An HTTP response that can also be raised and caught."""

    _default_status = 500
    _default_content_type = 'text/plain'
    _named_status = None
    _explanation = None

    def __init__(self, detail=None, headers=None, comment=None, **response):
        if self._named_status is not None:
            if response.keys() & {'status', 'status_code'}:
                raise TypeError('Named HTTP exceptions supply their own status')
            response['status'] = self._named_status
        self.detail = detail
        self.comment = comment
        super().__init__(headers=headers, **response)
        Exception.__init__(self, detail)

    def __str__(self):
        if self.detail:
            return str(self.detail)
        return self.status if self._explanation is None else self._explanation

    def _default_body(self):
        if self.status_code == 304:
            return b''
        return f'{self.status}\n{self.detail}' if self.detail else self.status


class _Redirect(HTTPException):
    def __init__(self, location=None, *args, **kwargs):
        if not location:
            raise ValueError('A redirect requires an explicit location')
        super().__init__(*args, **kwargs)
        self.location = location


# WebOb 1.8.11 exception names and diagnostic explanations (see LICENSE).
_MOVED = 'The resource has been moved to'
_BAD_REQUEST = 'The server could not comply with the request since it is either malformed or otherwise incorrect.'
_SERVER_ERROR = 'The server has either erred or is incapable of performing the requested operation.'
_NAMED_STATUSES = (
    (300, 'MultipleChoices', _MOVED),
    (301, 'MovedPermanently', _MOVED),
    (302, 'Found', 'The resource was found at'),
    (303, 'SeeOther', _MOVED),
    (304, 'NotModified', ''),
    (305, 'UseProxy', 'The resource must be accessed through a proxy located at'),
    (307, 'TemporaryRedirect', _MOVED),
    (308, 'PermanentRedirect', _MOVED),
    (400, 'BadRequest', _BAD_REQUEST),
    (401, 'Unauthorized', 'This server could not verify that you are authorized to access the document '
     'you requested. Either you supplied the wrong credentials (e.g., bad password), or your browser '
     'does not understand how to supply the credentials required.'),
    (402, 'PaymentRequired', 'Access was denied for financial reasons.'),
    (403, 'Forbidden', 'Access was denied to this resource.'),
    (404, 'NotFound', 'The resource could not be found.'),
    (405, 'MethodNotAllowed', _BAD_REQUEST),
    (406, 'NotAcceptable', _BAD_REQUEST),
    (407, 'ProxyAuthenticationRequired', 'Authentication with a local proxy is needed.'),
    (408, 'RequestTimeout', 'The server has waited too long for the request to be sent by the client.'),
    (409, 'Conflict', 'There was a conflict when trying to complete your request.'),
    (410, 'Gone', 'This resource is no longer available. No forwarding address is given.'),
    (411, 'LengthRequired', 'Content-Length header required.'),
    (412, 'PreconditionFailed', 'Request precondition failed.'),
    (413, 'RequestEntityTooLarge', 'The body of your request was too large for this server.'),
    (414, 'RequestURITooLong', 'The request URI was too long for this server.'),
    (415, 'UnsupportedMediaType', _BAD_REQUEST),
    (416, 'RequestRangeNotSatisfiable', 'The Range requested is not available.'),
    (417, 'ExpectationFailed', 'Expectation failed.'),
    (422, 'UnprocessableEntity', 'Unable to process the contained instructions'),
    (423, 'Locked', 'The resource is locked'),
    (424, 'FailedDependency', 'The method could not be performed because the requested action '
     'dependended on another action and that action failed'),
    (428, 'PreconditionRequired', 'This request is required to be conditional'),
    (429, 'TooManyRequests', 'The client has sent too many requests in a given amount of time'),
    (431, 'RequestHeaderFieldsTooLarge', 'The request header fields were too large'),
    (451, 'UnavailableForLegalReasons', 'The resource is not available due to legal reasons.'),
    (500, 'InternalServerError', _SERVER_ERROR),
    (501, 'NotImplemented', _SERVER_ERROR),
    (502, 'BadGateway', 'Bad gateway.'),
    (503, 'ServiceUnavailable', 'The server is currently unavailable. Please try again at a later time.'),
    (504, 'GatewayTimeout', 'The gateway has timed out.'),
    (505, 'VersionNotSupported', 'The HTTP version is not supported.'),
    (507, 'InsufficientStorage', 'There was not enough space to save the resource'),
    (511, 'NetworkAuthenticationRequired', 'Network authentication is required'),
)

# Keep the named exports and lookup derived from the same inventory.
status_map = {}
for _code, _suffix, _explanation in _NAMED_STATUSES:
    _name = f'HTTP{_suffix}'
    _base = _Redirect if _code in (301, 302, 303, 305, 307, 308) else HTTPException
    _class = type(_name, (_base,), {
        '__module__': __name__, '_named_status': _code, '_explanation': _explanation,
    })
    globals()[_name] = status_map[_code] = _class
