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

`read_params()` acquires forms, including multipart uploads, under the [method and media-type rules](REQUIREMENTS.md#webevel-param-001). For non-forms, it leaves the body unread and `params` contains query values only. To acquire bytes without parsing, call `request.body_io.fill()` on WSGI or `await request.body_io.fill()` on ASGI. After filling, `POST`, `params` and `json_body` parse synchronously on access. Accessing form parameters before acquisition raises `BodyNotBufferedError`. For large bodies that do not need parsing, consume the incoming stream instead.

Use an `asyncio` ASGI worker when buffering request bodies that may exceed 1 MiB. Above 1 MiB, [buffering spills to disk](REQUIREMENTS.md#body-io) using Python’s shared `asyncio` thread pool, which is not available on Trio. Direct incoming streaming does not use this spool.

The request creator also owns [cleanup](REQUIREMENTS.md#webevel-upload-004). Keep the request alive through response iteration. On WSGI, close the response iterable before calling `request.close()`, even if the server closes it before the first pull. On ASGI, `await request.close()` in `finally` after emission. Also clean up when dispatch fails before emission.

## Documentation

- [Requirements](REQUIREMENTS.md) — the public contract and intentional differences from WebOb and Starlette.
- [Design](DESIGN.md) — why protocol adapters, body storage and framework policy are separate.
- [TurboGears migration](TURBOGEARS_CHANGES.md) — downstream changes and the integration acceptance gate.
- [Testing](tests/README.md) — running the suite, reusing upstream cases and tracking divergences.
