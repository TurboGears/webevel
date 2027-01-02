"""webevel — protocol-independent Request/Response abstraction (WSGI + ASGI).

The pytest suite under ``tests/`` defines the acceptance contract.
"""

__version__ = "0.0.0"

from . import exc  # noqa: F401  (HTTP exceptions, WebOb-style)
from ._body import BodyIO as BodyIO
from ._body import UploadedFile as UploadedFile
from ._collections import MultiDict as MultiDict
from ._request import REQUEST_STATE as REQUEST_STATE
from ._request import Request as Request
from ._response import Response as Response
