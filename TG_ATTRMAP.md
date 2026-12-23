# TG_ATTRMAP — WebOb ↔ Starlette public API map for the "webevel" library

Purpose: define the public surface our dual WSGI+ASGI Request/Response objects must expose.
Rule applied: every public WebOb Request/Response member is mapped to its Starlette counterpart.
Members with no counterpart in the other framework are kept only when TurboGears itself
uses them (marked **TG-NEEDED**); everything else is dropped.

Sources: WebOb 1.8.11 (`webob/request.py`, `webob/response.py`), Starlette (encode/starlette,
`requests.py`, `responses.py`, `datastructures.py`), TG2 usage (`tg2/tg/**`).

Legend: ✅ = direct counterpart exists · ⚠️ = counterpart exists but different shape (sync/async, type) · ❌ = no counterpart (kept only if TG-NEEDED) · ➕ = TG2-specific addition webevel must allow as extension attributes.

---

## 1. Request

### 1a. Core identity / URL

| WebOb Request | Starlette Request | Status | Purpose | Notes |
|---|---|---|---|---|
| `method` | `method` | ✅ | HTTP method | — |
| `path` | `url.path` | ✅ | Decoded path | starlette: `scope["path"]` |
| `path_info` | `url.path` minus `root_path` | ⚠️ | Path after SCRIPT_NAME | WSGI PATH_INFO semantics; webevel must compute from `root_path` on ASGI |
| `path_qs` | `url` incl. query | ✅ | Path + query string | — |
| `query_string` | `url.query` / `scope["query_string"]` | ⚠️ | Raw query string | ASGI keeps it bytes |
| `script_name` / `uscript_name` | `scope["root_path"]` | ✅ | Mount prefix | — |
| `scheme` | `url.scheme` / `scope["scheme"]` | ✅ | http/https | — |
| `host` | `url.hostname` | ✅ | Host header | — |
| `host_port` | `url.port` | ✅ | Port | — |
| `host_url` | `url` base | ✅ | scheme://host[:port] | — |
| `server_name` / `server_port` | `scope["server"]` | ✅ | Server socket addr | — |
| `domain` | — | ❌ | Host without port | dropped |
| `application_url` | `base_url` | ✅ | URL of the app root | — |
| `url` | `url` (URL obj) | ✅ | Full request URL | webob URL is str-like; starlette URL has .path/.query/.hostname... |
| `path_url` | `url` w/o query | ⚠️ | Absolute path URL | compose from url |
| `relative_url(path)` | `url.replace(...)` | ⚠️ | Resolve relative ref | — |
| `urlvars` / `urlargs` | — | ❌ | routing vars | TG uses its own dispatch state instead |
| `http_version` | `scope["http_version"]` | ✅ | "1.1"/"2"/"3" | — |
| `remote_addr` / `remote_host` | `client` (Address) | ✅ | Peer address | — |
| `client_addr` | `client.host` | ✅ | Peer IP | — |
| `remote_user` | `user` (via auth mw) | ⚠️ | Authenticated user | ASGI: middleware-injected |
| `environ` | `scope` | ⚠️ **TG-NEEDED** | Raw protocol dict | TG reads `beaker.session`, `paste.registry`, sets `tg.locals` in environ (`tg/wsgiapp.py`); on ASGI webevel must expose an environ-like mapping over scope+state |
| `state` | `state` (State) | ✅ **TG-NEEDED** | Per-request storage | TG uses `request.state` (`tg/request_local.py`) |

### 1b. Headers & content negotiation

