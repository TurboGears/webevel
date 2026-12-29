# webevel requirements

This is the target contract, not a list of implemented features. [Design](DESIGN.md) explains the rationale. [TurboGears changes](TURBOGEARS_CHANGES.md) lists the work that belongs to the framework.

Each heading of the form `ORIGIN-AREA-NNN` is a stable link target. Keep IDs when moving requirements; never reuse an ID for a different behavior. The prefix identifies the primary source of the rule:

- `WEBOB` — preserved WebOb 1.8.11 behavior.
- `STARLETTE` — behavior adopted from Starlette, not necessarily its spelling.
- `WSGI` / `ASGI` — a transport requirement, not an upstream library convention.
- `WEBEVEL` — a webevel decision, including deliberate departures from upstream.

[Scope](#scope) · [Request](#request) · [Headers](#headers) · [Body I/O](#body-io) · [Parameters](#parameters) · [Uploads](#uploads) · [Limits](#limits) · [Response](#response) · [Exceptions](#exceptions) · [WebSocket](#websocket) · [Acceptance](#acceptance)

## Scope

### WEBEVEL-CORE-001

**Standalone library.** Support Python 3.10+ without mandatory or optional runtime dependencies. No framework-specific execution context, greenlet bridge or library-owned thread pool. References used in tests are not runtime dependencies.

### WEBEVEL-CORE-002

**One public API.** Prefer WebOb names and behavior unless a requirement below says otherwise. Do not expose WSGI `environ`, ASGI `scope`, raw `receive`/`send` channels or protocol-specific application invocation on the shared request. Do not emulate WSGI on ASGI. Allow framework subclasses, extension attributes and per-request `state` mapping access.

### WEBEVEL-CORE-003

**Policy stays outside the library.** Routing, authentication, sessions, controller argument binding, rendering, application delegation, static-file serving and transaction boundaries belong to the application or framework. Support HTTP content negotiation and conditional headers without automatically choosing renderers, applying conditional requests or serving byte ranges. WebOb's opt-in `conditional_response` behavior is not part of the contract.

## Request

WebOb exposes a WSGI environment and string URLs. Starlette exposes an ASGI scope and URL objects. Preserve HTTP data without exposing either transport dictionary.

### WEBEVEL-REQ-001

**Construction is synchronous.** `Request.from_wsgi(environ)` and `Request.from_asgi(scope, receive, send)` return a request without reading the body or awaiting a message. Metadata and query parameters are available immediately. Authorization can reject a request before any upload is consumed.

### WEBOB-REQ-001

**Identity and URLs.** Preserve `method`, `scheme`, `http_version`, `server_name`, `server_port`, `remote_addr`, `client_addr`, `host`, `host_port`, `host_url`, `application_url`, `url`, `path_url` and `relative_url()`. For `Host: example.com:8080`, `host` is `example.com:8080`, not just the hostname. Preserve WebOb's string URL and port conventions.

### WEBOB-REQ-002

**Mounts.** Keep `script_name`, `path_info`, `path`, `query_string`, `path_qs`, `url_encoding` and `path_info_pop()`. For `/app/orders?id=3` mounted at `/app`, `path_info` is `/orders`, `path_qs` is `/app/orders?id=3` and the prefix occurs only once. Preserve the distinction between decoded routing paths and quoted URLs. Popping a segment moves it into the mount prefix.

### WEBOB-REQ-003

**Construction and copies.** Support `Request.blank()`, `Request.from_bytes()` and `request.copy()` for in-process requests and middleware. A copy can change its mount path without changing the original and can reread an already buffered body. Calling a WSGI application through `get_response()` is not a shared request operation.

## Headers

WebOb provides typed headers and mutable mappings. Starlette exposes primarily raw values, with immutable request headers. Use WebOb-style operations on both sides.

### WEBOB-HEADER-001

**Ordered, case-insensitive headers.** Preserve separate values and order where supplied. `add()` appends, `getall()` returns all values in order, indexing returns the last and assignment replaces the field. No parallel `append()` or `getlist()` vocabulary. `response.headerlist` and `response.headers` reflect each other's changes, including replacement and deletion.

### WSGI-HTTP-001

**Transport fidelity.** Treat a combined WSGI header as received. Never infer arbitrary duplicate fields by splitting on commas. Preserve separate outgoing `Set-Cookie` fields. Emit a status string including its reason and an iterable of bytes.

### ASGI-HTTP-001

**Transport fidelity.** Preserve available duplicate request headers. Emit lowercase byte header names, byte values and numeric status in `http.response.start`. ASGI has no standard reason-phrase field. Send body messages in order and terminate the response correctly.

### WEBEVEL-HEADER-001

**Mutable inputs.** Mutating request headers invalidates affected derived values, including parsed cookies, negotiation results and form data. Reinterpret retained bytes rather than returning stale data. Editing `Content-Length` must not change the transport's original read boundary.

### WEBEVEL-HEADER-002

**Lazy validation.** Raw header strings remain accessible. Parse structured headers on first structured access. Invalid syntax raises `HTTPBadRequest` (400), not a silent fallback. A missing `Accept` means no preference; an unsupported but valid media type is not malformed. `Accept: text/html;q=banana` is invalid; `Accept: image/png` can yield no matches without producing an automatic 406. WebOb is more tolerant of malformed preferences.

### WEBOB-HEADER-002

**Negotiation.** Provide `accept`, `accept_language` and `accept_encoding`, preserving quality weights, exclusions, wildcards, ordering and public matching operations such as `acceptable_offers()`, `best_match()` and `quality()` where applicable. Access `Accept-Charset` through raw headers only.

### WEBOB-HEADER-003

**Common HTTP properties.** Support media type without parameters, charset, content length, authorization, user agent, referer, `is_xhr`, dates, cache control, conditional headers, ranges, content disposition, `location`, `etag` and `md5_etag()`. Typed changes must update the corresponding header, including quoting entity tags. Keep these operations independent of automatic HTTP policy.

### WEBOB-HEADER-004

**Cookies.** Parse request cookies, including quoted values. Preserve response `set_cookie()` and `delete_cookie()` behavior, including path, domain, expiration, `max_age`, `secure`, `httponly` and `samesite`. Setting multiple cookies must survive header merging and both emission paths.

## Body I/O

WebOb implicitly buffers on first access. Starlette offers asynchronous body methods. Webevel separates acquisition from ordinary Python values on **both** transports.

### WEBEVEL-BODY-001

**Explicit acquisition.** `request.body_io` and `response.body_io` expose `BodyIO`. Call `fill()` on a synchronous source or `await fill()` on an asynchronous one. Filling is idempotent. `body` returns complete `bytes`, never a prefix, proxy or awaitable. `text` and `json_body` interpret the complete body synchronously. Already materialized content needs no fill. Access before full buffering raises `BodyNotBufferedError` even on WSGI.

### WEBEVEL-BODY-002

**Source determines execution.** `is_async` indicates whether to await body operations, independent of the eventual response transport. Expose read-only `is_buffered`, `is_streaming` and `is_consumed` booleans. A response can be constructed before a transport is selected. Do not infer awaitability from the caller or a running event loop.

### WEBEVEL-BODY-003

**Incremental access.** `body_io.file` supports synchronous file operations on incoming WSGI data and on buffered requests. ASGI requires buffering before synchronous file access. `body_io.stream` supports asynchronous incoming chunks and buffered replay. Use these interfaces, not `request.body_file`, `response.app_iter` or a second `body_stream` property. Response producers are assigned to `response.body_io.stream`.

### WEBEVEL-BODY-004

**Non-destructive peek.** `peek(n)` returns the first `n` bytes, or fewer at end of input. Retain all bytes fetched, including excess from a large source chunk. Peeking 30 then 50 bytes returns overlapping prefixes. Neither call advances the logical stream for any subsequent reader, fill or emission. A partial peek does not make `.body` available.

### STARLETTE-BODY-001

**Replay rules.** A filled body can be streamed repeatedly. Direct consumption of a live stream is single-use, even if iteration stops after one chunk. Do not reconstruct a complete body from the remainder. A subsequent fill, second independent stream or complete body access raises `BodyConsumedError`. Reading an already buffered file does not destroy the stored body.

### WEBEVEL-BODY-005

**Explicit disposal.** `body_io.drop()` discards content and releases its resources without closing the connection. Drop an attached response stream before replacing it, even if iteration never started. Await asynchronous disposal. Ordinary materialized response values can replace each other directly.

### WEBEVEL-BODY-006

**Spooling.** Use memory first and spill to a temporary file. Await ASGI network input. Offload the threshold-crossing write and subsequent blocking disk operations during asynchronous acquisition through the standard library's shared executor. No worker is needed for memory-only writes. Preserve order and bounded pending writes. Do not close storage under an outstanding write. Reading `.body` can still load the entire buffered file into memory.

## Parameters

### WEBOB-PARAM-001

**Multidictionaries.** Preserve repeated values and order in `GET`, `POST` and `params`. For `?a=1&a=2`, indexing returns `'2'` and `getall('a')` returns `['1', '2']`. `mixed()` returns scalars for single values and lists for repeated ones. Combine query values before form values. Starlette exposes separate query and form collections instead.

### WEBEVEL-PARAM-001

**Explicit parameter acquisition.** Call `request.read_params()` on WSGI or `await request.read_params()` on ASGI before using body-dependent form parameters. Repeated acquisition does not reread the incoming stream. Unlike WebOb, property access alone must not initiate network reads. `GET` needs no body. Recognize URL-encoded and multipart forms, preserving WebOb's POST fallback when `Content-Type` is absent. Leave JSON and unrelated binary bodies unread. No implicit JSON merge or framework-specific `args_params`.

### WEBEVEL-PARAM-002

**Invalid input.** Reject invalid parameter character encoding and malformed form data with `HTTPBadRequest` (400). Do not silently substitute replacement characters or leak a `UnicodeDecodeError` to the application.

### WEBEVEL-PARAM-003

**JSON is explicit.** Once buffered, `request.json_body` attempts decoding regardless of media type, as in WebOb and Starlette. Accept any valid JSON value, not just objects. Unlike both references, invalid HTTP request JSON raises `HTTPBadRequest` (400). Do not add a separate `is_json` property. WebSocket JSON has a different [error contract](#starlette-ws-002).

## Uploads

WebOb keeps a seekable request and separate file storage. Starlette normally consumes the original stream when parsing forms. Webevel retains one replayable multipart body without duplicating every upload.

### WEBEVEL-UPLOAD-001

**Shared storage.** Multipart acquisition makes the original request body available. Each file field is an `UploadedFile` backed by its own bounded view of the shared content. Independent reads and seeks cannot change another view's logical position or expose other parts. Do not require a separate disk file per upload.

### WEBEVEL-UPLOAD-002

**File interface.** Expose `filename`, `type`, `headers`, `size`, `file` and `value`. `filename` is client metadata, not a local path. `value` materializes the complete file as bytes. Support `file.read()`, `seek()` and `tell()` on the file view, plus `upload.stream` and non-destructive `upload.peek(n)` directly. Share appropriate body I/O semantics without exposing a second `body_io` namespace on uploads.

### WEBEVEL-UPLOAD-003

**Materialization.** `upload.materialize()` returns a managed temporary path. `upload.materialize(destination)` writes the file to the caller's destination and returns that path. Do not add a separate `save()` method or change the submitted filename. Ordinary file-like consumers need no materialization.

### WEBEVEL-UPLOAD-004

**Ownership.** Dropping the request body must not invalidate live upload views. Keep uploads usable through response streaming. At request cleanup, release views, backing storage and managed temporary paths, including after failure, early termination or cancellation. Never remove a caller-owned destination.

## Limits

### WEBEVEL-LIMIT-001

**Request class defaults.** Allow uppercase class attributes to be overridden globally or on a `Request` subclass. `None` disables the individual limit. WebOb has no comparable default total cap. The multipart counts and text-field limit follow Starlette; the total buffered limit is specific to webevel.

| Attribute | Default | Scope |
|---|---:|---|
| `MAX_BUFFERED_BODY_SIZE` | 1 GiB | Total retained request body, including multipart data |
| `MAX_FILES` | 1,000 | File parts per multipart request |
| `MAX_FIELDS` | 1,000 | Non-file fields per multipart request |
| `MAX_FIELD_SIZE` | 1 MiB | Each multipart text field |

### WEBEVEL-LIMIT-002

**Enforcement.** Raise `HTTPRequestEntityTooLarge` (413) for exceeded limits. Check a known excessive length when buffering is selected, not during construction. Count actual bytes incrementally even without a length header. Bound bytes retained for peeking. Direct incoming file reads and streaming bypass the buffering cap. The spool threshold controls storage, not admission.

## Response

### WEBOB-RESP-001

**Status.** Default to `200 OK`. Keep the integer `status_int` and `status_code` synchronized with the `status` string on construction and mutation. Accept numeric codes, numeric strings and full status strings. Preserve explicit reason phrases and support nonstandard valid codes. Reject malformed status values.

### WEBEVEL-RESP-001

**Representation.** Default to WebOb's `text/html; charset=UTF-8`, unlike Starlette's untyped base response. Support `body`, `text`, `json_body`, `content_type` and `charset` on construction or mutation. Encode text with the response charset. JSON construction and assignment select `application/json` unless the caller explicitly chose another type. WebOb's setter leaves even its default HTML type unchanged.

### WEBEVEL-RESP-002

**Streaming sources.** Use a synchronous producer for WSGI and an asynchronous producer for ASGI. Unlike Starlette, never silently move a synchronous generator onto a worker thread. Materialized lists and tuples of byte chunks work on both. Accept `str`, `bytes`, `bytearray` and `memoryview` chunks; encode strings using the response charset. Emit bytes only.

### WEBEVEL-RESP-003

**Length.** Compute `Content-Length` from encoded bytes whenever possible without consuming a lazy stream, including materialized chunk collections and filled bodies. Leave unknown lengths unset unless explicitly supplied. Replacing the content invalidates its old length. Do not send a body for `HEAD`, 1xx, 204 or 304. Observe HTTP restrictions on length headers even for empty bodies.

### WEBEVEL-RESP-004

**Emission.** WSGI calls `response(environ, start_response)`; ASGI awaits `response.asgi(scope, receive, send)`. Send the same logical status, headers and body where both transports can express them. Stream incrementally without requiring prior materialization. Follow [WSGI](#wsgi-http-001) and [ASGI](#asgi-http-001) wire rules rather than comparing unlike protocol fields.

### WEBEVEL-RESP-005

**Disconnection and cleanup.** Report premature request body termination as `DisconnectionError`. Preserve iterator closure when the WSGI server finishes or closes early. The ASGI emitter stops on failed sends and closes its producer on completion, failure or cancellation. No separate disconnect watcher or public HTTP polling API. Server-Sent Events use ordinary `text/event-stream` responses, with no automatic heartbeat. An idle producer cannot rely on prompt failure detection.

## Exceptions

### WEBEVEL-EXC-001

**HTTP exceptions are responses.** `HTTPException` supports `raise` and `return`, unlike Starlette's handler-only exceptions. Provide WebOb-style named 3xx, 4xx and 5xx subclasses, `status_map` and generic status construction for custom codes. Include `HTTPNotModified`. No named 2xx exceptions. Use ordinary successful responses instead. Do not require WebOb to be installed.

### WEBEVEL-EXC-002

**Error representation.** Default to plain text with status and detail, independent of `Accept`, like Starlette rather than WebOb's automatic format negotiation. Preserve custom headers and explicit bodies, including JSON. Body suppression rules still apply. The framework chooses custom error pages or negotiation.

### WEBEVEL-REDIRECT-001

**Explicit targets.** Redirects require an explicit destination. Preserve relative `Location` references rather than making them absolute at emission. Starlette also supports relative redirects; WebOb resolves them against the request. No `add_slash=True` or automatic URL rewriting. A 304 is not a redirect to a new location.

## WebSocket

WebOb has no native counterpart. Starlette separates WebSocket and HTTP objects. Webevel keeps request metadata on the handshake `Request` and exposes a separate `WebSocket` capability, never raw transport events.

### WEBEVEL-WS-001

**Handshake.** `request.websocket` is `None` on ordinary HTTP, including WSGI. On a WebSocket handshake expose the pending socket, path, headers, cookies, query parameters, addresses and request state. No ordinary HTTP body acquisition. Preserve an available method; otherwise infer `GET` for HTTP/1.1 and `CONNECT` for HTTP/2 or HTTP/3. ASGI defaults an absent handshake version to HTTP/1.1. Do not infer the presence of a WebSocket from the method.

### WEBEVEL-WS-002

**Explicit acceptance.** Require `await socket.accept()` before messaging. Accept `headers=` as a mapping or header multidictionary. Filter body-related and transport-managed handshake headers from the outgoing copy, including `Content-Length`, `Content-Type` and `Sec-WebSocket-Protocol`. Preserve custom headers and separate cookies. Do not mutate the source or copy a response body or status.

### WEBEVEL-WS-003

**Subprotocols.** Expose the client's offers as `socket.subprotocols` and the negotiated value as `socket.subprotocol` or `None`. With `accept(subprotocols=[...])`, select the first server preference the client offered. Reject if there is no match. Without the argument, select none, as in Starlette. Clients such as Chromium can reject that response if they offered protocols. Never echo an unsupported offer just to satisfy a browser.

### WEBEVEL-WS-004

**Rejection.** Before acceptance, support `await socket.reject(response)` and allow the framework to translate a raised HTTP exception into the same denial. Send the requested HTTP denial where supported. Fall back to 403 without the optional ASGI denial extension, rather than raising Starlette's unsupported-extension error. Never send an HTTP response after acceptance.

### WEBEVEL-WS-005

**Messages.** `await socket.send(value)` sends `str` as text and `bytes` as binary. `await socket.receive()` and `async for message in socket` yield the corresponding Python values. No raw ASGI dictionaries or duplicate typed methods. `send_json()` and `receive_json()` use text messages only; binary formats use the generic methods.

### STARLETTE-WS-001

**Disconnects.** Explicit receives and detected send failures raise `WebSocketDisconnect`. Iteration terminates normally on peer disconnect, retaining `close_code` and `close_reason`. Do not turn unrelated application errors into disconnects.

### STARLETTE-WS-002

**Malformed JSON.** `receive_json()` propagates `json.JSONDecodeError` for malformed text. A controller can recover and read another message. Do not send an HTTP 400 or automatically close the socket.

### WEBEVEL-WS-006

**Closure.** Support explicit `await socket.close(code=..., reason=...)`, `WebSocketException(code, reason)` and named subclasses such as `WSPolicyViolation` and `WSMessageTooLarge`. A requested close is distinct from a peer disconnect. The application adapter owns controller-exit handling, not the socket's message iterator.

### WEBEVEL-WS-007

**Last known state.** Expose booleans rather than Starlette's transport state enums. `is_accepted` remains true after an accepted connection closes. A state check does not guarantee the next operation will succeed.

| State | `is_accepted` | `is_connected` | `is_closed` |
|---|---|---|---|
| Pending | False | False | False |
| Open | True | True | False |
| Rejected | False | False | True |
| Closed after acceptance | True | False | True |

## Acceptance

### WEBEVEL-TEST-001

**Black-box reuse.** Reuse applicable upstream tests of public behavior, excluding internal access and monkeypatching. Preserve expected outcomes where compatible. For changed expectations, link the specific approved requirement and test the new behavior directly. Follow the [testing policy](tests/README.md).

### WEBEVEL-TEST-002

**TG integration.** Migration readiness requires the [TG acceptance gate](TURBOGEARS_CHANGES.md#acceptance-gate). Each compatibility middleware transformation and each changed test expectation needs its own link to an approved incompatibility. No unexplained regression, waived failure or normalization merely to pass a test.
