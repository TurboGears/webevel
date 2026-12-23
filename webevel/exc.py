"""HTTP exceptions — each is a Response subclass (WebOb semantics). Stub."""

_NOT_IMPLEMENTED = (
    "webevel is not implemented yet — tests/ is the acceptance suite for it"
)


class HTTPException(Exception):
    def __init__(self, *args, **kwargs):
        raise NotImplementedError(_NOT_IMPLEMENTED)


class HTTPBadRequest(HTTPException):
    pass


class HTTPUnauthorized(HTTPException):
    pass


class HTTPForbidden(HTTPException):
    pass


class HTTPNotFound(HTTPException):
    pass


class HTTPMethodNotAllowed(HTTPException):
    pass


class HTTPInternalServerError(HTTPException):
    pass


class HTTPFound(HTTPException):
    pass
