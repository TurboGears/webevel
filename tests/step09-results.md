# Step 09 run results

These runs extend the step 08 starting point `ab50d3a` (158 collected: 20 harness passes, 138 product failures). The [reconciliation ledger](coverage.md#original-node-reconciliation) retains the original selections. See the [node index and source notes](coverage.md#step-09-provenance) for what each scenario asserts and how it relates to the pinned source.

## Reproduction

Set up `$local_env` and `$refs` using the [Python 3.10 target and Python 3.12 reference commands](README.md#how-to-run). Run from the webevel checkout:

```sh
(cd "$local_env" && ./bin/python -I -c 'from importlib.util import find_spec; import webevel; assert find_spec("webob") is None and find_spec("starlette") is None; print(webevel.__file__)')
"$local_env/bin/python" -m pytest -q tests/test_http_harness.py
"$local_env/bin/python" -m pytest --collect-only -q tests
"$local_env/bin/python" -m pytest -q --tb=short tests
"$local_env/bin/python" -m pytest -q --tb=no tests -k test_shared_
"$refs/env/bin/python" -m pytest -q tests --upstream -k test_shared_
```

- **Target (Python 3.10.20):** the isolated import resolved to `lib/python3.10/site-packages/webevel/__init__.py` outside the checkout; neither reference could be found. The independent harness passed **20/20**. Default collection had **734** nodes, including all **158** step 08 IDs. The full run returned **20 passed, 714 failed**, exit 1, with no collection or fixture errors, skips or xfails. The shared target selection returned **363 failed, 371 deselected**. Requesting `--upstream` in the target environment was rejected because WebOb was absent.
- **References (Python 3.12.3):** WebOb **1.8.11** (`ebf7054032ae2fb93c51c5fd3fc0adb24cc29af3`), Starlette **1.11.2** (`2d1424657ace407f5cba93d9678584a42936ea5b`). The combined adapted comparison returned **363 passed, 371 deselected** (51 WebOb deprecation warnings). The [original smoke commands](README.md#upstream-baselines-python-312) separately passed **3 WebOb** and **8 Starlette** cases. These are reference results, not evidence that webevel passes shared assertions.

To collect just the consolidated range and parameter cases (**74** nodes):

```sh
"$local_env/bin/python" -m pytest --collect-only -q \
    tests/test_step09_headers.py::test_range_suffix_and_boundaries \
    tests/test_step09_headers.py::test_shared_oversized_suffix \
    tests/test_request_body_params.py::test_post_not_parsed_for_get_method \
    tests/test_request_body_params.py::test_post_urlencoded_form \
    tests/test_request_body_params.py::test_post_falls_back_to_urlencoded_without_content_type \
    tests/test_request_body_params.py::test_form_acquisition_by_method_and_media_type \
    tests/test_step09_params.py::test_shared_urlencoded_submission \
    tests/test_step09_params.py::test_shared_charset_on_non_form
```

## First target blocker

Each row classifies the first failure observed in the test call; it does not predict failures after the stub is replaced. New nodes were identified by subtracting the 158 step 08 collected IDs. Retained IDs, including extended cases, are still counted with step 08.

| First missing API or stub | Retained | Added | Total |
| --- | ---: | ---: | ---: |
| `Request.from_wsgi()` raises `NotImplementedError` | 42 | 248 | 290 |
| `Request.from_asgi()` returns a coroutine, rejected by the ordinary sync guard | 42 | 259 | 301 |
| Subclass `Request.from_asgi()` returns a coroutine, rejected by the subclass sync guard | 0 | 4 | 4 |
| `Request.blank()` raises `NotImplementedError` | 6 | 22 | 28 |
| `Response()` raises `NotImplementedError` | 35 | 38 | 73 |
| HTTP exception construction raises `NotImplementedError` | 12 | 0 | 12 |
| `HTTPMovedPermanently` missing | 1 | 0 | 1 |
| `BodyIO`, `MultiDict`, `REQUEST_STATE`, or `BodyNotBufferedError` import missing | 0 | 5 | 5 |

**Added failure selection.** Paths use the [node index prefixes](coverage.md#step-09-target-node-index). `test_` is omitted from the names below. Globs describe collected IDs, not literal pytest arguments; `[*]` means all parameter variants. On rows with paired transport IDs, `[wsgi*]` hits the WSGI factory stub and `[asgi*]` hits the ordinary ASGI guard except for the explicit overrides below.

| File | Exact families or patterns and their first blocker |
| --- | --- |
| `N`, `P` | Every node: paired transport IDs. |
| `M` | `shared_webob_*`, `shared_starlette_url`: paired transport IDs. `shared_blank_*`, `shared_missing_extension_attribute`: `Request.blank()`. |
| `H` | `response_header_views_stay_in_sync`, `shared_webob_response_*`, `shared_starlette_response_headers`, `shared_webob_cache_control_serialization[*]`, `shared_webob_md5_etag`, `md5_etag_uses_body_state_without_pulling_producer[*]`: `Response()`. All other nodes: paired transport IDs. |
| `T` | `early_rejection_never_reads_upload`: paired transport IDs. `shared_starlette_raw_path`: ordinary ASGI guard. |
| `B` | `form_acquisition_by_method_and_media_type`, `form_content_length_change_preserves_transport_boundary`, `form_content_type_change_reclassifies_retained_bytes`, `form_content_type_change_without_retained_bytes`, `invalid_http_json_raises_bad_request_after_fill`, `invalid_query_encoding_raises_bad_request_without_reads`: paired transport IDs. |
| `R` | `http_authority_fallback`, `invalid_host_does_not_fall_back_to_listener`, `mount_aliases_follow_routing_path_changes`, `shared_webob_omitted_mount`: paired transport IDs. `wsgi_does_not_strip_a_repeated_mount_prefix`, `wsgi_invalid_utf8_path_is_rejected_only_on_access`, plus `subclass_copy_preserves_extensions_and_isolates_metadata[wsgi]`, `forwarded_address_uses_first_field_and_first_entry[wsgi-*]` and `transport_honors_subclass_state_override[wsgi]`: WSGI factory. The last three families' ASGI variants hit the subclass guard. |
| `R` | `asgi_http_version_is_normalized[*]`, `asgi_mount_normalizes_only_one_complete_prefix[*]`, `http_asgi_unavailable_listener[*]`, `shared_starlette_peer_address[*]`, `shared_starlette_request_state[*]`, `supplied_state_keeps_identity[asgi-*]`: ordinary ASGI guard. |
| `R` | `blank_honors_subclass_state_override`, `blank_rejects_transport_and_form_shortcuts[*]`, `blank_state_is_fresh`: `Request.blank()`. `response_allows_extension_attributes`: `Response()`. |
| `R` | `public_imports`: `BodyIO`; `multidict_preserves_ordered_case_sensitive_values`: `MultiDict`; `supplied_state_keeps_identity[wsgi-{empty,populated}]`: `REQUEST_STATE`; `blank_precedence_and_raw_path_retention`: `BodyNotBufferedError`. |

The retained exceptions are all `tests/test_exceptions.py` (`test_redirect_status_class_family` is the missing class; the rest hit the constructor). The retained `Response()` stubs are all `tests/test_response_core.py` plus the original dual-emission cases not constructing a request first. The retained `blank()` stubs are `R::test_blank_constructor_is_protocol_neutral`, `B::test_blank_constructor_from_http_components`, `B::test_blank_client_calls_app[{wsgi,asgi}]`, `B::test_blank_framing_matches_wsgi[{overlong,short}]`; all other retained failures hit the factory for the node's transport. For the unparametrized dual-emission comparison, the test constructs a response first.

Product behavior remains unverified until the missing API is implemented. Full body and multipart/storage testing (10), response/error and raw emission coverage (11), socket transitions (12), and the independent review (13) remain separate from this report.
