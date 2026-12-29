# TurboGears migration from WebOb to webevel

Running checklist for the TurboGears migration ticket. Paths below refer to the TG2 repository. These are planned changes, not completed work.

**Goal:** keep ordinary WSGI controllers working unchanged. Keep protocol-specific code in TG's adapters and legacy compatibility in TG's subclasses. Document deliberate changes for applications moving to ASGI.

Each section links to [webevel's requirements](REQUIREMENTS.md). Links identify the library contract; the checklist describes how TG adapts to it.

## Framework integration

[WEBEVEL-CORE-002](REQUIREMENTS.md#webevel-core-002) · [WEBEVEL-REQ-001](REQUIREMENTS.md#webevel-req-001) · [WEBOB-REQ-002](REQUIREMENTS.md#webob-req-002) · [WEBOB-REQ-003](REQUIREMENTS.md#webob-req-003)

- [ ] In `tg/request_local.py`, subclass webevel's `Request` and `Response`. Preserve TG's extension attributes, `response.content`, mutable content type and UTF-8 HTML defaults.
- [ ] Construct requests and emit responses in `TGWSGIApp` and `TGASGIApp`. Keep raw protocol objects out of shared dispatch. Preserve the live `request.environ` mapping on TG's WSGI request only. Do not emulate it on ASGI. Use `request.state` for portable request-local data.
- [ ] Keep WSGI middleware integration and WSGI application delegation in TG. In `tg/controllers/wsgiappcontroller.py`, preserve request copying, mount path adjustment and body rewind through `body_io.file`. Check `tg/controllers/util.py` and the `make_body_seekable` middleware too.
- [ ] Audit WebOb imports beyond the base classes: exception exports, `status_map`, `MultiDict`, `create_accept_header`, `PATH_SAFE`, `environ_from_url` and authentication helpers. Remove WebOb as a direct TG dependency from `pyproject.toml` after replacing those imports.

## Requests and controller arguments

- [ ] Restore implicit first-read buffering in TG's WSGI compatibility subclass. Webevel requires [explicit acquisition even for synchronous sources](REQUIREMENTS.md#webevel-body-001). On ASGI, explicitly acquire data before synchronous access. Leave unrelated bodies unread for streaming.

### Explicit parameter acquisition

WebOb parsed forms implicitly on `params` access. [WEBEVEL-PARAM-001](REQUIREMENTS.md#webevel-param-001) requires explicit acquisition before synchronous access to body-dependent parameters.

- [ ] Call `request.read_params()` before dispatch (await on ASGI). Keep `args_params` and `params.mixed()` in TG. Preserve repeated query/form values in order. Never merge JSON in webevel.
- [ ] When `decode_json_params` is enabled for JSON, call `request.body_io.fill()` (await on ASGI) before reading `json_body` per [WEBEVEL-BODY-001](REQUIREMENTS.md#webevel-body-001). Require an object and let its keys override query parameters. Keep decoding disabled by default. Also account for the `decode_params` decorator when automatic decoding is off.
- [ ] In `tg/request_local.py` and `tg/decorators/decorators.py`, handle `HTTPBadRequest` instead of relying on `UnicodeDecodeError` or `ValueError` for [parameters](REQUIREMENTS.md#webevel-param-002) and [JSON](REQUIREMENTS.md#webevel-param-003). Automatic decoding rejects invalid JSON; the decorator historically ignores invalid JSON. Do not swallow unrelated HTTP errors.
- [ ] Handle HTTP 400 and 413 raised before controller dispatch, not just exceptions from controllers. [Buffered acquisition is limited by default](REQUIREMENTS.md#webevel-limit-001); [direct streaming is not](REQUIREMENTS.md#webevel-limit-002). Document TG request subclass overrides for applications with large uploads.
- [ ] Preserve renderer selection and language ordering using public negotiation APIs instead of `accept_language._parsed`. [Malformed structured headers](REQUIREMENTS.md#webevel-header-002) raise 400 on access. Valid but unsupported media types still use TG's renderer fallback.

## WebSocket handshakes

[Handshake metadata](REQUIREMENTS.md#webevel-ws-001) · [Acceptance](REQUIREMENTS.md#webevel-ws-002) · [Subprotocols](REQUIREMENTS.md#webevel-ws-003) · [Rejection](REQUIREMENTS.md#webevel-ws-004) · [Messages](REQUIREMENTS.md#webevel-ws-005) · [Closure](REQUIREMENTS.md#webevel-ws-006) · [Disconnects](REQUIREMENTS.md#starlette-ws-001)

- [ ] Add `@expose(websocket=True)` in `tg/decorators/decorators.py` for WebSocket-only exposure. Ordinary `@expose()` remains HTTP-only. Stack both decorators to serve both on one action. Track WebSocket exposure on `Decoration` independently of HTTP renderers and `allowed_methods`.
- [ ] Reject mismatched requests before validation or invocation, including custom dispatch. Allowing HTTP `GET` or `CONNECT` never enables WebSocket access. Keep routing policy in TG, not webevel. Test HTTP-only, WebSocket-only and stacked actions.
- [ ] Bypass automatic request-scoped transactions and retries in `tg/appwrappers/transaction_manager.py` for WebSocket controllers. Document explicit, short transactions around application operations. Never hold a transaction open while waiting for messages or replay an entire connection on failure.
- [ ] Keep `tg.request` as the request object during a WebSocket handshake. Expose the pending connection through `request.websocket` (`None` for ordinary HTTP). Route, authenticate and authorize using the handshake path, query parameters, headers, cookies and request state. Do not treat a handshake as an HTTP body submission.
- [ ] Detect WebSocket handshakes via `request.websocket is not None`, not `request.method`. Webevel preserves the reported method or infers `GET` for HTTP/1.1 and `CONNECT` for HTTP/2 or HTTP/3. ASGI defaults to HTTP/1.1 when the handshake version is absent.
- [ ] Leave acceptance to the controller via `await request.websocket.accept()`. Do not accept automatically on dispatch or first message. Keep messaging and closure on the WebSocket object; controllers must not need raw ASGI events or channels.
- [ ] To include TG cookies or custom headers, set them before acceptance and use `await request.websocket.accept(headers=response.headers)`. Pass the original headers without popping entries. Webevel filters body-related and transport-managed headers from the handshake only, preserving separate `Set-Cookie` entries. Pass supported protocols via `accept(subprotocols=...)`, not a header. Check session middleware timing: headers added after acceptance cannot reach the client. Never forward the HTTP response status or body into acceptance.
- [ ] Expose the client's offers through `request.websocket.subprotocols` for manual selection. An explicit list on `accept()` restricts negotiation to those protocols, in server preference order. Reject the handshake if none match. Bare `accept()` selects no subprotocol. Chromium rejects that handshake if the client offered any protocols. Document that clients should omit offers unless the endpoint explicitly negotiates a supported protocol.
- [ ] Before acceptance, route raised HTTP exceptions (including authorization failures) through the same handshake rejection path as `await request.websocket.reject(response)`. Preserve the HTTP response when supported; otherwise reject with 403. Do not send a second response after explicit rejection.
- [ ] Finalize the socket when a WebSocket controller exits. Reject a still-pending handshake. On normal return, close an open socket with 1000 (normal closure). On unexpected failure after acceptance, attempt 1011 (internal error) and propagate the original exception. Never close twice or run HTTP rendering for a completed WebSocket.
- [ ] After acceptance, handle `WebSocketException` and its named subclasses (such as `WSPolicyViolation`) by closing the socket with the supplied code and reason. Support direct `socket.close()` too. Distinguish application-requested closure from `WebSocketDisconnect` raised on peer disconnect. Never render an HTTP error page after acceptance.
- [ ] Use `socket.send()` for `str` (text) and `bytes` (binary). `socket.receive()` and `async for message in socket` yield `str` or `bytes`, not transport events. Use `send_json()` and `receive_json()` for text messages only. Applications that encode JSON as binary must use the generic methods. Malformed JSON text raises `json.JSONDecodeError`, not HTTP 400. A controller can catch it and process the next message without closing the socket.
- [ ] Use `socket.is_accepted`, `socket.is_connected` and `socket.is_closed` for lifecycle checks, not transport state enums. Handle disconnects even after a successful `is_connected` check.
- [ ] Treat peer disconnects as normal connection termination, not controller failures. Explicit receives raise `WebSocketDisconnect`; socket iterators end normally. Keep `close_code` and `close_reason` readable after iteration. Run cleanup in either case without sending another close.

## Responses, streaming and cleanup

[Stream interface](REQUIREMENTS.md#webevel-body-003) · [Replacement](REQUIREMENTS.md#webevel-body-005) · [Producers](REQUIREMENTS.md#webevel-resp-002) · [Upload lifetime](REQUIREMENTS.md#webevel-upload-004) · [Cleanup](REQUIREMENTS.md#webevel-resp-005) · [HTTP policy](REQUIREMENTS.md#webevel-core-003)

- [ ] In `tg/controllers/dispatcher.py`, recognize webevel responses and exceptions. Preserve duplicate cookies when merging headers. Assign returned iterables to `response.body_io.stream` instead of `response.app_iter`. Drop an attached stream before replacing its content.
- [ ] Keep returning generators from controllers. Lazy WSGI streams must be synchronous; lazy ASGI streams must be asynchronous. Materialized byte lists and tuples work on either transport. Document the distinction between the controller and its returned generator.
- [ ] Keep request context, uploaded file views and temporary files alive through response iteration. Release them on completion, early close, cancellation or disconnect. Dropping the request body alone must not invalidate an upload. Caller-provided `materialize(destination)` paths survive cleanup.
- [ ] Keep Server-Sent Events (SSE) as ordinary `text/event-stream` responses. Document generator-based SSE in the streaming cookbook. No dedicated SSE API or disconnect watcher. Preserve WSGI server-driven iterator closure. On ASGI, stop streaming when the server reports a failed send and close the producer on completion, failure or cancellation. Explain that an idle generator needs periodic writes to notice send failures; prompt detection depends on server support.
- [ ] Keep conditional response policy in TG. Preserve `etag_cache()` in `tg/support/responses.py` and static-file handling in `tg/support/statics.py`. Do not rely on automatic conditional responses from webevel.

## Redirects and errors

- [ ] Per [WEBEVEL-REDIRECT-001](REQUIREMENTS.md#webevel-redirect-001), relax the absolute-URL guarantee in `tg/support/responses.py`. Allow relative `Location` headers. Preserve lazy URL conversion in `tg/exceptions.py`. Use explicit destinations instead of `HTTPFound(add_slash=True)`; keep trailing-slash routing in TG's decorators.
- [ ] Update `tests/test_controllers.py` and `tests/test_stack/dispatch/test_url_dispatch.py` to check redirect destinations without requiring absolute headers. Verify relative redirects from nested paths and unchanged external URLs.
- [ ] Expect [plain-text default HTTP errors](REQUIREMENTS.md#webevel-exc-002) regardless of `Accept`. Keep custom error pages and explicit JSON errors, including `abort(..., passthrough='json')`, in TG. Verify that an explicitly supplied error body and headers survive dispatch.
- [ ] Update `tg/exceptions.py` exports and the status lookup in `tg/support/responses.py`. Keep [named exceptions](REQUIREMENTS.md#webevel-exc-001) for 3xx redirects, 304 and standard 4xx/5xx errors. Preserve `redirect()` raising `HTTPFound` by default and `etag_cache()` raising `HTTPNotModified`. Verify that a matching ETag still returns 304 without a body. Do not rely on named 2xx exceptions; use ordinary responses for successful results.
- [ ] Require applications and tests to migrate direct WebOb imports to [webevel's exception hierarchy](REQUIREMENTS.md#webevel-exc-001) and [public API](REQUIREMENTS.md#webevel-core-002). Use `tg.exceptions` for HTTP exceptions and TG's request/response classes for framework objects. Do not add a legacy WebOb response or exception adapter. Update `tests/test_stack/rendering/controllers/root.py` and `tests/test_statics.py`; preserve explicit JSON error bodies.

## Acceptance gate

[WEBEVEL-TEST-002](REQUIREMENTS.md#webevel-test-002) requires the TG WSGI suite for migration readiness. Keep this integration check separate from [webevel's black-box tests](tests/README.md#upstream-black-box-tests).

### WSGI middleware rule

Run the original TG assertions by default. Prefer the actual migration adapter over test-only middleware. If middleware is needed, **each individual transformation must link to the specific approved incompatibility that requires it**. Record the operation, its scope and the linked stable requirement ID here. The ID must identify the approved behavior, not an interview question, failing test or document line number. A failing test is not a requirement. Without an existing requirement, investigate the failure rather than introduce a workaround.

Approved acquisition steps if needed in middleware (not a requirement to add a second adapter):

| Operation on the request TG will dispatch | Scope | Reason |
|---|---|---|
| `request.read_params()` | Before TG reads combined parameters; leave non-form bodies alone | [WEBEVEL-PARAM-001](REQUIREMENTS.md#webevel-param-001) |
| `request.body_io.fill()` | Only where TG explicitly needs the body, e.g. enabled JSON decoding | [WEBEVEL-BODY-001](REQUIREMENTS.md#webevel-body-001) |

Do not parse a throwaway request, buffer every upload or rewrite response headers to keep old assertions passing.

### Changed expectations

| TG test | Old expectation | Replacement | Requirement |
|---|---|---|---|
| `tests/test_controllers.py::test_lurl_as_HTTPFound_location` | Absolute header for a lazy location | Resolve the lazy target and preserve `/lurl` | [WEBEVEL-REDIRECT-001](REQUIREMENTS.md#webevel-redirect-001) |
| `tests/test_controllers.py::test_HTTPFound_without_location` | `add_slash=True` builds an absolute URL | Supply `/here/` explicitly; verify slash handling in TG's decorator tests | [WEBEVEL-REDIRECT-001](REQUIREMENTS.md#webevel-redirect-001) |
| `tests/test_stack/dispatch/test_url_dispatch.py::test_redirect_absolute` | Absolute `Location` for `/` | Resolve against the request URL and verify the site root and followed response | [WEBEVEL-REDIRECT-001](REQUIREMENTS.md#webevel-redirect-001) |

### Verification

- [ ] Record the TG revision, environment and WSGI test results with WebOb before migration. Distinguish pre-existing failures from migration regressions. A failure to collect or run the suite is not a pass.
- [ ] Run the same suite on the TG migration branch against the candidate webevel revision. Keep tests unchanged when the public behavior is unchanged. For each changed expectation, record the affected test, old expectation, replacement assertion and linked requirement ID here. Do not use skips, expected failures or middleware to hide regressions.
- [ ] Require passing tests for the revised contract too. Keep the external redirect test exact.
- [ ] Require no new unexplained failures or lost coverage. Check `tests/test_request_params.py`, `tests/test_configuration.py`, `tests/test_caching.py`, `tests/test_statics.py` and `tests/test_stack/test_authz.py` in particular. Exercise the same shared controller behavior through ASGI where applicable.
- [ ] After migration, run the TG integration suite against proposed webevel releases.

## Open questions

- [ ] Decide whether TG needs legacy `request.body_file` and `response.app_iter` aliases for application code. Do not assume either exists in webevel.
