"""webevel — protocol-independent Request/Response abstraction (WSGI + ASGI).

This module is currently a stub: the pytest suite under ``tests/`` is the
acceptance test that the real implementation must pass.
"""

__version__ = "0.0.0"

from . import exc  # noqa: F401  (HTTP exceptions, WebOb-style)

_NOT_IMPLEMENTED = (
    "webevel is not implemented yet — tests/ is the acceptance suite for it"
)


class Request:
    """Protocol-independent request. Built from WSGI environ or ASGI scope."""

    @classmethod
    def from_wsgi(cls, environ):
        raise NotImplementedError(_NOT_IMPLEMENTED)

    @classmethod
    async def from_asgi(cls, scope, receive, send):
        raise NotImplementedError(_NOT_IMPLEMENTED)

    @classmethod
    def blank(cls, path="/", **kwargs):
        raise NotImplementedError(_NOT_IMPLEMENTED)


class Response:
    """Protocol-independent response. Emits via WSGI __call__ or async .asgi()."""

    def __init__(self, *args, **kwargs):
        raise NotImplementedError(_NOT_IMPLEMENTED)

    def __call__(self, environ, start_response):
        raise NotImplementedError(_NOT_IMPLEMENTED)

    async def asgi(self, scope, receive, send):
        raise NotImplementedError(_NOT_IMPLEMENTED)