| WebOb Request | Starlette Request | Status | Purpose | Notes |
|---|---|---|---|---|
| `headers` | `headers` (Headers, has `getlist`) | ✅ | Request headers | both multi-value capable |
| `content_type` | `headers["content-type"]` | ✅ | Body media type | — |
| `content_length` | `headers["content-length"]` | ✅ | Body size | — |
| `accept` | — | ❌ **TG-NEEDED** | Parsed Accept header | TG uses `request.accept` (`tg/decorators/decoration.py`); webob acceptparse has no starlette equivalent — webevel must implement |
| `accept_charset` / `accept_encoding` / `accept_language` | — | ❌ | Parsed accept-* headers | TG uses `accept_language` (`request.languages`); implement in webevel |
| `authorization` | `headers["authorization"]` | ⚠️ | Auth header | starlette has auth middleware instead |
| `user_agent` | `headers["user-agent"]` | ✅ | UA string | — |
| `referer` / `referrer` | `headers["referer"]` | ✅ | Referer | — |
| `date` | `headers["date"]` | ✅ | Date header | — |
| `if_match` / `if_none_match` / `if_modified_since` / `if_unmodified_since` / `if_range` | — | ❌ | Conditional request headers | dropped (response side handles conditionals) |
| `range` | — | ❌ | Range header | dropped |
| `max_forwards`, `pragma`, `cache_control`, `etag`-related req headers | — | ❌ | Misc headers | accessible via `headers` |
| `is_xhr` | `headers["x-requested-with"]` | ⚠️ | Ajax detection | trivial helper |

### 1c. Body & params

| WebOb Request | Starlette Request | Status | Purpose | Notes |
|---|---|---|---|---|
| `body` | `await body()` | ⚠️ | Raw body bytes | **the one big sync/async asymmetry**: WSGI sync read vs ASGI async messages |
| `body_file` / `body_file_raw` / `body_file_seekable` | `await stream()` | ⚠️ | Body as file-like/stream | WSGI `wsgi.input`; ASGI async generator |
| `is_body_readable` / `is_body_seekable` | — | ❌ | Body stream capabilities | dropped |
| `text` | decode `body()` | ⚠️ | Body decoded with charset | — |
| `json` / `json_body` | `await json()` | ⚠️ **TG-NEEDED** | Parsed JSON body | TG uses `request.json_body` |
| `GET` | `query_params` (QueryParams multi-dict) | ✅ | Query params multi-dict | webob GET is MultiDict |
| `POST` | `await form()` (FormData) | ⚠️ | Form body params | starlette form() is async; urlencoded + multipart |
| `params` | `query_params` + form merged | ⚠️ | GET+POST combined | webob merges; webevel must merge |
| `cookies` | `cookies` (dict) | ✅ | Request cookies | — |
| `args_params` | — | ➕ **TG-NEEDED** | TG's combined params for dispatch | defined in `tg/request_local.py:125`, used by dispatcher (`tg/controllers/dispatcher.py:61`) |

### 1d. WSGI/ASGI protocol plumbing

| WebOb Request | Starlette Request | Status | Purpose | Notes |
|---|---|---|---|---|
| `blank(...)` / `from_file` / `from_bytes` / `from_text` | — (TestClient builds scopes) | ⚠️ **TG-NEEDED** | Construct request in tests | webevel needs `blank()`-style constructors for both protocols |
| `call_application` / `get_response` / `make_default_send_app` | — | ⚠️ **TG-NEEDED** | Call a WSGI app from a request (testing/middleware) | TG uses `request.get_response` |
| `copy()` / `copy_body()` / `copy_get()` | — | ⚠️ | Clone request | TG uses `request.copy` |
| `send` | `send` (prop) | ✅ | ASGI send channel | webob `send` is WSGI test helper; different meaning — keep both names carefully |
| — | `receive` (prop) | ➕ | ASGI receive channel | webevel exposes on ASGI-built requests |
| — | `is_disconnected()` | ➕ | Client disconnect detection | enables ASGI-only features (websocket, streaming) |
| — | `path_params` | ➕ | Route path params | — |
| — | `session` / `auth` / `user` | ➕ | Middleware-injected data | TG injects `identity` via repoze.who instead |
| — | `url_for(name, **params)` | ➕ | Reverse routing | — |
| `path_info_peek` / `path_info_pop` | — | ❌ | URL segment stack for dispatch | TG2 no longer uses (crank DispatchState splits path itself) — dropped |
| `charset` / `url_encoding` / `unicode_errors` | — | ❌ | Encoding config | webevel: fixed utf-8/latin-1 header rules |
| `decode` / `encget` / `encset` / `as_bytes` / `as_text` | — | ❌ | Encoding helpers | dropped |
| `make_body_seekable` / `make_tempfile` / `request_body_tempfile_limit` | — | ❌ | Body buffering | webevel: body always buffered by default on ASGI |
| `remove_conditional_headers` | — | ❌ | Strip conditional headers | dropped |

