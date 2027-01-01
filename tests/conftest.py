"""In-process HTTP inputs and raw wire capture for the acceptance tests."""
import asyncio
import inspect
import io
from contextlib import asynccontextmanager
from functools import wraps
from importlib.metadata import PackageNotFoundError, version
from itertools import islice

import pytest

from webevel import Request


def pytest_addoption(parser):
    parser.addoption("--upstream", action="store_true", help="Run shared cases against pinned upstreams")


def pytest_configure(config):
    if config.getoption("--upstream"):
        for package, expected in (("WebOb", "1.8.11"), ("Starlette", "1.11.2")):
            try:
                installed = version(package)
            except PackageNotFoundError as error:
                raise pytest.UsageError(f"--upstream requires {package}=={expected}; not installed") from error
            if installed != expected:
                raise pytest.UsageError(f"--upstream requires {package}=={expected}; found {installed}")


def wsgi_environ(method="GET", path="/", query_string="", body=b"", headers=None,
                 scheme="http", server_name="localhost", server_port=80,
                 remote_addr="127.0.0.1", script_name="", http_version="1.1",
                 input_terminated=False):
    env = {
        "REQUEST_METHOD": method,
        "SCRIPT_NAME": script_name.encode("utf-8").decode("latin-1"),
        "PATH_INFO": path.encode("utf-8").decode("latin-1"),
        "QUERY_STRING": query_string,
        "SERVER_NAME": server_name,
        "SERVER_PORT": str(server_port),
        "SERVER_PROTOCOL": f"HTTP/{http_version}",
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": scheme,
        "wsgi.input": _ObservedInput(body),
        "wsgi.errors": io.StringIO(),
        "wsgi.multithread": False,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    if remote_addr is not None:
        env["REMOTE_ADDR"] = remote_addr
    if input_terminated:
        env["wsgi.input_terminated"] = True
    for name, value in _header_pairs(headers):
        key = name.upper().replace("-", "_")
        if key not in ("CONTENT_TYPE", "CONTENT_LENGTH"):
            key = f"HTTP_{key}"
        # Split Cookie fields use a semicolon when flattened for WSGI.
        separator = "; " if key == "HTTP_COOKIE" else ", "
        env[key] = f"{env[key]}{separator}{value}" if key in env else value
    return env


def asgi_http_scope(method="GET", path="/", query_string="", headers=None,
                    scheme="http", server_name="localhost", server_port=80,
                    remote_addr="127.0.0.1", remote_port=54321, script_name="",
                    http_version="1.1", raw_path=None):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.5"},
        "http_version": http_version,
        "method": method,
        "scheme": scheme,
        "path": script_name + path,
        "query_string": query_string.encode("latin-1"),
        "root_path": script_name,
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1"))
                    for k, v in _header_pairs(headers)],
        "client": None if remote_addr is None else (remote_addr, remote_port),
        "server": (server_name, server_port),
    }
    if raw_path is not None:
        scope["raw_path"] = raw_path
    return scope


def asgi_receive(chunks, *, disconnect=False):
    if not chunks and not disconnect:
        chunks = [b""]
    events = iter({"type": "http.request", "body": chunk,
                   "more_body": disconnect or i < len(chunks) - 1}
                  for i, chunk in enumerate(chunks))

    async def receive():
        receive.calls += 1
        message = next(events, None)
        if message is not None:
            return message
        if disconnect:
            return {"type": "http.disconnect"}
        pytest.fail("Unexpected receive after the final request body event")

    receive.calls = 0
    return receive


def capture_wsgi(app, environ, *, limit=None):
    starts = []

    def start_response(status, headers, exc_info=None):
        starts.append((status, list(headers)))

    iterable = app(environ, start_response)
    try:
        # Even obtaining the iterator can start the producer.
        return starts, [] if limit == 0 else list(islice(iterable, limit))
    finally:
        if hasattr(iterable, "close"):
            iterable.close()


async def capture_asgi(app, scope, receive, *, sent=None, send=None):
    if sent is None:
        sent = []

    async def capture(message):
        snapshot = message.copy()
        if "headers" in snapshot:
            # Share the ordered pairs, not the sender's potentially one-shot iterable.
            snapshot["headers"] = tuple((name, value) for name, value in snapshot["headers"])
        if send is not None:
            await send(snapshot.copy())
        sent.append(snapshot)

    await app(scope, receive, capture)
    return sent


def http_test(case):
    """Use one event loop for the whole case, not individual ASGI calls."""
    @wraps(case)
    def run(*args, **kwargs):
        return asyncio.run(case(*args, **kwargs))

    return run


