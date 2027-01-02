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

**Public imports.** Import the main types and WSGI state key from `webevel`. Import all public exceptions and the HTTP status lookup from `webevel.exc`. As in WebOb, `from webevel import exc` also supports qualified names such as `exc.HTTPNotFound`.

```python
from webevel import Request, Response, WebSocket, BodyIO, UploadedFile, MultiDict, REQUEST_STATE
from webevel.exc import HTTPException, HTTPNotFound, status_map
from webevel.exc import BodyNotBufferedError, BodyConsumedError, DisconnectionError
from webevel.exc import WebSocketException, WebSocketDisconnect
```

Request factories honor subclasses without invoking a transport-specific public constructor. Keep application attributes writable on both main objects. Copy request extension attributes shallowly, without sharing derived caches. `MultiDict()` accepts a mapping or ordered pairs. Iteration over `items()` preserves duplicate pairs in insertion order. Indexing a missing key raises `KeyError`; `getall()` returns `[]` for it. Assignment replaces all occurrences, `add()` appends and deletion removes all occurrences. Parameter keys are case-sensitive; header names are not.

### WEBEVEL-CORE-004

**Request state.** `request.state` is a mutable mapping shared with middleware handling the same request. The default `Request` uses the transport's dictionary directly, not a copy:

| Constructor | Backing dictionary |
|---|---|
| `Request.from_wsgi(...)` | `environ[REQUEST_STATE]`, where `from webevel import REQUEST_STATE` provides the key `'webevel.state'` |
| `Request.from_asgi(...)` | `scope['state']` for HTTP and WebSocket requests |
| `Request.blank(...)` | A fresh dictionary for each request |

If the transport key is absent, install a fresh dictionary there. Preserve any supplied dictionary, even an empty one. Middleware and application code see each other's changes through the same mapping. On WSGI, state keys live only in `environ[REQUEST_STATE]`. They are neither imported from nor mirrored to top-level environment keys such as `tg.status_code_redirect`. For example, a WSGI middleware can set `environ[REQUEST_STATE] = {'user': user}` and the application can read `request.state['user']` without access to `environ`.

