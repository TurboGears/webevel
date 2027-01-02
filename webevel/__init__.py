"""webevel — protocol-independent Request/Response abstraction (WSGI + ASGI).

The pytest suite under ``tests/`` defines the acceptance contract.
"""

__version__ = "0.0.0"

from . import exc  # noqa: F401  (HTTP exceptions, WebOb-style)
from ._collections import MultiDict as MultiDict
from ._response import BodyIO as BodyIO
from ._response import Response as Response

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
