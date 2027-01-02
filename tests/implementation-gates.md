# Focused implementation gates (steps 14–23)

These are pass gates, not just areas to inspect. Each target node is assigned to the first step at which its **entire** assertion should pass. Earlier steps still own their part of a cross-component case. Run the focused commands for the current step, then the [whole target and reference suites](README.md#how-to-run). A later-owned failure is not permission to change an expectation.

From the repository root in Bash, set `local_env` to the clean target environment from the testing guide and define:

```bash
check() { "$local_env/bin/python" -m pytest -q "$@"; }
```

Run the commands for the step being implemented. To list exact node IDs instead of executing, add `--collect-only` to the `check` definition. Filters apply only to the named file; do not combine calls with different filters into one pytest invocation. The counts are for the [reviewed suite](step13-review.md#replay).

## 14 · Ordered collections

```bash
check tests/test_request_core.py::test_multidict_preserves_ordered_case_sensitive_values \
      tests/test_response_core.py::test_{headerlist_and_headers,headerlist_setter_replaces_headers,headers_setter_replaces_all} \
      tests/test_step09_headers.py::test_{response_header_views_stay_in_sync,shared_webob_response_header_views,shared_starlette_response_headers}
```

Supply the minimal real `Response` header construction used by these cases. Request header and query views need 16; query/form collision and mutation assertions need the real form parser in 18, and upload fields need 19. Review the composition rules in 14 without fabricating a public parser-free form fixture.

## 15 · Materialized responses and HTTP exceptions

```bash
check tests/test_response_core.py -k 'not (headerlist_and_headers or headerlist_setter_replaces_headers or headers_setter_replaces_all or cookie or etag)'
check tests/test_step11_response.py -k 'not cookie'
check tests/test_request_core.py::test_response_allows_extension_attributes \
      tests/test_exceptions.py::test_{exception_is_a_response,common_status_exceptions_exist,redirect_status_class_family,non_standard_status_code,default_exception_body_is_status_line}
check tests/test_step11_exceptions.py -k 'exact_exception_status_map or mapped_exception_is_a_response or status_map_is_deterministic or WSGIHTTPException___str__ or WSGIHTTPException_headers or named_redirect_requires_nonempty_target or named_redirect_does_not_accept_add_slash'
```

Standalone `location` is required for redirect construction. Cookie and validator helpers need 20. Both `test_exception_can_be_raised_and_caught` and `test_named_exception_returned_or_caught_then_emitted` exercise the HTTP emitter and are required in 21.

## 16 · Synchronous HTTP construction and metadata

```bash
check tests/test_request_core.py -k 'not (multidict_preserves or response_allows_extension or public_imports or blank_constructor_is_protocol_neutral or blank_precedence_and_raw_path_retention or cookies or referer or is_xhr or headers_mapping)'
check tests/test_step09_metadata.py \
      tests/test_protocol_hidden.py::test_{early_rejection_never_reads_upload,shared_starlette_raw_path} \
      tests/test_request_body_params.py::test_{get_params_multi,invalid_query_encoding_raises_bad_request_without_reads} \
      tests/test_step12_websocket.py::test_http_connect_does_not_create_websocket
check tests/test_step09_params.py -k 'shared_query_'
check tests/test_step09_headers.py -k 'shared_webob_request_raw_headers or shared_starlette_request_headers or request_header_pairs_and_mutation'
```

Support immediate query access, basic media/length metadata and no-I/O cleanup of untouched requests now. The harness calls `close()` even after metadata-only cases; don't bypass cleanup to pass 16. The copy metadata cases do not fill; shared live source/cursor ownership and multipart cleanup are 17 and 19. The legacy `test_headers_mapping` combines raw fields with typed `user_agent` and belongs to 20.

## 17 · Body I/O and standalone cleanup

```bash
check tests/test_step10_body.py tests/test_protocol_hidden.py::test_raw_protocol_entities_are_hidden \
      tests/test_request_core.py::test_blank_precedence_and_raw_path_retention
check tests/test_request_body_params.py::test_{body_bytes,body_io_file_is_file_like,live_stream_is_single_use,filled_body_can_replay_stream,chunked_body_messages,request_copy,blank_constructor_from_http_components,wsgi_live_read_preserves_original_content_length,blank_framing_matches_wsgi,blank_client_calls_app}
check tests/test_step10_limits.py -k 'not (multipart or request_limit_defaults)'
```

Both `test_blank_client_calls_app` variants use bare boundary applications that send their own replies; no webevel emitter is needed. The known oversized multipart `read_params()` case needs the form entry point in 18, but must reject using 17's total cap before parsing or reading. All four public defaults are asserted together in 19. Review the spool threshold, offload and cancellation separately; bytes alone cannot prove storage behavior.

## 18 · Form acquisition and HTTP JSON

```bash
check tests/test_request_body_params.py -k 'not (test_body_bytes or body_io_file_is_file_like or live_stream_is_single_use or filled_body_can_replay_stream or chunked_body_messages or test_request_copy or blank_constructor_from_http_components or wsgi_live_read_preserves_original_content_length or blank_framing_matches_wsgi or blank_client_calls_app or get_params_multi or invalid_query_encoding_raises_bad_request_without_reads)'
check tests/test_step09_params.py -k 'not shared_query_'
check tests/test_request_core.py::test_blank_constructor_is_protocol_neutral \
      tests/test_step10_limits.py::test_known_oversized_multipart_rejected_before_form_reads
```

Real URL-encoded inputs exercise the step 14 collection rules. Header changes that affect parsing must already invalidate those views without moving 17's original boundary. The known-oversize multipart check doesn't need part extraction; actual multipart parsing and lifetime checks need 19.

## 19 · Multipart and upload ownership

```bash
check tests/test_step10_uploads.py -k 'not response_producer_keeps_upload_alive'
check tests/test_step10_limits.py -k '(multipart and not known_oversized) or request_limit_defaults'
```

Review bounded views over one backing store; validate original-versus-copy release directly. The upload-dependent emitter cases need 21.

## 20 · Typed fields, cookies and negotiation

```bash
check tests/test_step09_negotiation.py \
      tests/test_request_core.py::test_{headers_mapping,cookies,cookies_quoted_value,referer,is_xhr}
check tests/test_step09_headers.py -k 'not (response_header_views_stay_in_sync or shared_webob_response_header_views or shared_starlette_response_headers or shared_webob_request_raw_headers or shared_starlette_request_headers or request_header_pairs_and_mutation or typed_preferences_and_conditionals_do_not_change_ordinary_wire)'
check tests/test_response_core.py -k 'cookie or etag'
check tests/test_step11_response.py -k cookie
```

Lazy ETag checks need 17's producer lifecycle. Whether typed values accidentally affect ordinary emission, and whether separate cookies survive raw delivery, need 21.

## 21 · HTTP wire and producer cleanup

```bash
check tests/test_dual_emission.py tests/test_step11_emission.py \
      tests/test_step09_headers.py::test_typed_preferences_and_conditionals_do_not_change_ordinary_wire
check tests/test_exceptions.py -k 'emits_on_both_protocols or redirect_carries_location or can_be_raised_and_caught or with_custom_headers_and_detail'
check tests/test_step11_exceptions.py -k 'not (exact_exception_status_map or mapped_exception_is_a_response or status_map_is_deterministic or WSGIHTTPException___str__ or WSGIHTTPException_headers or named_redirect_requires_nonempty_target or named_redirect_does_not_accept_add_slash)'
check tests/test_step10_uploads.py -k response_producer_keeps_upload_alive
```

The echo case needs 17–18, cookie delivery needs 20, and upload-dependent producers need 19. WebSocket denial reuses HTTP producer rules but adds the extension and handshake state in 22. Review that HTTP emission does not poll for disconnects, offload application producers, or implement framework policy.

## 22 · WebSocket handshake, acceptance and denial

```bash
check tests/test_step12_websocket.py -k 'not (http_connect_does_not_create_websocket or generic_exchange_and_iteration or json_round_trip or receive_json_recovers or invalid_send_value or detected_disconnect or retains_default_metadata or non_disconnect_failure or local_close or close_reason_version or allowed_close_codes or invalid_close_codes or close_exceptions_carry_data or local-closed)'
```

The early peer disconnect and pending/open/rejected illegal operations need guards now, not a complete messaging loop. HTTP denial needs response construction, producer cleanup and HTTP wire behavior from 15/17/21; header filtering also uses the collections and cookies from 14/20. Accepted-socket closure needs 23.

## 23 · WebSocket messages, disconnection and closure

```bash
check tests/test_step12_websocket.py -k 'generic_exchange_and_iteration or json_round_trip or receive_json_recovers or invalid_send_value or detected_disconnect or retains_default_metadata or non_disconnect_failure or local_close or close_reason_version or allowed_close_codes or invalid_close_codes or close_exceptions_carry_data or local-closed'
check tests/test_request_core.py::test_public_imports
```

The all-types import smoke needs exports from 14, 15, 17, 19, 22 and 23. Run the whole suite and the pinned comparisons. Installed-package/server smoke and TG migration are separate steps 24–28, not implied by the product suite.