---

## 2. Response

### 2a. Status & headers

| WebOb Response | Starlette Response | Status | Purpose | Notes |
|---|---|---|---|---|
| `status` | `status_code` + reason | ⚠️ **TG-NEEDED** | "200 OK" string | TG uses `response.status` and `status_int`; starlette: `status_code` int + `reason_phrase` |
| `status_code` / `status_int` | `status_code` | ✅ **TG-NEEDED** | Numeric status | TG uses both `status_int` and `status_code` |
| `headerlist` | `raw_headers` | ✅ **TG-NEEDED** | `[(name, value)]` list | TG uses `response.headerlist`; ASGI raw `[(bytes, bytes)]` |
| `headers` | `headers` (MutableHeaders) | ✅ **TG-NEEDED** | Header mapping w/ getlist | — |
| `content_type` | `headers["content-type"]` / `media_type` | ✅ **TG-NEEDED** | Response media type | TG sets `response.content_type` a lot |
| `content_length` | auto from body | ✅ | Body length | starlette auto-computes content-length |
| `location` | `headers["location"]` | ⚠️ | Redirect target | webob exc uses it |
| `set_cookie` / `delete_cookie` / `unset_cookie` / `merge_cookies` | `set_cookie` / `delete_cookie` | ⚠️ **TG-NEEDED** | Cookie handling | TG uses `set_cookie`; webob supports multiple Set-Cookie — ASGI raw headers preserve duplicates |
| `etag` / `etag_strong` / `md5_etag` | — | ⚠️ **TG-NEEDED** | Entity tags | TG sets `response.etag` |
| `cache_control` / `cache_expires` / `age` / `expires` / `last_modified` / `pragma` / `vary` / `accept_ranges` / `allow` / `retry_after` / `server` / `date` / `content_encoding` / `content_language` / `content_location` / `content_md5` / `content_range` / `content_disposition` / `www_authenticate` | `headers[...]` | ⚠️ | Standard response headers | all present via headers; webob adds typed accessors — webevel can add the ones TG needs, rest via `headers` |

### 2b. Body

| WebOb Response | Starlette Response | Status | Purpose | Notes |
|---|---|---|---|---|
| `body` | `body` (bytes) | ✅ **TG-NEEDED** | Raw body bytes | TG reads/writes `response.body` |
| `app_iter` | `body` / streaming send | ⚠️ **TG-NEEDED** | Byte iterable returned to server | core of WSGI emission; ASGI = chunked `http.response.body` with `more_body` |
| `app_iter_range` | — | ❌ | Range-sliced iterable | dropped (conditional_response handles ranges) |
| `text` / `ubody` / `unicode_body` | decode `body` | ⚠️ **TG-NEEDED** | Decoded body | TG uses `response.text` |
| `json` / `json_body` | — (JSONResponse.render) | ❌ **TG-NEEDED** | JSON body access/set | TG jsonify uses it; webevel adds `json_body` get/set |
| `has_body` | — | ❌ | whether body allowed (204/304) | dropped |
| `write(text)` | — | ❌ | WSGI write() callable | WSGI-only; on ASGI equivalent is chunked send — webevel can offer `write()` on WSGI path only |
| `body_file` | — | ❌ | Body as file | dropped |
| `charset` / `unicode_errors` / `default_body_encoding` | `charset` | ⚠️ | Body encoding | — |
| `encode_content` / `decode_content` | — | ❌ | gzip/deflate helpers | dropped |
| `copy()` | — | ❌ | clone | dropped |
| `conditional_response_app` / `default_conditional_response` | — | ❌ | If-Modified-Since/Range handling | WSGI-side nicety; webevel can keep on WSGI path only |
| `environ` / `request` attrs | — | ❌ | back-references | dropped |
| `from_file` | `FileResponse` | ⚠️ | Build response from file | starlette has FileResponse/StreamingResponse subclasses |
| — | `background` (BackgroundTask) | ➕ | Post-response task | ASGI lifespan-era feature, useful on both |
| — | `media_type`, `render(content)` | ➕ | content-type + body rendering | — |

