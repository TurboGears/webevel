"""Dual-protocol test harness.

Every test builds a webevel.Request through a WSGI environ (sync API) or an
ASGI scope/receive/send (async API) — parametrized by the ``proto`` fixture —
and emits a webevel.Response back through the same protocol.

The harness defines the webevel API the acceptance suite expects:

  req = Request.from_wsgi(environ)                 # sync
  req = await Request.from_asgi(scope, receive, send)  # async, drains body
  resp(environ, start_response)                    # sync WSGI emission
  await resp.asgi(scope, receive, send)            # async ASGI emission
"""
import asyncio
import io

import pytest

from webevel import Request, Response  # noqa: F401  (harness contract)


def _normalize_headers(headers):
    """Accept a dict or a list of (name, value) tuples; return list of tuples."""
    if headers is None:
        return []
    if isinstance(headers, dict):
        return list(headers.items())
    return list(headers)


def wsgi_environ(method="GET", path="/", query_string="", body=b"", headers=None,
                 scheme="http", server_name="localhost", server_port="80",
                 remote_addr="127.0.0.1", script_name=""):
    env = {
        "REQUEST_METHOD": method,
        "SCRIPT_NAME": script_name,
        "PATH_INFO": path,
        "QUERY_STRING": query_string,
        "SERVER_NAME": server_name,
        "SERVER_PORT": server_port,
        "SERVER_PROTOCOL": "HTTP/1.1",
        "REMOTE_ADDR": remote_addr,
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": scheme,
        "wsgi.input": io.BytesIO(body),
        "wsgi.errors": io.StringIO(),
        "wsgi.multithread": False,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    if body:
        env["CONTENT_LENGTH"] = str(len(body))
    merged = {}
    for name, value in _normalize_headers(headers):
        lname = name.lower()
        if lname == "content-type":
            env["CONTENT_TYPE"] = value
        elif lname == "content-length":
            env["CONTENT_LENGTH"] = value
        else:
            key = "HTTP_" + name.upper().replace("-", "_")
            # WSGI environ cannot hold duplicate keys; join with ", " (HTTP-equivalent)
            merged[key] = value if key not in merged else merged[key] + ", " + value
    env.update(merged)
    return env


def asgi_http_scope(method="GET", path="/", query_string="", body=b"", headers=None,
                    scheme="http", root_path="", body_chunks=None):
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in _normalize_headers(headers)
    ]
    if isinstance(query_string, str):
        query_string = query_string.encode("latin-1")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.5"},
        "http_version": "1.1",
        "method": method,
        "scheme": scheme,
        "path": path,
        "raw_path": path.encode("latin-1"),
        "query_string": query_string,
        "root_path": root_path,
        "headers": raw_headers,
        "client": ("127.0.0.1", 54321),
        "server": ("localhost", 80),
    }
    if body_chunks is None:
        body_chunks = [body]
    messages = [
        {"type": "http.request", "body": chunk, "more_body": i < len(body_chunks) - 1}
        for i, chunk in enumerate(body_chunks)
    ]

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    sent = []

    async def send(message):
        sent.append(message)

    return scope, receive, send, sent


def make_request(proto, **kwargs):
    """Build a webevel.Request via the given protocol. Returns (request, ctx).

    ``body_chunks=[b"foo", b"bar"]`` sends the body as multiple ASGI
    ``http.request`` messages (more_body=True); on WSGI it is the same bytes
    in wsgi.input.
    """
    chunks = kwargs.pop("body_chunks", None)
    if chunks is not None:
        kwargs["body"] = b"".join(chunks)
    if proto == "wsgi":
        env = wsgi_environ(**kwargs)
        return Request.from_wsgi(env), ("wsgi", env)
    scope, receive, send, sent = asgi_http_scope(body_chunks=chunks, **kwargs)
    req = asyncio.run(Request.from_asgi(scope, receive, send))
    return req, ("asgi", scope, receive, send, sent)


def emit_response(ctx, resp):
    """Emit a webevel.Response through the protocol in ctx.

    Returns a normalized dict so WSGI and ASGI results are directly comparable:
    {"status_code": int, "headers": [(str, str)], "body": bytes}
    """
    if ctx[0] == "wsgi":
        env = ctx[1]
        captured = {}

        def start_response(status, headers, exc_info=None):
            captured["status"] = status
            captured["headers"] = list(headers)

        body = b"".join(resp(env, start_response))
        parts = captured["status"].split(None, 1)
        return {
            "status_code": int(parts[0]),
            "reason": parts[1] if len(parts) > 1 else "",
            "headers": [(k, v) for k, v in captured["headers"]],
            "body": body,
        }
    _, scope, receive, send, sent = ctx
    asyncio.run(resp.asgi(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    reason = start.get("reason_phrase", b"")
    if isinstance(reason, bytes):
        reason = reason.decode("latin-1")
    return {
        "status_code": start["status"],
        "reason": reason,
        "headers": [(k.decode("latin-1"), v.decode("latin-1")) for k, v in start["headers"]],
        "body": body,
    }


@pytest.fixture(params=["wsgi", "asgi"])
def proto(request):
    """Run each test through both the sync (WSGI) and async (ASGI) APIs."""
    return request.param