@asynccontextmanager
async def make_request(proto, *, body=b"", body_chunks=None, raw_path=None, **metadata):
    if proto == "wsgi":
        if body_chunks is not None:
            body = b"".join(body_chunks)
        wire = wsgi_environ(body=body, **metadata)
        with wire["wsgi.input"]:
            request = Request.from_wsgi(wire)
            try:
                yield request, wire
            finally:
                request.close()
    else:
        scope = asgi_http_scope(raw_path=raw_path, **metadata)
        receive = asgi_receive([body] if body_chunks is None else body_chunks)

        async def send(message):
            pytest.fail(f"Unexpected message while reading an HTTP request: {message!r}")

        request = construct_asgi_request(scope, receive, send)
        try:
            yield request, (scope, receive)
        finally:
            await request.close()


@asynccontextmanager
async def webob_request(*, body=b"", body_chunks=None, raw_path=None, **metadata):
    """Construct the WebOb request for an opt-in comparison without reading input."""
    from webob import Request as WebObRequest

    if body_chunks is not None:
        body = b"".join(body_chunks)
    wire = wsgi_environ(body=body, **metadata)
    with wire["wsgi.input"] as source:
        try:
            yield WebObRequest(wire), wire
        finally:
            # WebOb may replace wsgi.input when it buffers the body.
            if wire["wsgi.input"] is not source:
                wire["wsgi.input"].close()


@asynccontextmanager
async def starlette_request(*, body=b"", body_chunks=None, raw_path=None, **metadata):
    """Construct the Starlette request for an opt-in comparison without receiving input."""
    from starlette.requests import Request as StarletteRequest

    scope = asgi_http_scope(raw_path=raw_path, **metadata)
    receive = asgi_receive([body] if body_chunks is None else body_chunks)
    request = StarletteRequest(scope, receive)
    try:
        yield request, (scope, receive)
    finally:
        await request.close()


def construct_asgi_request(scope, receive, send):
    request = Request.from_asgi(scope, receive, send)
    if inspect.iscoroutine(request):
        request.close()
        pytest.fail("Request.from_asgi must construct synchronously; it returned a coroutine")
    return request


async def emit_response(proto, response, wire=None):
    if proto == "wsgi":
        return capture_wsgi(response, wsgi_environ() if wire is None else wire)
    if wire is None:
        wire = (asgi_http_scope(), asgi_receive([b""]))
    return await capture_asgi(response.asgi, *wire)


def logical_response(proto, wire):
    """Project only the shared fields of a completed ordinary HTTP response."""
    if proto == "wsgi":
        [(status, headers)], chunks = wire
        assert all(isinstance(chunk, bytes) for chunk in chunks), chunks
        return int(status.split(" ", 1)[0]), [(k.lower(), v) for k, v in headers], b"".join(chunks)
    assert len(wire) >= 2, wire
    start, *events = wire
    assert_asgi_start(start)
    assert all(event.get("type") == "http.response.body" for event in events), events
    assert all(event.get("more_body") is True for event in events[:-1]), events
    assert events[-1].get("more_body", False) is False, events[-1]
    chunks = [event.get("body", b"") for event in events]
    assert all(isinstance(chunk, bytes) for chunk in chunks), chunks
    return (start["status"], [(k.decode("latin-1"), v.decode("latin-1")) for k, v in start["headers"]],
            b"".join(chunks))


def assert_asgi_start(start):
    """Check the raw start of an ordinary ASGI response without trailers."""
    assert start.keys() - {"trailers"} == {"type", "status", "headers"}, start
    assert start["type"] == "http.response.start", start
    assert start.get("trailers", False) is False, start
    assert isinstance(start["status"], int), start
    assert all(isinstance(k, bytes) and k == k.lower() and isinstance(v, bytes)
               for k, v in start["headers"]), start


@pytest.fixture(params=["wsgi", "asgi"])
def proto(request):
    return request.param


def _header_pairs(headers):
    if hasattr(headers, "items"):
        return headers.items()
    return () if headers is None else headers


class _ObservedInput(io.BytesIO):
    reads = 0

    def read(self, *args):
        self.reads += 1
        return super().read(*args)

    def readline(self, *args):
        self.reads += 1
        return super().readline(*args)

    def readlines(self, *args):
        self.reads += 1
        return super().readlines(*args)

    def readinto(self, *args):
        self.reads += 1
        return super().readinto(*args)

    def __next__(self):
        self.reads += 1
        return super().__next__()