Subclasses may override `state` with a read-only property returning a mutable mapping. A [request copy](#webevel-req-003) gets an independent shallow copy of the mapping, not a live link to the original.

### WEBEVEL-CORE-003

**Policy stays outside the library.** Routing, authentication, sessions, controller argument binding, rendering, application delegation, static-file serving and transaction boundaries belong to the application or framework. Support HTTP content negotiation and conditional headers without automatically choosing renderers, applying conditional requests or serving byte ranges. WebOb's opt-in `conditional_response` behavior is not part of the contract.

## Request

WebOb exposes a WSGI environment and string URLs. Starlette exposes an ASGI scope and URL objects. Preserve HTTP data without exposing either transport dictionary.

### WEBEVEL-REQ-001

**Construction is synchronous.** `Request.from_wsgi(environ)` and `Request.from_asgi(scope, receive, send)` return a request without reading the body or awaiting a message. Metadata and query parameters are available immediately. Authorization can reject a request before any upload is consumed.

### WEBOB-REQ-001

**Identity and URLs.** Preserve `method`, `scheme`, `http_version`, `server_name`, `server_port`, `remote_addr`, `client_addr`, `host`, `host_port`, `host_url`, `application_url`, `url`, `path_url` and `relative_url()`. For `Host: example.com:8080`, `host` is `example.com:8080`, not just the hostname. Preserve WebOb's string URL and port conventions.

For the same HTTP request, adapters normalize the following values to WebOb types. When provided by the server, `server_name` and `server_port` describe the listener and are independent of the incoming `Host` header.

| WSGI input | ASGI input | Public result |
|---|---|---|
| `SERVER_PROTOCOL='HTTP/1.1'` | `http_version='1.1'` | `http_version == 'HTTP/1.1'` |
| `SERVER_NAME='backend'`, `SERVER_PORT='8000'` | `server=('backend', 8000)` | `server_name == 'backend'`, `server_port == 8000` (integer) |
| `HTTP_HOST='example.com:8080'` | `host: example.com:8080` | `host == 'example.com:8080'`, `host_port == '8080'` (string) |
| `wsgi.url_scheme='https'`, `HTTP_HOST='example.com'` | `scheme='https'`, `host: example.com` | `host_port == '443'`, `host_url == 'https://example.com'` |

Map ASGI versions `2` and `3` to `'HTTP/2'` and `'HTTP/3'`. Convert WSGI's Latin-1 packed path bytes to UTF-8 routing text; ASGI `path` is already decoded. Do not decode percent escapes twice. Quote the mount and remaining path when building URL strings, preserving `/` separators. `application_url` includes the origin and mount, `path_url` adds the remaining path and `url` adds the query. `relative_url(other_url, to_application=False)` resolves against `path_url` or, with `True`, the application root with a trailing slash.

An explicit default port stays in `host` but is omitted from `host_url`. For example, `Host: [::1]:80` over HTTP gives `host == '[::1]:80'`, `host_port == '80'` and `host_url == 'http://[::1]'`.

### WEBEVEL-REQ-007

**Host fallback.** Build URLs from the `Host` header when present. Otherwise use the server name and port as WebOb does. If neither source is available, use `localhost` with the scheme's default port (80 for HTTP or WS, 443 for HTTPS or WSS). This keeps URLs absolute instead of raising as WebOb does or returning a relative URL as Starlette does. Do not insert a synthetic `Host` header.

When the server address is absent, derive `server_name` (string) and `server_port` (integer) from `Host`. Use the scheme's default port if the header omits it. With neither source, use `'localhost'` and the default port. For example, an ASGI request with `Host: example.com:8080` and no `server` yields `server_name == 'example.com'`, `server_port == 8080` and `host_port == '8080'`. A derived address is not evidence of the actual listener. Treat a Unix socket address with no port as unavailable for HTTP authority. Bracket IPv6 literals in URLs, not in `server_name`. A malformed or repeated `Host` remains available as raw header data. Access to Host-derived authority or URLs raises `HTTPBadRequest` instead of falling back. Independently supplied `server_name` and `server_port` remain available.

| Scheme | `Host` | Server address | `host` | `host_port` | `host_url` |
|---|---|---|---|---|---|
| `http` | `example.com` | `backend:8000` | `'example.com'` | `'80'` | `'http://example.com'` |
| `http` | `example.com:8080` | absent | `'example.com:8080'` | `'8080'` | `'http://example.com:8080'` |
| `http` | absent | `backend:8000` | `'backend:8000'` | `'8000'` | `'http://backend:8000'` |
| `http` | absent | absent | `'localhost:80'` | `'80'` | `'http://localhost'` |
| `https` | absent | absent | `'localhost:443'` | `'443'` | `'https://localhost'` |

### WEBEVEL-REQ-002

**Forwarded client address.** `Request.TRUST_PROXY = True` preserves WebOb's `client_addr` behavior by default. Override the class attribute on a request subclass to opt out. On both transports, `remote_addr` is the address supplied by the server (`REMOTE_ADDR` or the host from ASGI `client`), or `None` if unavailable.

- When enabled and `X-Forwarded-For` is present, `client_addr` returns the first comma-separated entry of the first supplied field, stripped of surrounding whitespace. As in WebOb, an empty entry returns `''`. Changes to the header affect subsequent lookups.
- When disabled or the header is absent, `client_addr` returns `remote_addr`. The switch does not undo upstream proxy processing or change `remote_addr`, host, scheme or port.

For example, with server address `10.0.0.5` and `X-Forwarded-For: 192.168.1.1, 10.0.0.4`, `client_addr` is `'192.168.1.1'` by default and `'10.0.0.5'` with `TRUST_PROXY = False`.

**Trust boundary:** Clients can supply arbitrary header values. Do not rely on `client_addr` for access control unless a trusted proxy sanitizes the header. Starlette uses the server-supplied address without interpreting this header itself.

### WEBOB-REQ-002

**Mounts.** Keep `script_name`, `path_info`, `path`, `query_string`, `path_qs`, `url_encoding` and `path_info_pop()`. For `/app/orders?id=3` mounted at `/app`, `path_info` is `/orders`, `path_qs` is `/app/orders?id=3` and the prefix occurs only once. Preserve the distinction between decoded routing paths and quoted URLs. `url_encoding` defaults to `'UTF-8'`. `path_info` is writable. `path_info_pop()` returns the decoded segment and moves it into the mount prefix; with no segment left it returns `None`. For invalid UTF-8 in the WSGI path, allow metadata construction but raise `HTTPBadRequest` when the decoded path is required. TG can still handle the original WSGI path in its adapter.

### WEBEVEL-REQ-006

**Mount aliases.** `request.root_path` and `request.script_name` are writable aliases for the same application mount prefix on both transports. The prefix is `''` for an unmounted application. Assigning either name immediately updates the other and the derived URLs without changing `path_info`.

For `/admin/products/42` mounted at `/admin`, both aliases are `'/admin'` and `path_info` is `'/products/42'`. After `path_info_pop()`, both aliases are `'/admin/products'` and `path_info` is `'/42'`. The full `path` remains `'/admin/products/42'`.

### STARLETTE-REQ-001

**Mount normalization.** On WSGI, use `SCRIPT_NAME` (default `''`) and `PATH_INFO` separately. Never strip the mount from `PATH_INFO`. On ASGI, use `root_path` (default `''`) as the mount. As in Starlette, remove a nonempty mount from the start of the decoded `path` exactly once if the path equals the mount or the next character is `/`. Otherwise use the supplied path unchanged as `path_info`.

For an ASGI mount of `/admin`:

| Incoming `path` | `request.path_info` | `request.path` |
|---|---|---|
| `/admin` | `''` | `/admin` |
| `/admin/users` | `/users` | `/admin/users` |
| `/users` | `/users` | `/admin/users` |
| `/admin/admin/users` | `/admin/users` | `/admin/admin/users` |
| `/administrator` | `/administrator` | `/admin/administrator` |

A matching first segment is treated as the mount even if a proxy already stripped an identical prefix. To represent `/admin` within an application mounted at `/admin`, supply `/admin/admin` as the ASGI path. Normalization never rewrites `raw_path`.

### WEBEVEL-REQ-005

**Original encoded path.** `request.raw_path` is read-only `bytes` excluding the query string, or `None` when the original path is unavailable. `Request.blank()` preserves the encoded path, including the spelling of percent escapes. A mount supplied by `blank(base_url=...)` is part of the constructed path. ASGI preserves `raw_path` as supplied. Standard WSGI `PATH_INFO` is already decoded; do not reconstruct original bytes from it.

For `Request.blank('/files/a%2Fb?download=1')`, `raw_path` is `b'/files/a%2Fb'` and `path_info` is `'/files/a/b'`. WebOb-style URL properties still use the current routing path. Copying a request or moving a segment into `script_name` does not change `raw_path`.

### WEBOB-REQ-003

**Construction and copies.** Support `Request.blank()` and `request.copy()` for in-process requests and middleware. A copy can change its mount path without changing the original and can reread an already buffered body. Calling a WSGI application through `get_response()` is not a shared request operation.

### WEBEVEL-REQ-003

**Shared body on copy.** `request.copy()` is synchronous on both transports. It performs no I/O, even when the body is unread. The copy preserves the request subclass and has independent request metadata and headers. Unlike WebOb, it shares the body source and storage rather than duplicating the bytes.

- `state` is a shallow copy. Adding, replacing or deleting a key on the copy does not change the original mapping. Existing values retain their identity: `clone.state['user'] is request.state['user']` immediately after copying.
- Filling either request makes the whole body available to both. Once buffered, each `body_io.file` has an independent cursor. Reading from one does not advance the other.
- A live source has only one reader. Once either request starts consuming it directly, the [single-use rules](#starlette-body-001) apply to both. Copying a consumed request does not restore its body.
- `body_io.drop()` releases only that request's reference. It must not invalidate another copy or an [upload view](#webevel-upload-004).

### WEBEVEL-REQ-004

**In-process HTTP requests.** `Request.blank(path='/', *, base_url=None, method='GET', headers=None, body=b'', content_type=None)` returns an instance of the receiving class. Accept a path with an optional query string or an absolute HTTP(S) URL. As in WebOb, `base_url` can supply the origin and mount prefix. For example, `/users?active=true` with `base_url='https://example.com/admin'` yields `script_name == '/admin'` and `path_info == '/users'`.

Default to `http://localhost` and WebOb's `HTTP/1.0` for `blank()`. As in WebOb, `base_url` overrides the supplied origin, prepending its mount to the request path; reject a query or fragment in `base_url` with `ValueError`. Accept custom HTTP methods and headers as a mapping or ordered name/value pairs, retaining repeated fields. Explicit `Host` and `Content-Type` headers take precedence over the derived host and `content_type` argument. Supplying bytes does not imply POST. Unlike WebOb, `blank()` has no `POST=`, `environ=` or `scope=` shortcut. Clients encode forms, multipart uploads and JSON before construction. HTTP servers parse request lines and headers. Webevel accepts parsed transport inputs or explicit HTTP components, not serialized HTTP messages. See [test-client support](#webevel-test-003).

Treat `body` as unread synchronous input backed by `io.BytesIO`, not as an already buffered body. Construction computes `Content-Length` from the byte count if absent, but never reads the source. The [WSGI read boundary](#wsgi-http-001), [explicit acquisition](#webevel-body-001), peeking, streaming and buffering limits apply unchanged. Later header edits do not move the original boundary.

For `Request.blank('/upload', method='POST', body=b'abc', ...)`:

| Initial `Content-Length` | Result of `request.body_io.fill()` |
|---|---|
| Omitted or `3` | `request.body == b'abc'` |
| `2` | `request.body == b'ab'` |
| `0` | `request.body == b''` |
| `5` | Raises `DisconnectionError` on premature EOF, not at construction |

With a declared length of `5`, metadata remains usable and `.body` raises `BodyNotBufferedError` before acquisition. Unlike WebOb's `blank()`, webevel treats short input like a real WSGI request.

## Headers

WebOb provides typed headers and mutable mappings. Starlette exposes primarily raw values, with immutable request headers. Use WebOb-style operations on both sides.

### WEBOB-HEADER-001

**Ordered, case-insensitive headers.** Preserve separate values and order where supplied. `add()` appends, `getall()` returns all values in order, indexing returns the last and assignment replaces the field. No parallel `append()` or `getlist()` vocabulary. `response.headerlist` and `response.headers` reflect each other's changes, including replacement and deletion.

### WSGI-HTTP-001

**Transport fidelity.** Treat a combined WSGI header as received. Never infer arbitrary duplicate fields by splitting on commas. Preserve separate outgoing `Set-Cookie` fields. Emit a status string including its reason and an iterable of bytes.

**Request body boundary.** Use the original `CONTENT_LENGTH`, not later header edits. For a known length, read exactly that many bytes on full acquisition and never read past it. Zero means no read. An early EOF raises `DisconnectionError`. If the length is absent or the WSGI variable is empty, read until EOF only when `wsgi.input_terminated` is true. Otherwise treat the body as empty without reading `wsgi.input`. A nonempty original WSGI value must be an unsigned decimal integer, not a comma-separated list. A malformed length is not an absent length: raise `HTTPBadRequest` when the length is needed, before reading input.

### ASGI-HTTP-001

**Transport fidelity.** Preserve available duplicate request headers. Emit lowercase byte header names, byte values and numeric status in `http.response.start`. ASGI has no standard reason-phrase field. Send body messages in order and terminate the response correctly.

**Request body boundary.** Read `http.request` events until `more_body` is false or omitted, including the bytes in that final event. An empty chunk with `more_body=True` is not the end. `Content-Length` does not determine when to stop receiving. A premature `http.disconnect` raises `DisconnectionError`. Both adapters receive transfer-decoded bytes from the server; neither parses HTTP chunk framing. Use a valid original `Content-Length` only for the early buffering limit check. A malformed or conflicting declaration does not frame the source or supply a known length for this check; structured access still raises `HTTPBadRequest`. Apply the [buffering limits](#webevel-limit-002) to actual bytes retained.

### WEBEVEL-HEADER-001

**Mutable inputs.** Mutating request headers invalidates affected derived values, including parsed cookies, negotiation results and form data. Reinterpret retained bytes rather than returning stale data. Editing `Content-Length` must not change the transport's original read boundary. After a media type change, use the new form classification. If parsing is required, use buffered bytes or raise the normal unbuffered/consumed error. Never read a live source implicitly. Previously returned upload views remain valid until cleanup.

### WEBEVEL-HEADER-002

**Lazy validation.** Raw header strings remain accessible. Parse structured headers on first structured access. Invalid syntax raises `HTTPBadRequest` (400), not a silent fallback. A missing `Accept` means no preference; an unsupported but valid media type is not malformed. `Accept: text/html;q=banana` is invalid; `Accept: image/png` can yield no matches without producing an automatic 406. WebOb is more tolerant of malformed preferences.

Use [RFC 9110 field syntax](https://www.rfc-editor.org/rfc/rfc9110#section-5). Combine list-based fields in arrival order for parsing, not storage. Join repeated request Cookie lines with `; ` for cookie parsing. Reject ambiguous singleton values such as repeated Host or conflicting lengths on structured access. On structured length access, allow identical decimal lengths (including comma-folded copies) as one value; this does not change original WSGI framing. Reject invalid output names, CR, LF and NUL in output fields, or CR or LF in a reason phrase with `ValueError` before starting the response. A reason may be rejected earlier, when assigning the status. Apply this to direct header-list edits too. A server delivers parsed HTTP messages, not untrusted raw HTTP framing to be repaired.

### WEBOB-HEADER-002

**Negotiation.** Provide `accept`, `accept_language` and `accept_encoding`, preserving quality weights, exclusions, wildcards, ordering and public matching operations such as `acceptable_offers()`, `best_match()` and `quality()` where applicable. Access `Accept-Charset` through raw headers only.

**Language preferences.** Per [RFC 9110 §12.4.2](https://www.rfc-editor.org/rfc/rfc9110#section-12.4.2), an omitted weight means `q=1` and `q=0` means unacceptable. `list(request.accept_language)` yields only positive-weight language ranges, highest weight first, preserving header order for ties as WebOb does. A missing header yields an empty preference list, not a rejection of all offers. `it, fr;q=0.5, en;q=0` yields `['it', 'fr']`. The framework chooses any fallback separately; webevel does not append one or issue an automatic 406.

### WEBEVEL-HEADER-003

**Explicit exclusions and wildcards.** For `accept`, `accept_encoding` and `accept_language`, retain zero weights when matching. A less specific wildcard cannot override an explicit `q=0`. For each example, `quality(offer)` and `best_match([offer])` return `None`, and the listed filtering operation returns `[]` for `[offer]`.

| Header | Excluded offer | Filtering operation |
|---|---|---|
| `Accept: text/html;q=0, */*;q=0.5` | `text/html` | `acceptable_offers()` |
| `Accept-Encoding: gzip;q=0, *;q=0.5` | `gzip` | `acceptable_offers()` |
| `Accept-Language: en;q=0, *;q=0.3` | `en` | `basic_filtering()` |

WebOb 1.8.11 respects these exclusions in the filtering operations but incorrectly selects the wildcard in `best_match()` and `quality()`. Apply the exclusion consistently before any application fallback.

### WEBEVEL-HEADER-004

**Offer order breaks ties.** For `accept` and `accept_encoding`, `acceptable_offers(offers)` returns `(offer, quality)` pairs in descending effective quality, preserving the server's input order for equal weights. `best_match(offers, default_match=None)` returns the first offer from that result or `default_match` if empty. Specificity determines which weight applies to a given offer; it does not break ties between offers.

For `Accept: text/*, application/json` and offers `['text/html', 'application/json']`, both weights are `1.0`. Return HTML first and select `'text/html'`. WebOb's `acceptable_offers()` agrees, but its `best_match()` selects JSON. For `Accept: text/html;q=0.1, */*;q=0.8`, select JSON instead: the explicit HTML weight overrides the wildcard for that offer.

**Matching API.** Accept an iterable of string offers. Reject WebOb's legacy `(offer, server_weight)` inputs to `best_match` with `TypeError`. TG already supplies ordered strings. Apply [HTTP negotiation rules](https://www.rfc-editor.org/rfc/rfc9110#section-12.5); Starlette exposes the raw fields but no corresponding general matcher.

| Property | Filtering operation | How to determine an offer's weight |
|---|---|---|
| `accept` | `acceptable_offers(offers)` | Most specific matching media range: matching parameters, exact type, type wildcard, then `*/*`. Ignore case in type, subtype and parameter names. |
| `accept_encoding` | `acceptable_offers(offers)` | Exact coding, then `*`, case-insensitive. Without either, `identity` is acceptable at 1. An empty field allows only `identity`. |
| `accept_language` | `basic_filtering(language_tags)` | [Basic filtering](https://www.rfc-editor.org/rfc/rfc4647#section-3.3.1): case-insensitive exact or hyphen-delimited prefix, longest matching range first, then `*`. Return `(tag, quality)` pairs, highest weight first, breaking ties by range order then input order. |

All three support `quality(offer)` (positive float or `None`), `best_match(offers, default_match=None)` (first filtered offer or the default) and iteration over positive preferences in descending quality with stable ties. When the header is absent, all offers have weight 1. An explicitly empty media or language list matches nothing. For duplicate ranges of equal specificity, use the first matching entry. No automatic application fallback. For language lookup support WebOb's `lookup(language_tags=None, default_range=None, default_tag=None, default=None)` with [RFC 4647 lookup](https://www.rfc-editor.org/rfc/rfc4647#section-3.4) and WebOb's default argument rules. Do not require private parser fields.

### WEBOB-HEADER-003

**Common HTTP properties.** Support media type without parameters, charset, content length, authorization, user agent, referer, `is_xhr`, dates, cache control, conditional headers, ranges, content disposition, `location`, `etag` and `md5_etag()`. Typed changes must update the corresponding header, including quoting entity tags. Keep these operations independent of automatic HTTP policy.

The compatibility surface below uses WebOb 1.8.11's public value types and conversion rules, not its classes at runtime. Unless noted, support reading, setting and deleting (removing the field). For example, assigning a naive HTTP date treats it as UTC. Invalid structured request fields follow [lazy validation](#webevel-header-002), not WebOb's permissive defaults.

| Object | Property | Result and absent behavior |
|---|---|---|
| Both | `content_type`, `charset`, `content_length` | Media type string without parameters (`''` on request, `None` on response when absent); charset string (request default UTF-8, response `None` if unspecified); integer octet count or `None`. Request charset need not support deletion. |
| Both | `date`, `cache_control` | UTC-aware datetime or `None`; live directive mapping with WebOb attribute access, initially empty. Changing `max_age` updates `max-age`. |
| Request | `authorization`, `user_agent`, `referer`, `is_xhr` | `(authtype, params)` with named fields, or `None`; two strings or `None`; read-only boolean for `X-Requested-With: XMLHttpRequest`. |
| Request | `if_modified_since`, `if_unmodified_since`, `if_match`, `if_none_match`, `if_range` | Dates or `None`; tag membership tests (absent If-Match matches all, absent If-None-Match none); date or tag validator with WebOb matching semantics. |
| Request | `range` | Single byte range, exclusive `end` (`bytes=1-3` gives `start=1, end=4`), `range_for_length(n)` and `content_range(n)`. Absent, unsupported units or valid multiple ranges give `None`, with raw values preserved. |
| Response | `location`, `content_disposition`, `accept_ranges`, `etag`, `last_modified`, `expires`, `content_range` | Strings or `None`, unquoted tag or `None`, UTC dates or `None`, and byte range with `start`, exclusive `stop` and `length` or `None`. Assigning `(0,5,12)` emits `bytes 0-4/12`. |

`response.md5_etag(body=None, set_content_md5=False)` uses the supplied bytes or complete buffered body. It sets the WebOb base64 tag without padding, optionally also `Content-MD5`. Without supplied bytes it must not consume a live stream: use the same errors as `.body`.

### WEBEVEL-HEADER-005

**Oversized suffix ranges.** For a nonempty representation, a suffix longer than the representation selects all its bytes, per [RFC 9110 §14.1.2](https://www.rfc-editor.org/rfc/rfc9110#section-14.1.2). For `Range: bytes=-100` and length 50, `range_for_length(50)` returns `(0, 50)`, not WebOb's `None`. A zero-length suffix or a first position at or beyond the length is unsatisfiable and returns `None`. This calculation does not change response status.

### WEBOB-HEADER-004

**Cookies.** Parse request cookies, including quoted values. Preserve response `set_cookie()` and `delete_cookie()` behavior, including path, domain, expiration, `max_age`, `secure`, `httponly` and `samesite`. Setting multiple cookies must survive header merging and both emission paths.

Support `set_cookie(name, value='', max_age=None, path='/', domain=None, secure=False, httponly=False, comment=None, expires=None, overwrite=False, samesite=None)` and `delete_cookie(name, path='/', domain=None)`. Append by default, preserving same-name cookies with different paths. Deletion emits an expired cookie scoped to the requested path and domain. Absent request cookies give an empty mapping.

## Body I/O

WebOb implicitly buffers on first access. Starlette offers asynchronous body methods. Webevel separates acquisition from ordinary Python values on **both** transports.

### WEBEVEL-BODY-001

**Explicit acquisition.** `request.body_io` and `response.body_io` expose `BodyIO`. Call `fill()` on a synchronous source or `await fill()` on an asynchronous one. Filling is idempotent. `body` returns complete `bytes`, never a prefix, proxy or awaitable. `text` and `json_body` interpret the complete body synchronously. Already materialized response content needs no fill. All incoming HTTP sources start unread, including `blank()` and a known zero-length input. For WSGI and `blank()` a zero boundary makes `fill()` succeed with empty bytes without reading. ASGI still requires its final event, even with a zero length. Access before full buffering raises `BodyNotBufferedError` even on WSGI.

### WEBEVEL-BODY-002

**Source determines execution.** `is_async` indicates whether to await body operations, independent of the eventual response transport. Expose read-only `is_buffered`, `is_streaming` and `is_consumed` booleans. A response can be constructed before a transport is selected. Do not infer awaitability from the caller or a running event loop.

| State | `is_buffered` | `is_streaming` | `is_consumed` |
|---|---|---|---|
| Live source attached, including after peek or while filling | False | True | False |
| Materialized or successfully filled, including empty | True | False | False |
| Destructive read started, exhausted, irrecoverably failed or dropped | False | False | True |

The first nonzero destructive read reserves the source for that reader. The active reader may finish; new readers cannot start. `is_async` stays fixed for that source, even after filling, so repeated operations have the same calling convention. Incoming ASGI requests use awaitable `fill`, `peek`, `drop`, `read_params` and `close`; WSGI and `blank()` use synchronous operations. Responses follow their producer; materialized assignments are synchronous. `fill()`, `drop()`, `close()` and `read_params()` return `None` on success.

### WEBEVEL-BODY-003

**Incremental access.** `body_io.file` supports synchronous file operations on incoming WSGI data and on buffered requests. ASGI requires buffering before synchronous file access. `body_io.stream` supports asynchronous incoming chunks and buffered replay. Use these interfaces, not `request.body_file`, `response.app_iter` or a second `body_stream` property. Response producers are assigned to `response.body_io.stream`.

Use `for chunk in io.stream` for synchronous sources and `async for chunk in io.stream` for asynchronous ones. Each buffered iteration starts at zero independently of the read-only, seekable `io.file` cursor. A live WSGI input file supports forward reads only. A live ASGI input or lazy response must be filled before `file` access, otherwise raise `BodyNotBufferedError`. A partial live file read binds that cursor to the original reader; it may keep reading. Neither a copy nor a stream can start a second read. Wrong iteration mode raises `TypeError`.

### WEBEVEL-BODY-004

**Non-destructive peek.** `peek(n)` returns the first `n` bytes, or fewer at end of input. Retain all bytes fetched, including excess from a large source chunk. Peeking 30 then 50 bytes returns overlapping prefixes. Neither call advances the logical stream for any subsequent reader, fill or emission. Peeking never commits a live source to buffered state, even on short EOF. `peek(0)` reads nothing and returns `b''`; negative sizes raise `ValueError`. A buffered peek ignores the file cursor without moving it. Peeking after destructive consumption raises `BodyConsumedError`.

### STARLETTE-BODY-001

**Replay rules.** A filled body can be streamed repeatedly. Direct consumption of a live stream is single-use, even if iteration stops after one chunk. Do not reconstruct a complete body from the remainder. A subsequent fill, second independent stream or complete body access raises `BodyConsumedError`. Reading an already buffered file does not destroy the stored body.

### WEBEVEL-BODY-007

**Early stop.** Unlike Starlette 1.11.2, which can still return the unread tail after a non-final ASGI chunk, apply the [single-use rule](#starlette-body-001) from the first destructive read, not only after EOF. Apply it to all copies.

### WEBEVEL-BODY-005

**Explicit disposal.** `body_io.drop()` discards content and releases its resources without closing the connection. Drop an attached response stream before replacing it, even if iteration never started. Await asynchronous disposal. Ordinary materialized response values can replace each other directly. A premature replacement raises `RuntimeError` without changing the source. Lists and tuples are materialized, not attached lazy producers. A successful fill detaches and closes the producer. Dropping is idempotent and leaves a consumed body until a new response value is assigned; do not silently substitute empty bytes. Discard body-derived caches on drop without invalidating outstanding upload views.

### WEBEVEL-BODY-006

**Spooling.** Use memory first and spill to a temporary file. Await ASGI network input. Offload the threshold-crossing write and subsequent blocking disk operations during asynchronous acquisition through the standard library's shared executor. No worker is needed for memory-only writes. Preserve order and bounded pending writes. Do not close storage under an outstanding write. Reading `.body` can still load the entire buffered file into memory. For reproducible rollover checks use a 1 MiB memory threshold (spill above, not at, 1,048,576 bytes). This is an internal storage choice, not a second public size limit. On failure or cancellation release incomplete storage, preserve the original error and never publish partial data.

## Parameters

### WEBOB-PARAM-001

**Multidictionaries.** Preserve repeated values and order in `GET`, `POST` and `params`. For `?a=1&a=2`, indexing returns `'2'` and `getall('a')` returns `['1', '2']`. `mixed()` returns scalars for single values and lists for repeated ones. Starlette exposes separate query and form collections instead.

For `params[key]` and `params.get(key)`, use the last query value if the key occurs in `GET`, even if that value is empty. Otherwise use the last form value. `params.getall(key)` and `params.mixed()` collect all query values before all form values. Scalar lookup therefore need not return the last value of the combined list.

For `?x=q1&x=q2` with form body `x=p1&x=p2`, `GET['x']` and `params['x']` return `'q2'`, `POST['x']` returns `'p2'`, and both `params.getall('x')` and `params.mixed()['x']` return `['q1', 'q2', 'p1', 'p2']`.

### WEBEVEL-PARAM-004

**Parameter mutation.** `GET` is mutable as in WebOb. Assignment replaces all values for a key, `add()` appends a value and deletion removes the key. Each change updates `query_string`, `path_qs`, `url` and the combined `params` view. Deleting a query key exposes the corresponding form value, if any.

`POST` and `params` are read-only mappings. Unlike WebOb, webevel does not allow edits to parsed form fields. Starlette also makes form fields read-only, but makes query parameters immutable too. Item assignment and deletion on either read-only mapping raise `TypeError`. The restriction applies to the mappings, not to reading or seeking an uploaded file. `mixed()` returns a separate mutable dictionary; editing it or its lists, or a list returned by `getall()`, does not change request parameters.

### WEBEVEL-PARAM-001

**Explicit acquisition, synchronous interpretation.** `request.body_io.fill()` (await on ASGI) acquires the complete body without parsing it. After filling, `POST` and `params` parse form data synchronously on first access, just as `json_body` parses JSON. No subsequent `read_params()` call is required. Invalid form data and multipart parsing limits are checked when the form is parsed, not by `fill()`.

`request.read_params()` (await on ASGI) is the form-specific convenience: acquire and parse a form, reusing any buffered bytes or already parsed fields. Repeated calls do not reread the incoming stream. Unlike WebOb, property access alone must not initiate network reads. Unlike Starlette, a buffered form requires no additional awaited parser call.

`request.GET` always exposes the query without reading the body. Preserve WebOb's method and media-type rules. Unlike Starlette, exclude GET and HEAD even when the content type identifies a form.

| HTTP method | `Content-Type` | `read_params()` behavior |
|---|---|---|
| GET or HEAD | Any or absent | Leave the body untouched |
| Any except GET and HEAD | `application/x-www-form-urlencoded` or `multipart/form-data` | Acquire and parse the form |
| POST | Absent | Acquire and parse as URL-encoded form data |
| Any other combination | Including JSON or binary data | Leave the body untouched |

For an unread form body, accessing either `POST` or `params` raises `BodyNotBufferedError` without consuming input. Even `params['page']` raises when `page` is in the query: use `GET['page']` for query-only access. After destructive consumption, the [single-use rules](#starlette-body-001) apply instead.

When form parsing does not apply, `POST` is empty and `params` contains only query values. The body remains available through `body_io` regardless of method. No implicit JSON merge or framework-specific `args_params`.

### WEBEVEL-PARAM-002

**Invalid input.** Reject invalid parameter character encoding and malformed form data with `HTTPBadRequest` (400). Do not silently substitute replacement characters or leak a `UnicodeDecodeError` to the application.

Decode query parameters, URL-encoded form fields and multipart text fields strictly as UTF-8. A missing charset defaults to UTF-8. Reject a non-UTF-8 charset declared for a form or a multipart text field with `HTTPBadRequest` when parsing the form. Never fall back to Latin-1. The body's charset does not affect the query string. Uploaded files remain arbitrary bytes. This rule does not override the declared charset for `request.text` or response text.

Apply the same percent-decoding rules to query strings and URL-encoded forms, for both names and values. Decode only complete `%HH` escapes with two hexadecimal digits. Preserve `100%`, `%ZZ` and `%2` literally. WebOb's query parser alone treats `%2` as a byte; use the literal behavior of WebOb forms and Starlette instead. `%FF=x` and `x=%FF` both raise HTTP 400 because `%FF` is invalid UTF-8.

Keep blank names and values. For `name=caf%C3%A9+au+lait&flag&empty=&=x`, the decoded pairs are `('name', 'café au lait')`, `('flag', '')`, `('empty', '')` and `('', 'x')`. These are the semantics of `urllib.parse.parse_qsl` with `keep_blank_values=True` and `errors='strict'`.

### WEBEVEL-PARAM-003

**JSON is explicit.** Once buffered, `request.json_body` attempts decoding regardless of media type, as in WebOb and Starlette. Use Python's default `json.loads()` behavior. Accept scalars, arrays and objects, including `null` as `None` and the numeric extensions `NaN`, `Infinity` and `-Infinity`. Unlike both references, decoding failures, including an empty HTTP body, invalid encoding or invalid syntax such as `[1,]`, raise `HTTPBadRequest` (400). Do not add a separate `is_json` property. WebSocket JSON has a different [error contract](#starlette-ws-002).

## Uploads

WebOb keeps a seekable request and separate file storage. Starlette normally consumes the original stream when parsing forms. Webevel retains one replayable multipart body without duplicating every upload.

### WEBEVEL-UPLOAD-001

**Multipart grammar.** Use the declared boundary, including quoted boundaries, with [RFC 2046 §5.1.1](https://www.rfc-editor.org/rfc/rfc2046#section-5.1.1) CRLF framing. An LF-only envelope is malformed, even though WebOb accepts it. Preserve any LF bytes inside the part payload. Require a terminating delimiter and `Content-Disposition: form-data` with a `name` on every part. A missing boundary, malformed part headers, missing disposition/name or truncated envelope raises `HTTPBadRequest` during parsing. A transport interruption before the HTTP body completes is a disconnect instead. Preserve repeated and empty fields. Presence of `filename`, including `filename=""`, selects a file; otherwise the part is a text field. A boundary-like substring inside content is not a delimiter.

**Shared storage.** Multipart acquisition makes the original request body available. Each file field is an `UploadedFile` backed by its own bounded view of the shared content. Independent reads and seeks cannot change another view's logical position or expose other parts. Do not require a separate disk file per upload.

### WEBEVEL-UPLOAD-002

**File interface.** Expose `filename`, `type`, `headers`, `size`, `file` and `value`. `filename` is client metadata, not a local path. `value` materializes the complete file as bytes. Support `file.read()`, `seek()` and `tell()` on the file view, plus `upload.stream` and non-destructive `upload.peek(n)` directly. Share appropriate body I/O semantics without exposing a second `body_io` namespace on uploads. As the upload is already buffered, all upload operations are synchronous. `stream` is a replayable iterable of bytes. `headers` supports case-insensitive ordered lookup, `type` defaults to `application/octet-stream`, `size` excludes multipart framing. The read-only file's offsets are relative to the part. Reads stop at its end and negative absolute offsets raise `ValueError`. `value`, peek, streaming and materialization never disturb the file cursor.

### WEBEVEL-UPLOAD-003

**Materialization.** `upload.materialize()` returns a managed temporary path. `upload.materialize(destination)` writes the file to the caller's destination and returns that path. Do not add a separate `save()` method or change the submitted filename. Ordinary file-like consumers need no materialization. Accept a string or path-like file destination, return a `pathlib.Path` and write the complete file from offset zero. Each managed call creates a new file. Use exclusive creation for explicit paths (`FileExistsError` on collision); remove incomplete files created by the failed operation only.

### WEBEVEL-UPLOAD-004

**Ownership.** Dropping the request body must not invalidate live upload views. Keep uploads usable through response streaming. At request cleanup, release views, backing storage and managed temporary paths, including after failure, early termination or cancellation. Never remove a caller-owned destination.

The request creator calls `request.close()` on WSGI or `await request.close()` on ASGI in `finally`, after the last response chunk or on an earlier failure. Like Starlette, provide explicit cleanup, not garbage-collection timing. WSGI must wrap iteration and forward `close()` even before the first pull. Closing a copy releases only that copy's views and references. It does not reset a source reserved by that copy's destructive read or let another request acquire the tail. Finalizing the original request ends its lifetime and closes any remaining copies, views and managed files, including those retained after drop. Closing again is harmless. Neither close nor drop closes a server-owned input connection.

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

**Enforcement.** Raise `HTTPRequestEntityTooLarge` (413) for exceeded limits. Check a known excessive length when buffering is selected, not during construction. Count actual bytes incrementally even without a length header. Bound bytes retained for peeking. Direct incoming file reads and streaming bypass the buffering cap. The spool threshold controls storage, not admission. All limits are inclusive. Count text-field bytes before decoding; file content counts toward the body limit, not the text-field limit. Check a known length before `fill()` or form acquisition, not before a small peek. A peek may retain up to the cap, counting excess from a whole ASGI event. Reject a requested prefix over the cap before reading a live input. Rejection before reading leaves direct streaming possible. If a consumed chunk crosses the cap, release partial storage, mark the source consumed and raise 413. Parsing failure never publishes a partial form.

## Response

### WEBOB-RESP-001

**Status.** Default to `200 OK`. Keep the integer `status_int` and `status_code` synchronized with the `status` string on construction and mutation. Accept numeric codes, numeric strings and full status strings. Preserve explicit reason phrases and support nonstandard valid codes. Reject malformed status values. Use WebOb 1.8.11's reason phrases, including `299 Success`, `499 Unknown Client Error` and `599 Unknown Server Error`. Accept codes 100–599; reject out-of-range values and malformed status strings with `ValueError`. A `status_code=` constructor argument is equivalent to `status=`; reject both together with `TypeError`.

### WEBEVEL-RESP-001

**Representation.** Default to WebOb's `text/html; charset=UTF-8`, unlike Starlette's untyped base response. Support `body`, `text`, `json_body`, `content_type` and `charset` on construction or mutation. Encode text with the response charset. JSON construction and assignment select `application/json` unless the caller explicitly chose another type. WebOb's setter leaves even its default HTML type unchanged.

Use the standard `json.dumps(value)` defaults for JSON construction and assignment. Like WebOb and unlike Starlette's `JSONResponse`, allow `NaN`, `Infinity` and `-Infinity`. These extensions are not valid for strict JSON consumers. Framework-specific serialization remains outside webevel.

`Response()` starts with empty bytes. Accept one representation: positional or keyword `body` (`str`, `bytes`, `bytearray`, `memoryview`), `text` (`str`) or `json_body` (including explicit `None` for JSON `null`). Conflicting inputs or wrong types raise `TypeError`. Body assignments replace the previous representation; text follows the current charset (UTF-8 by default). Encode JSON as UTF-8. Use the same behavior on an exception response.

Accept a `headers` mapping or ordered pairs, or a `headerlist` of pairs, not both. Merge initial fields with generated defaults, unlike WebOb's wholesale `headers=` replacement. An explicit `Content-Type` in the supplied fields wins over `content_type`, which wins over the inferred type. Explicit `charset` overrides its parameter. Append `charset=UTF-8` to text types without a charset, including `text/plain`, not to JSON. `content_type=None` suppresses the default. Subsequent replacement of either header view replaces all fields; do not silently restore removed media types. Any explicitly chosen media type survives `json_body` assignment.

### WEBEVEL-RESP-002

**Streaming sources.** Use a synchronous producer for WSGI and an asynchronous producer for ASGI. Unlike Starlette, never silently move a synchronous generator onto a worker thread. Materialized lists and tuples of byte chunks work on both. Accept `str`, `bytes`, `bytearray` and `memoryview` chunks; encode strings using the response charset. Emit bytes only. Materialize lists and tuples on assignment, including mixed supported chunk types. Reject the wrong producer kind with `TypeError` before starting a response. A producer rejected for its kind stays attached for the caller to drop using its own calling convention. This check also applies to responses whose payload would be suppressed. An invalid lazy chunk raises `TypeError` when encountered; stop without sending a second start or successful final event. A successful explicit fill turns a lazy body into materialized bytes usable on either transport.

### WEBEVEL-RESP-003

**Length.** Compute `Content-Length` from encoded bytes whenever possible without consuming a lazy stream, including materialized chunk collections and filled bodies. Leave unknown lengths unset unless explicitly supplied. Replacing the content invalidates its old length. Do not send a body for `HEAD`, 1xx, 204 or 304. Observe HTTP restrictions on length headers even for empty bodies.

At emission apply this table in row order. Never iterate a suppressed lazy source; still close it. Do not synthesize range or conditional responses. A standalone 1xx response does not imply support for an interim-response sequence or tunneling.

| Status or method | Payload | Wire `Content-Length` |
|---|---|---|
| 1xx, 204 or successful CONNECT | None | Omit |
| 205 | None | `0` |
| 304 | None | Omit; an empty payload cannot establish the selected representation length |
| HEAD on other statuses | None | Actual encoded length for known bodies, replacing stale values; otherwise use explicit length if provided or omit |
| Other responses | Encoded content | Actual encoded length for known bodies, replacing stale values; otherwise use explicit length if provided |

For suppressed ASGI responses still terminate with an empty `http.response.body` event. Do not consume a stream to verify an application-supplied length. The server enforces the transmitted length.

### WEBEVEL-RESP-004

**Emission.** WSGI calls `response(environ, start_response)`; ASGI awaits `response.asgi(scope, receive, send)`. Send the same logical status, headers and body where both transports can express them. Stream incrementally without requiring prior materialization. Follow [WSGI](#wsgi-http-001) and [ASGI](#asgi-http-001) wire rules rather than comparing unlike protocol fields.

### WEBEVEL-RESP-005

**Disconnection and cleanup.** Report premature request body termination as `DisconnectionError`. Preserve iterator closure when the WSGI server finishes or closes early. The ASGI emitter stops on failed sends and closes its producer on completion, failure or cancellation. No separate disconnect watcher or public HTTP polling API. Server-Sent Events use ordinary `text/event-stream` responses, with no automatic heartbeat. An idle producer cannot rely on prompt failure detection. Once a compatible producer is taken for emission, forward `close()` or await `aclose()` when provided, once even if the source never started. Propagate send errors (including `OSError`), producer errors and cancellation after cleanup. If cleanup also fails, preserve the original exception; a cleanup error alone propagates. Do not translate outgoing HTTP failures into incoming `DisconnectionError`.

## Exceptions

### WEBEVEL-EXC-001

**HTTP exceptions are responses.** `HTTPException` supports `raise` and `return`, unlike Starlette's handler-only exceptions. Provide WebOb-style named 3xx, 4xx and 5xx subclasses, `status_map` and generic status construction for custom codes. Include `HTTPNotModified`. No named 2xx exceptions. Use ordinary successful responses instead. Do not require WebOb to be installed.

Expose the following `webevel.exc.status_map` keys and corresponding class names (prepend `HTTP` to each suffix). Match WebOb 1.8.11 for the listed names. Use `HTTPException(status_code=..., detail=...)` for unlisted valid codes; no implicit named class for them.

| Codes | Class suffixes in code order |
|---|---|
| 300, 301, 302, 303, 304, 305, 307, 308 | MultipleChoices, MovedPermanently, Found, SeeOther, NotModified, UseProxy, TemporaryRedirect, PermanentRedirect |
| 400–409 | BadRequest, Unauthorized, PaymentRequired, Forbidden, NotFound, MethodNotAllowed, NotAcceptable, ProxyAuthenticationRequired, RequestTimeout, Conflict |
| 410–417 | Gone, LengthRequired, PreconditionFailed, RequestEntityTooLarge, RequestURITooLong, UnsupportedMediaType, RequestRangeNotSatisfiable, ExpectationFailed |
| 422, 423, 424, 428, 429, 431, 451 | UnprocessableEntity, Locked, FailedDependency, PreconditionRequired, TooManyRequests, RequestHeaderFieldsTooLarge, UnavailableForLegalReasons |
| 500–505, 507, 511 | InternalServerError, NotImplemented, BadGateway, ServiceUnavailable, GatewayTimeout, VersionNotSupported, InsufficientStorage, NetworkAuthenticationRequired |

Named classes supply the status. Accept `detail`, `headers`, `comment` and explicit response representation keywords. `comment` is diagnostic metadata only, never included in the automatic response. Preserve `.detail` and `.comment`. As in WebOb, `str(error)` returns nonempty detail when supplied. Otherwise use the named exception's WebOb explanation or, for a generic exception, the status string. This is separate from the wire body. The generic exception is also catchable as the base of every named HTTP exception.

### WEBEVEL-EXC-002

**Error representation.** Default to plain text with status and detail, independent of `Accept`, like Starlette rather than WebOb's automatic format negotiation. Preserve custom headers and explicit bodies, including JSON. Body suppression rules still apply. The framework chooses custom error pages or negotiation. For the default use `text/plain; charset=UTF-8` and the status line alone, followed by `\n` and the detail only if nonempty, with no trailing newline. For example, `HTTPNotFound(detail='gone')` gives `b'404 Not Found\ngone'`. An explicit body, including `b''`, or explicit JSON replaces this template. `HTTPNotModified()` defaults to empty bytes. Even an explicit representation is suppressed on the wire for status 304.

### WEBEVEL-REDIRECT-001

**Explicit targets.** The named redirect constructors listed below require an explicit destination. Preserve relative `Location` references rather than making them absolute at emission. Starlette also supports relative redirects; WebOb resolves them against the request. No `add_slash=True` or automatic URL rewriting. A 304 is not a redirect to a new location. For named redirect exceptions (301, 302, 303, 305, 307, 308), accept the destination as the first positional argument or `location=`. A missing or empty target raises `ValueError`. This constructor rule does not apply to `HTTPMultipleChoices`, generic `HTTPException` or a plain `Response(status=302)` whose location may be assigned later.

## WebSocket

WebOb has no native counterpart. Starlette separates WebSocket and HTTP objects. Webevel keeps request metadata on the handshake `Request` and exposes a separate `WebSocket` capability, never raw transport events.

### WEBEVEL-WS-001

**Handshake.** `request.websocket` is `None` on ordinary HTTP, including WSGI. On a WebSocket handshake expose the pending socket, path, headers, cookies, query parameters, addresses and request state. No ordinary HTTP body acquisition. Preserve an available method; otherwise infer `GET` for HTTP/1.1 and `CONNECT` for HTTP/2 or HTTP/3. ASGI defaults an absent handshake version to HTTP/1.1. Do not infer the presence of a WebSocket from the method. Use `ws` or `wss` for handshake URLs (default ports 80 or 443). `POST` is empty and `params` contains query values only. `read_params()` does not read an event; HTTP body access raises `RuntimeError`. Constructing or inspecting the request never calls `receive`. The first accept or denial consumes `websocket.connect` exactly once; an earlier peer disconnect raises `WebSocketDisconnect` and leaves the socket closed without acceptance.

### WEBEVEL-WS-002

**Explicit acceptance.** Require `await socket.accept()` before messaging. Accept `headers=` as a mapping or header multidictionary. Filter body-related and transport-managed handshake headers from the outgoing copy, including `Content-Length`, `Content-Type` and `Sec-WebSocket-Protocol`. Preserve custom headers and separate cookies. Do not mutate the source or copy a response body or status. Filter case-insensitively: `Content-*`, `Sec-WebSocket-*`, `Connection` and fields named by its tokens, `Upgrade`, `Transfer-Encoding`, `Keep-Alive`, `Proxy-Connection`, `TE` and `Trailer`. Send remaining pairs with lowercase byte names on ASGI 2.1 or later. Omit the headers key on older versions (unspecified ASGI HTTP/WebSocket spec means 2.0).

### WEBEVEL-WS-003

**Subprotocols.** Expose the client's offers as `socket.subprotocols` and the negotiated value as `socket.subprotocol` or `None`. With `accept(subprotocols=[...])`, select the first server preference the client offered. Reject if there is no match, including an explicit empty list. Use the same 403 denial as `reject(HTTPForbidden())`; return `None` with `is_closed` true. Successful acceptance also returns `None`; `is_connected` distinguishes success. Match names case-sensitively and preserve the order of offers. Without the argument, select none, as in Starlette. Clients such as Chromium can reject that response if they offered protocols. Never echo an unsupported offer just to satisfy a browser.

### WEBEVEL-WS-004

**Rejection.** Before acceptance, support `await socket.reject(response)` and allow the framework to translate a raised HTTP exception into the same denial. Send the requested HTTP denial where supported. Fall back to 403 without the optional ASGI denial extension, rather than raising Starlette's unsupported-extension error. Never send an HTTP response after acceptance. With `websocket.http.response` present, emit `websocket.http.response.start` then one or more `websocket.http.response.body` events ending with `more_body` false or omitted. Apply the HTTP producer rules and cleanup. Otherwise emit a single pre-accept `websocket.close` (ASGI translates this into 403); close the unused producer without reading it. After consuming `websocket.connect`, a denial is terminal even if its producer or send fails or is cancelled. Propagate the original error after cleanup, as for HTTP emission; do not retry or send a fallback after a failed denial. A denial leaves `is_closed` true with no negotiated subprotocol or WebSocket close code.

### WEBEVEL-WS-005

**Messages.** `await socket.send(value)` sends `str` as text and `bytes` as binary. `await socket.receive()` and `async for message in socket` yield the corresponding Python values. No raw ASGI dictionaries or duplicate typed methods. `send_json()` and `receive_json()` use Python's default JSON codec and text messages only; binary formats use the generic methods. Preserve empty text and bytes. Unsupported send types raise `TypeError` without sending. Binary input to `receive_json()` consumes that message and raises `TypeError` without closing the connection.

### STARLETTE-WS-001

**Disconnects.** Explicit receives and detected send failures raise `WebSocketDisconnect`. Iteration terminates normally on peer disconnect, retaining `close_code` and `close_reason`. Do not turn unrelated application errors into disconnects. Expose `code` and `reason` on `WebSocketDisconnect`; mirror them on the socket. Use `1005` for a missing peer code, `1006` for ASGI send `OSError` without peer metadata and `''` for missing reasons. Never send these synthetic codes. Before closure, `close_code` and `close_reason` are `None`.

### STARLETTE-WS-002

**Malformed JSON.** `receive_json()` propagates `json.JSONDecodeError` for malformed text. A controller can recover and read another message. Do not send an HTTP 400 or automatically close the socket.

### WEBEVEL-WS-006

**Closure.** Support explicit `await socket.close(code=..., reason=...)`, `WebSocketException(code, reason)` and named subclasses such as `WSPolicyViolation` and `WSMessageTooLarge`. A requested close is distinct from a peer disconnect. The application adapter owns controller-exit handling, not the socket's message iterator.

`await socket.close(code=1000, reason='')` requires an open connection. Allow 1000–1003, 1007–1014 and application codes 3000–4999. Reject reserved or out-of-range codes and reasons over 123 UTF-8 bytes with `ValueError` before sending. Send a reason only on ASGI 2.3 or later; retain the requested local code and reason. Provide `WSPolicyViolation(reason='')` (1008) and `WSMessageTooLarge(reason='')` (1009), with the same `code` and `reason` attributes as `WebSocketException(code, reason='')`. Raising a close exception does not itself send an event.

Messaging before acceptance, closing while pending, accepting twice, rejecting after acceptance and operations after local closure or rejection raise `RuntimeError` without sending. After a peer disconnect, explicit sends and receives raise the retained disconnect, iteration ends and a second close is invalid. No automatic reconnect or second terminal message.

### WEBEVEL-WS-007

**Last known state.** Expose booleans rather than Starlette's transport state enums. `is_accepted` remains true after an accepted connection closes. A state check does not guarantee the next operation will succeed.

| State | `is_accepted` | `is_connected` | `is_closed` |
|---|---|---|---|
| Pending | False | False | False |
| Open | True | True | False |
| Rejected | False | False | True |
| Closed after acceptance | True | False | True |
| Disconnected before acceptance | False | False | True |

| Current state | Operation | Result |
|---|---|---|
| Pending | Accept with a match or no restriction | One `websocket.accept`, then open |
| Pending | Reject or fail negotiation | HTTP denial or fallback close, then rejected |
| Pending | Peer disconnect instead of connect | Raise `WebSocketDisconnect`, retain peer metadata |
| Open | Exchange messages, including recoverable JSON failure | Stay open |
| Open | Local close | One `websocket.close`, then closed |
| Open | Peer disconnect or failed send | Closed; iterator ends or explicit operation raises `WebSocketDisconnect` |
| Rejected or closed | Attempt a new handshake or close | `RuntimeError`, no further output |

## Acceptance

### WEBEVEL-TEST-001

**Black-box reuse.** Reuse applicable upstream tests of public behavior, excluding internal access and monkeypatching. Preserve expected outcomes where compatible. For changed expectations, link the specific approved requirement and test the new behavior directly. Follow the [testing policy](tests/README.md).

### WEBEVEL-TEST-002

**TG integration.** Migration readiness requires the [TG acceptance gate](TURBOGEARS_CHANGES.md#acceptance-gate). Each compatibility middleware transformation and each changed test expectation needs its own link to an approved incompatibility. No unexplained regression, waived failure or normalization merely to pass a test.

### WEBEVEL-TEST-003

**Test-client support.** An external WebTest-style client must be able to submit a `Request.blank()` request to an in-process WSGI or ASGI application using only public webevel APIs and the Python standard library. The request must expose enough HTTP data to drive either transport without retaining the original constructor arguments. An [acceptance test](tests/README.md#in-process-client) must demonstrate both paths.

The client builds protocol inputs, invokes the application and captures its response. Encoding submissions, maintaining a cookie jar, following redirects and checking responses are client responsibilities. Do not ship a test framework, add `get_response()` or expose transport internals on the request.
