# webevel

`webevel` is a Request/Response abstraction library that is **independent of the
transport protocol**. Today it abstracts over **WSGI** and **ASGI**; the design leaves
room for other protocols later (WebSocket-native, HTTP/3, in-process test calls...).

## Goal

A framework built on `webevel` works with `Request` and `Response` objects and **never
has to care whether the server spoke WSGI or ASGI**:

```
WSGI server ──► TGWSGIApp.__call__(environ, start_response) ──► Request.from_wsgi(environ) ─┐
                                                                                           ├─► your code sees only webevel.Request / webevel.Response
ASGI server ──► TGASGIApp.__call__(scope, receive, send) ──────► Request.from_asgi(scope, receive, send)
```

- `Request` / `Response` objects are **constructed from the raw protocol entities**
  (WSGI `environ`/`start_response`, or ASGI `scope`/`receive`/`send`), but those raw
  entities are **hidden** from the framework using the library. Whether `environ` or
  `scope` will ever be exposed is a decision for later — for now they stay internal.
- One canonical internal model (status int + reason, ordered header pairs, `bytes` body);
  each protocol projects its raw entities into that model at construction time and
  projects the response back out at emission time.
- The public API naming follows **WebOb** wherever possible, so existing TurboGears
  code that touches `tg.request` / `tg.response` keeps working (see `DESIGN.md`).
- Target: support **100% of both protocols** and all use cases, WebSocket included
  (WebSocket is ASGI-only; on WSGI servers it is simply unavailable).

## Layout

- `README.md` — this file
- `DESIGN.md` — design decisions and conventions
- `TG_ATTRMAP.md` — WebOb ↔ Starlette public API mapping used to derive the public surface
- `webevel/` — the package (stub until implemented)
- `tests/` — pytest acceptance suite; every test runs on both WSGI (sync) and ASGI
  (async) APIs; `tests/reference/` keeps the original WebOb/Starlette public-API tests
