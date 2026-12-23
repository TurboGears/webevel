# webevel acceptance tests

This suite is the **acceptance test** for the webevel implementation. It ports the
public-API surface of WebOb (`Pylons/webob`) and Starlette (`encode/starlette`) into a
single WebOb-named API that must work identically over WSGI (sync) and ASGI (async).

## How to run

```
python -m pytest tests            # from the webevel/ project root
```

## Structure

- `conftest.py` — the dual-protocol harness. `make_request(proto, ...)` builds a
  `webevel.Request` through a WSGI environ (`proto="wsgi"`, sync
  `Request.from_wsgi`) or an ASGI scope (`proto="asgi"`, `await Request.from_asgi`).
  `emit_response(ctx, resp)` sends a `webevel.Response` back through the same
  protocol (`resp(environ, start_response)` sync / `await resp.asgi(...)` async)
  and normalizes the result to `{"status_code", "headers", "body"}`.
- `test_*.py` — every test takes the `proto` fixture, so **each test runs on both
  the sync and the async API** (requirement 3).
- `reference/` — the original WebOb and Starlette test files whose coverage relies
  exclusively on public Request/Response APIs, kept verbatim for traceability
  (ignored by pytest; they import webob/starlette, not webevel).

## Requirements covered

1. Feature parity with WebOb + Starlette public APIs (see `../TG_ATTRMAP.md`).
2. TurboGears-friendly syntax: WebOb naming, so `tg.request` / `tg.response` code
   does not need to migrate (DESIGN.md D2).
3. Sync (WSGI) and async (ASGI) variants of every request/response test.
4. `test_dual_emission.py::test_wsgi_and_asgi_emission_are_equivalent` asserts the
   same logical response emits identically on both protocols.

## Deliberately deferred (per "defer features over complexity")

- WebSocket support (ASGI-only) — will get its own class later.
- `accept*` header parsing, multipart forms, conditional responses, file responses,
  static files — add when TG needs them.
- Exposing raw `environ`/`scope` — hidden by design (D1); `test_protocol_hidden.py`
  enforces it.
