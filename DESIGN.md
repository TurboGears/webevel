# webevel — design decisions

## D1. Protocol independence is the core goal

`Request` and `Response` are built from raw WSGI (`environ`, `start_response`) or
ASGI (`scope`, `receive`, `send`) entities, but the consuming framework must not need
to know which protocol is in play. Raw `environ` / `scope` are **hidden** from the
public API. If a future need arises to expose them, that will be an explicit,
additive decision — not a default.

## D2. WebOb naming wins

Whenever a choice has to be made between WebOb and Starlette naming for a method or
attribute, **prefer the WebOb name** for backward compatibility with the existing
TurboGears `Request` / `Response` objects (`tg/request_local.py` subclasses WebOb's).
Starlette names are used only where WebOb has no counterpart and the concept is
ASGI-native (e.g. `is_disconnected`, `receive`/`send` channels, WebSocket).

## D3. One canonical internal model

Both protocols project into a single internal representation at construction:

- status: `int` code + reason phrase
- headers: ordered list of `(str, str)` pairs (duplicate `Set-Cookie` preserved;
  converted to/from `bytes` pairs at the ASGI edge)
- body: `bytes`

Everything else (url, params, cookies, method...) is derived from that model.

## D4. The request body is the one sync/async asymmetry

WSGI gives a synchronous `wsgi.input`; ASGI streams the body via async `http.request`
messages. `webevel.Request` buffers the body at construction on the ASGI path, so
the framework always sees a sync `body` property; an async `stream()` is additionally
exposed for streaming use cases.

## D5. Dual emission

`Response` emits on both protocols: sync `__call__(environ, start_response)` for WSGI
and `async asgi(scope, receive, send)` for ASGI (the standard ASGI app shape is a
single `async def __call__(scope, receive, send)` — TG will expose two thin app
wrappers, `TGWSGIApp` and `TGASGIApp`, around the shared core).

## D6. Exceptions are responses

HTTP exceptions (webob.exc-style) subclass `Response`, so `raise` and `return` both
work on both protocols.

## D7. Public surface

Derived in `TG_ATTRMAP.md`: WebOb members kept when TG needs them or Starlette has a
counterpart; WebSocket gets its own ASGI-only class.
