# webevel

One HTTP request and response API for WSGI and ASGI, with WebOb-style properties and a separate WebSocket interface. The primary migration target is TurboGears 2 and its applications.

**Status: specification and acceptance tests.** The package is still a stub. The examples below show the intended API, not working code. Target: Python 3.10+ and zero runtime dependencies.

Import the main types from `webevel` and exceptions from `webevel.exc`:

```python
from webevel import Request, Response
from webevel.exc import HTTPBadRequest
```

**Implementation handoff:** [GitHub issue #1](https://github.com/TurboGears/webevel/issues/1) lists the work in order and defines the completion criteria. Start with the first open sub-issue whose blockers are closed. Follow the [requirements](REQUIREMENTS.md) rather than the older tests or package stubs.

## Reading a request

Construction reads metadata, not the incoming body. A framework can inspect headers and reject a request before reading an upload. Acquire form parameters at the application boundary:

```python
# WSGI
request = Request.from_wsgi(environ)
request.read_params()
```

```python
# ASGI
request = Request.from_asgi(scope, receive, send)
await request.read_params()
```

The same application code then works with either request:

```python
def search(request):
    tags = request.params.getall('tag')
    return Response(json_body={'tags': tags})
```

`read_params()` acquires and parses forms but leaves JSON and binary uploads unread. To buffer any body, call `request.body_io.fill()` on WSGI or `await request.body_io.fill()` on ASGI. After filling, access `request.POST`, `request.params` or `request.json_body` directly. Parsing happens synchronously on first access. For large uploads, consume the incoming stream instead.

The request creator also owns [cleanup](REQUIREMENTS.md#webevel-upload-004). Keep the request alive until the response finishes streaming. Call `request.close()` after WSGI iteration or early close. On ASGI, `await request.close()` in `finally` after emission. Also clean up when dispatch fails before emission.

## Documentation

- [Requirements](REQUIREMENTS.md) — the public contract and intentional differences from WebOb and Starlette.
- [Design](DESIGN.md) — why protocol adapters, body storage and framework policy are separate.
- [TurboGears migration](TURBOGEARS_CHANGES.md) — downstream changes and the integration acceptance gate.
- [Testing](tests/README.md) — running the suite, reusing upstream cases and tracking divergences.
