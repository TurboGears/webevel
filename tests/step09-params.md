# Request parameters: reference evidence

Adapted inputs and assertions from [WebOb 1.8.11](https://github.com/Pylons/webob/tree/ebf7054032ae2fb93c51c5fd3fc0adb24cc29af3/tests) (© 2007 Ian Bicking and Contributors, [MIT](reference/webob/LICENSE.txt)) and [Starlette 1.11.2](https://github.com/Kludex/starlette/tree/2d1424657ace407f5cba93d9678584a42936ea5b/tests) (© 2018 Encode OSS Ltd, [BSD 3-Clause](reference/starlette/LICENSE.md)). `--upstream` selects the named reference; without it the same assertions use webevel. The `wsgi` and `asgi` labels select the target adapter, not an additional transport supported by the upstream library.

## Shared selections

These are all 90 nodes of `tests/test_step09_params.py`. In the target column, expand each listed variant to `[wsgi-<variant>]` and `[asgi-<variant>]`; `—` means `[wsgi]` and `[asgi]`. WebOb names below are in `tests/test_request.py`; Starlette names are in `tests/test_requests.py` (original fixture variants `[asyncio]` and `[trio]`). The UTF-8/blank-field and scalar JSON probes run once per target adapter; with `--upstream`, `[wsgi...]` uses WebOb and `[asgi...]` uses Starlette.

| Target node name | Exact variants | Pinned source |
| --- | --- | --- |
| `test_shared_query_pairs` | `empty` | WebOb `TestRequestCommon::test_POST_not_POST_or_PUT`, `TestRequest_functional::test_gets`: empty GET/POST at `/`, without `NoVars`, reasons or `simpleapp` repr output. |
| `test_shared_query_pairs` | `george` | WebOb `TestRequest_functional::test_gets_with_query_string`: `name=george`. |
| `test_shared_query_pairs` | `unicode-key` | WebOb `TestRequest_functional::test_params`: `%E1%80%80=x` → `က=x`. |
| `test_shared_query_pairs` | `repeats` | WebOb `TestRequest_functional::test_request_query_and_POST_vars`: ordered `check=a&check=b&name=Bob`, last `check`, empty POST on GET. |
| `test_shared_query_pairs` | `starlette-pairs` | Starlette `test_request_query_params`: `a=123&b=456`. |
| `test_shared_query_pairs`, `test_shared_urlencoded_submission` | `literal-escapes` in each | Additional contract case (not a pinned source node); Starlette query and WebOb form both leave `%`, `%ZZ` and `%2` literal. |
| `test_shared_query_reflects_query_string` | — | WebOb `TestRequestCommon::test_GET_reflects_query_string`: `foo=123`, replace with `foo=456`, clear. |
| `test_shared_query_assignment_and_deletion` | — | WebOb `TestRequestCommon::test_GET_updates_query_string`: set and remove `foo=123` starting with an empty query. |
| `test_shared_urlencoded_submission` | `post-absent` | WebOb `TestRequestCommon::test_POST_missing_content_type`: `var1=value1&var2=value2&rep=1&rep=2` with no Content-Type. |
| `test_shared_urlencoded_submission` | `put-absent`, `patch-absent`, `delete-absent` | WebOb `TestRequestCommon::test_POST_not_POST_missing_content_type[PUT/PATCH/DELETE]`: `b'input'`, no media or length header, empty POST. |
| `test_shared_urlencoded_submission` | `post-plain`, `put-plain`, `patch-plain`, `delete-plain` | WebOb `TestRequestCommon::test_POST_bad_content_type[POST/PUT/PATCH/DELETE]`: `b'input'`, `text/plain`, no length header, empty POST. |
| `test_shared_urlencoded_submission` | `post-form`, `put-form`, `patch-form`, `delete-form` | WebOb `TestRequestCommon::test_POST_urlencoded[POST/PUT/PATCH/DELETE]`: ordered form values including both `rep` fields. |
| `test_shared_urlencoded_submission` | `propfind-form` | Additional [WEBEVEL-PARAM-001](../REQUIREMENTS.md#webevel-param-001) case, not a pinned source node. The same explicit form body is submitted with `PROPFIND`; the ordered fields are checked against pinned WebOb's public `POST` mapping. |
| `test_shared_urlencoded_submission` | `starlette-form` | Starlette `test_request_form_urlencoded`, `test_request_form_context_manager`: one input `abc=123+%40` → `123 @`, two fresh requests for the two acquisition paths. The context manager itself is not a webevel lifetime API. |
| `test_shared_urlencoded_with_query` | `PUT`, `PATCH` | WebOb `TestRequest_functional::test_request_put`, `test_request_patch`: same form as Common, but retain distinct `/test?check=a&check=b&name=Bob` input and assert both collections. |
| `test_shared_combined_query_and_form` | `params`, `query-and-post` | WebOb `TestRequest_functional::test_params`, `test_request_query_and_POST_vars`: `a=1&b=2` + `b=3`, and `check=a&check=b&name=Bob` + `name=Joe&email=joe@example.com`; preserve ordered combined items and scalar query precedence. |
| `test_shared_charset_on_non_form` | — | WebOb `TestRequestCommon::test_charset_in_content_type`: `a=b` and `text/html;charset=ascii`; charset `ascii`, query retained, empty POST. |
| `test_shared_missing_media_preserves_json_bytes` | `POST`, `PUT`, `PATCH`, `DELETE` | WebOb `TestRequestCommon::test_POST_json_no_content_type[POST/PUT/PATCH/DELETE]`: exact password/email bytes before and after the form decision. The pin does not assert a parsed field. |
| `test_shared_json_decode` | `object`, `array`, `string-field`, `starlette-object` | WebOb `TestRequestCommon::test_json_body`, `TestRequestCommon::test_json_body_array`, duplicate `TestBaseRequest::test_json_body` and `TestLegacyRequest::test_json_body`; Starlette `test_request_json`. Preserve `b'{"a":1}'`, `b'[{"a":1}, {"b":2}]'`, `b'{"a":"1"}'`, and `b'{"a":"123"}'`, respectively. |
| `test_shared_parameter_decoding_preserves_utf8_and_blank_fields` | — | Public compatibility probe, not an original upstream node. The same `name=caf%C3%A9+au+lait&flag&empty=&=x&caf%C3%A9=v%2B1` is sent in the query and UTF-8 URL-encoded body; WebOb `GET`/`POST` and Starlette `query_params`/`form()` return the same ordered pairs. |
| `test_shared_json_scalars_are_explicit_even_with_non_json_media_type` | `null`, `string`, `false`, `integer`, `float`, `nan`, `infinity`, `negative-infinity` | Public compatibility probe, not original upstream nodes. For `text/plain` with `page=2`, WebOb `json_body` and Starlette `json()` agree on the types and values of `null`, `"caf\u00e9"`, `false`, `9`, `-1.25`, `NaN`, `Infinity`, and `-Infinity`. |

The target submission, with-query and combined-form rows run the same lifecycle checks as the named target cases below. Each checks a fresh request with fill alone and another with repeated `read_params()`. The no-length `b'input'` rows retain the exact upstream headers: WSGI fill returns empty bytes without reading, while ASGI fill receives the events. Neither adapter reads these non-forms through `read_params()`. The public UTF-8 and scalar JSON probes share only the decoded outcomes; explicit fill, unread JSON errors, read counts, query-only combined params, and the absence of `is_json` are target-only checks.

Only public outcomes are shared. Input transport construction replaces WebOb's `webob.is_body_seekable` setup and Starlette's TestClient/response app. Do not copy reference collection classes, request body setters/deleters, JSON aliases, parser cache identity, or truthiness assertions with misleading `assert value, comparison` messages. The multipart branch of `test_charset_in_content_type` remains deferred with multipart.

## Approved differences and target evidence

Each target node in `test_request_body_params.py` below is selected for both transports. The named step 08 nodes `test_post_urlencoded_form`, `test_post_not_parsed_for_get_method`, and `test_post_falls_back_to_urlencoded_without_content_type` keep their original inputs and `[wsgi]` and `[asgi]` IDs. `test_form_acquisition_by_method_and_media_type` covers the remaining non-form rows, with `wsgi-` and `asgi-` prefixes for `absent-GET`, `absent-HEAD`, `absent-PUT`, `plain-PATCH`, `form-HEAD`, `json-{GET,HEAD,POST,PATCH}`, and `binary-{GET,HEAD,POST,PATCH}`. The bounded `absent-PUT` and `plain-PATCH` rows use the matrix payload with explicit length, separately from the original unframed WebOb inputs above. Bounded non-forms retain their bytes on the same request: two `read_params()` calls leave reads at zero, then explicit fill retrieves the original payload. A fresh request still checks fill alone. Source outcomes not in a baseline test were checked directly through the pinned public request APIs.

| Reference result | Required webevel result and positive node |
| --- | --- |
| WebOb `POST` reads live form input (zero source reads before access, one after on `b=2&x=p1&x=p2`). Starlette `await form()` performs acquisition on a live source; even after `await body()` the form API is awaited. | [WEBEVEL-PARAM-001](../REQUIREMENTS.md#webevel-param-001): `test_post_urlencoded_form`, `test_post_falls_back_to_urlencoded_without_content_type` and the shared submission nodes distinguish unread errors from synchronous interpretation after fill, with no reads during access and no rereads after explicit acquisition. `test_params_merges_get_and_post` checks an unread lookup of an existing query key; `test_form_content_type_change_without_retained_bytes` distinguishes consumed errors. |
| On an explicit URL-encoded body `x=one&x=two`, Starlette returns both values for GET and HEAD and receives the body event. Starlette also exposes separate query and form collections. | [WEBEVEL-PARAM-001](../REQUIREMENTS.md#webevel-param-001), [WEBOB-PARAM-001](../REQUIREMENTS.md#webob-param-001): `test_post_not_parsed_for_get_method[<proto>]` and `test_form_acquisition_by_method_and_media_type[<proto>-form-HEAD]` require empty POST, query-only params, and zero reads for repeated `read_params()`. The GET case retains `x=1` from step 08; the HEAD case uses the two-value body. `test_params_merges_get_and_post` checks both query/form lookup and the four-value combined order including empty query precedence. |
| WebOb `POST` permits edit/deletion (also reflected through `params`); `TestRequest_functional::test_params` copies `params` and mutates that copy. Starlette `query_params` rejects assignment. | [WEBEVEL-PARAM-004](../REQUIREMENTS.md#webevel-param-004): `test_params_mixed_combines_get_and_post` requires assignment and deletion on both mappings to fail; edit detached `mixed()` dict/list and `getall()` list without altering input views. `test_params_merges_get_and_post` changes the live GET mapping, updates URL forms, and reveals form fallback on deletion. |
| WebOb GET parses `v%2=%2` as `('v\x02', '\x02')`; WebOb form and Starlette query keep it literal. WebOb GET leaks `UnicodeDecodeError` for `%FF=x` and `x=%FF`; its forms substitute `�`. WebOb URL-encoded `charset=ascii` raises `DeprecationWarning`. | [WEBEVEL-PARAM-002](../REQUIREMENTS.md#webevel-param-002): `test_shared_query_pairs[<proto>-literal-escapes]` and `test_shared_urlencoded_submission[<proto>-literal-escapes]` preserve `('v%2', '%2')`; `test_invalid_query_encoding_raises_bad_request_without_reads` and `test_malformed_form_is_rejected_at_parse_not_fill` require HTTP 400, with form bytes available after fill despite invalid name, value or charset. |
| WebOb and Starlette raise `JSONDecodeError` for empty and `[1,]`, and `UnicodeDecodeError` for `b'"\xff"'`. | [WEBEVEL-PARAM-003](../REQUIREMENTS.md#webevel-param-003): `test_invalid_http_json_raises_bad_request_after_fill` requires `HTTPBadRequest` for all three after successful byte fill. `test_shared_json_scalars_are_explicit_even_with_non_json_media_type` checks Python's default scalar/numeric-extension semantics without assuming a form or JSON media type. |
| WebOb still returns its parsed `x=p1&x=p2` after changing the Content-Type to `text/plain`. After reading a typed length of `3`, changing it to `1` before body acquisition makes WebOb read `b'a'` from `b'a=1&tail=2'`. | [WEBEVEL-HEADER-001](../REQUIREMENTS.md#webevel-header-001): `test_form_content_type_change_reclassifies_retained_bytes` requires an empty form after the change, then reparses retained bytes under subsequent media/charset edits. `test_form_content_length_change_preserves_transport_boundary` instead obtains `b'a=1'` and leaves `b'&tail=2'` on WSGI; ASGI receives all three events, including the empty nonfinal event, and obtains both fields. |

## Reproduction

From the webevel checkout, with the separate environments in [README](README.md):

```sh
"$refs/env/bin/python" -m pytest -q --upstream tests/test_step09_params.py
"$local_env/bin/python" -m pytest --collect-only -q tests/test_request_body_params.py tests/test_step09_params.py
"$local_env/bin/python" -m pytest -q --tb=line tests/test_request_body_params.py tests/test_step09_params.py

# Original selections (Bash brace expansion; run outside either clone).
(
    cd "$refs"
    w=webob/tests/test_request.py
    env/bin/python -I -m pytest --import-mode=append --noconftest -q \
        "$w"::TestRequestCommon::{test_POST_not_POST_or_PUT,test_POST_not_POST_missing_content_type,test_POST_missing_content_type,test_POST_bad_content_type,test_POST_urlencoded,test_POST_json_no_content_type,test_GET_reflects_query_string,test_GET_updates_query_string,test_charset_in_content_type,test_json_body,test_json_body_array} \
        "$w"::{TestBaseRequest,TestLegacyRequest}::test_json_body \
        "$w"::TestRequest_functional::{test_gets,test_gets_with_query_string,test_params,test_request_query_and_POST_vars,test_request_put,test_request_patch}
    env/bin/python -I -m pytest --import-mode=append -q \
        starlette/tests/test_requests.py::{test_request_query_params,test_request_form_urlencoded,test_request_form_context_manager,test_request_json}
)
```

Pinned adapters: **90 passed**. Original pinned selections: **30 passed** on WebOb and **8 passed** on Starlette. Target: **169 collected, 169 failed** before request construction succeeded: 82 in stub `Request.from_wsgi`, 82 at the harness guard rejecting coroutine `Request.from_asgi`, 5 in stub `Request.blank`. The upstream checks do not establish target product parity while the factories are stubs.