### 2c. Protocol emission (the dual part)

| WebOb Response | Starlette Response | Status | Purpose | Notes |
|---|---|---|---|---|
| `resp(environ, start_response)` — `__call__` | `await resp(scope, receive, send)` — async `__call__` | ✅ | Emit response on the wire | **webevel: one Response object with both** — sync `__call__(environ, start_response)` and `async asgi(scope, receive, send)` (or two thin app wrappers) |

---

## 3. Exceptions (webob.exc ↔ starlette.exceptions)

| WebOb | Starlette | Status | Purpose | Notes |
|---|---|---|---|---|
| `HTTPException` / `WSGIHTTPException` (a Response subclass, raised or returned) | `HTTPException` (raised; middleware converts) | ⚠️ **TG-NEEDED** | HTTP error as response | TG returns/raises webob exc everywhere (`tg/exceptions.py` re-exports all). webevel: HTTPException subclasses Response so `raise` and `return` both work on both protocols |
| `HTTPFound`/`HTTPMovedPermanently`/`HTTPTemporaryRedirect` (+302/303/307/308) | `RedirectResponse` | ⚠️ **TG-NEEDED** | Redirects w/ Location | TG subclasses these for lazy-location (`tg/exceptions.py`) |
| `HTTPNotFound`, `HTTPBadRequest`, `HTTPUnauthorized`, `HTTPForbidden` etc. (`status_map`) | `HTTPException(status_code=...)` | ⚠️ **TG-NEEDED** | Status exceptions | TG imports `HTTPNotFound`, `HTTPUnauthorized`, `HTTPBadRequest`, `HTTPForbidden` |

---

## 4. WebSocket (ASGI-only; WSGI cannot do it)

| WebOb | Starlette | Status | Purpose |
|---|---|---|---|
| — | `WebSocket` (accept/receive_text/send_json/close...) | ➕ | Realtime socket |

Webevel: `scope["type"] == "websocket"` branch; on WSGI servers websockets are unavailable (or emulated via long-poll) — the Request/Response abstraction covers HTTP; WebSocket gets its own class in webevel, exposed only on the ASGI path.

---

## 5. Summary for webevel design

- **Keep from WebOb** (TG-NEEDED set): `environ`-like access, `state`, `args_params`, `accept`/`accept_language` parsing, `json_body`, `params`, `GET`/`POST` multi-dicts, `headerlist`, `status`/`status_int`, `content_type`, `body`, `app_iter`, `text`, `set_cookie`, `etag`, `get_response`, `copy`, `blank`, exception-as-response.
- **Adopt from Starlette**: `url`/`URL` object, `headers` with `getlist`, `query_params`, async `body()`/`stream()`/`form()`/`json()`, `scope`/`receive`/`send`, `client`, `path_params`, `state`, `is_disconnected`, `set_cookie`/`delete_cookie`, `raw_headers` as canonical storage, auto content-length, `background` tasks, `WebSocket`.
- **Canonical internal model** (from the dual PoC): status int + reason, headers as ordered `(str, str)` list (bytes at the ASGI edge), body as `bytes`, everything else derived. WSGI entrypoint projects environ→model; ASGI entrypoint projects scope+receive→model; emission goes back out the same way.
