# Pinned request metadata comparisons

Source examples are from WebOb 1.8.11 (`ebf7054032ae2fb93c51c5fd3fc0adb24cc29af3`), copyright © 2007 Ian Bicking and Contributors ([MIT notice](reference/webob/LICENSE.txt)), and Starlette 1.11.2 (`2d1424657ace407f5cba93d9678584a42936ea5b`), copyright © 2018 Encode OSS Ltd ([BSD 3-Clause notice](reference/starlette/LICENSE.md)). Paths below are relative to the pinned checkouts, not the vendored snapshots. For target `proto`-parameterized nodes, `[wsgi]` and `[asgi]` both execute the assertion. A row variant names the additional pytest parameter ID.

## Shared public assertions (S)

### WebOb `tests/test_request.py`

In this table, **Base** is `TestBaseRequest`, **Legacy** is `TestLegacyRequest`, **Common** is `TestRequestCommon`, and **Functional** is `TestRequest_functional`. Target nodes are in `tests/test_step09_metadata.py` unless noted.

| Pinned source class and method names | Target node and variant |
| --- | --- |
| Base and Legacy: `test_method`, `test_remote_addr`, `test_server_name`, `test_server_port_getter` | `test_shared_webob_http_identity` (`OPTIONS`, `1.2.3.4`, `somehost.tld`, integer `6666`) |
| Base and Legacy: `test_script_name`, `test_path_info`, `test_query_string`, `test_path_qs_no_qs`, `test_path_qs_w_qs`, `test_url_no_qs`, `test_url_w_qs` | `test_shared_webob_mounted_urls` (`no-query`, `query`) |
| Functional: `test_env_keys` | `tests/test_request_core.py::test_shared_webob_omitted_mount`; omit `SCRIPT_NAME` from the caller-owned WSGI environment before constructing WebOb and reuse the public `script_name == ""` assertion for `/`. The target omits `SCRIPT_NAME` or `root_path` before construction and also checks `root_path == ""` ([WEBEVEL-REQ-006](../REQUIREMENTS.md#webevel-req-006), [STARLETTE-REQ-001](../REQUIREMENTS.md#starlette-req-001)). Both sides assert the unchanged route and URL; no `.environ` or `.uscript_name` access. |
| Base: `test_relative_url_to_app_true_wo_leading_slash`, `test_relative_url_to_app_true_w_leading_slash`; Base and Legacy: `test_relative_url_to_app_false_other_w_leading_slash`, `test_relative_url_to_app_false_other_wo_leading_slash` | `test_shared_webob_mounted_urls` (`query`); absolute-path reference resolves to the same URL with either base |
| Base: `test_application_url`, `test_path_url`, `test_path`, `test_relative_url` | `test_shared_blank_quoted_mount_and_relative_url` |
| Base and Legacy: `test_path_info_pop_empty`, `test_path_info_pop_just_leading_slash`, `test_path_info_pop_non_empty_no_pattern`, `test_path_info_pop_skips_empty_elements` | `test_shared_webob_pop_path_info` (`empty`, `slash-only`, `segment`, `repeated-slash`) |
| Base and Legacy: `test_host_port_w_http_host_and_no_port`, `test_host_url_w_http_host_and_no_port`; Base: `test_host_get`; Legacy: `test_host_get_w_http_host` | `test_shared_webob_host_authority` (`http-default`) |
| Base and Legacy: `test_host_port_w_http_host_and_standard_port`, `test_host_url_w_http_host_and_standard_port` | `test_shared_webob_host_authority` (`http-explicit-default`) |
| Base and Legacy: `test_host_port_w_http_host_and_oddball_port`, `test_host_url_w_http_host_and_oddball_port`, `test_host_getter_w_HTTP_HOST` | `test_shared_webob_host_authority` (`http-explicit-other`) |
| Base and Legacy: `test_host_port_w_http_host_https_and_no_port`, `test_host_url_w_http_host_https_and_no_port` | `test_shared_webob_host_authority` (`https-default`) |
| Base and Legacy: `test_host_port_w_http_host_https_and_standard_port`, `test_host_url_w_http_host_https_and_standard_port` | `test_shared_webob_host_authority` (`https-explicit-default`) |
| Base and Legacy: `test_host_port_w_http_host_https_and_oddball_port`, `test_host_url_w_http_host_https_and_oddball_port` | `test_shared_webob_host_authority` (distinct exact inputs `https-explicit-8888`, `https-explicit-4333`) |
| Legacy: `test_host_port_ipv6` (only the executable second definition), `test_host_url_http_ipv6_host_no_port`, `test_host_url_http_ipv6_host` | `test_shared_webob_host_authority` (`ipv6-default`, `ipv6-explicit`) |
| Base and Legacy: `test_host_port_wo_http_host`, `test_host_url_wo_http_host`, `test_host_getter_wo_HTTP_HOST`, `test_host_get_w_no_http_host` | `test_shared_webob_listener_authority` (`https-explicit-other` for first two, `http-explicit-other`, `http-default`) |
| Base and Legacy: `test_host_setter`, `test_host_deleter_hit`; Functional: `test_host_property` | `test_shared_webob_host_header_mutation` (`override`, `same-as-listener`); use the public `headers` mapping, not mutation through a descriptor. `test_host_deleter_miss` only checks the uncontracted descriptor deletion. |
| Functional: `test_host_url` | `test_shared_webob_host_authority` (`www`), `test_shared_webob_listener_authority` (`localhost-port`, `localhost-https`) |
| Base and Legacy: `test_client_addr_xff_singleval`, `test_client_addr_xff_multival`, `test_client_addr_prefers_xff`, `test_client_addr_no_xff`, `test_client_addr_no_xff_no_remote_addr` | `test_shared_webob_client_address` (`single`, `comma-list`, `prefers-forwarded`, `peer-only`, `no-peer`) |
| Common: `test_blank__method_subtitution`, `test_blank__ctype_in_env`, `test_blank__ctype_in_headers`, `test_blank__ctype_as_kw` | `test_shared_blank_explicit_method_and_type` (`put`, `media-header`, `media-keyword`); supply an explicit verb or media type rather than old `environ=` and `POST=` setup |
| Functional: `test_blank`, `test_request_init`, `test_path_info_p` | `test_shared_blank_rejects_invalid_base_url` (`pinned-query`, `non-http-scheme`), `test_shared_blank_identity[defaults]`, `test_shared_blank_path_pop_to_exhaustion`; no `path_info_peek()` or environment assertions. The two successful `test_blank` inputs are scheme-less, slash-less `www.example.com/...` targets, neither origin-form paths nor absolute HTTP URLs. The base mount/origin behavior on contracted paths is tested by `test_shared_blank_replaces_origin_and_prepends_mount`. |
| `Test_environ_from_url::test_environ_from_url`, `Test_environ_from_url::test_environ_from_url_highorder_path_info` | `test_shared_blank_identity` (`absolute-http`, `absolute-https`), `test_shared_blank_path_quoting[utf8]`; only public URL/route outcomes, no internal environment construction, `upath_info`, or exact helper exception contract |
| Functional: `test_path_quoting`, `test_path_quoting_pct_encodes` | `test_shared_blank_path_quoting` (`safe-characters`, `brackets`) |
| `TestRequestWithAdhocAttr::test_adhoc_attrs_get_missing`, `TestRequestWithAdhocAttr::test_adhoc_attrs_del_missing` | `test_shared_missing_extension_attribute` |

`TestLegacyRequest::test_relative_url_to_app_true_wo_leading_slash` and `test_relative_url_to_app_true_w_leading_slash` put an equality in the call argument, so the valid equality assertions are from `TestBaseRequest`. The legacy UTF-8 `test_relative_url` expects double encoding on that legacy class; the modern Base case asserts the single escape result. `TestBaseRequest::test_http_version` and its Legacy duplicate pass an invalid bare `SERVER_PROTOCOL='1.1'` and are not shared; legal inputs are in `tests/test_request_core.py::test_http_version` and `test_asgi_http_version_is_normalized`. `TestRequest_functional::test_request_put`'s method and input belong with its exact form/negotiation cases; it has no separate metadata result to reproduce.

### Starlette `tests/test_requests.py`

| Pinned source name | Target node |
| --- | --- |
| `test_request_url` | `tests/test_step09_metadata.py::test_shared_starlette_url` (`query`, `https-custom-port`); compare exact URL text and method. Only the Starlette URL object is converted to text; both target adapters must return a string ([WEBOB-REQ-001](../REQUIREMENTS.md#webob-req-001)). |
| `test_request_client` (supplied list, `None`, omitted) | `tests/test_request_core.py::test_shared_starlette_peer_address` (`supplied`, `none`, `omitted`); compare the peer host or `None`, not Starlette's address tuple |
| `test_request_raw_path` | `tests/test_protocol_hidden.py::test_shared_starlette_raw_path`; adapt the public read from scope to `path_info` and `raw_path`; retain `/he/llo` and `b'/he%2Fllo'` |
| `test_request_state_object`, `test_request_state` | `tests/test_request_core.py::test_shared_starlette_request_state` (`mapping`, `request`); compare dictionary set/read/delete/iterate/length/missing-key semantics and the `example=123` write, not construction of a standalone `State` type |

## Approved differences (D) and target-only outcomes

| Source or condition | Approved target contract and assertion |
| --- | --- |
| WebOb `tests/test_request.py::TestRequestCommon::test_blank__method_subtitution`, `test_blank__ctype_in_env`, `test_blank__ctype_in_headers`, `test_blank__ctype_as_kw` | [WEBEVEL-REQ-004](../REQUIREMENTS.md#webevel-req-004): no `POST=`, `environ=` or `scope=` short cuts (`tests/test_request_core.py::test_blank_rejects_transport_and_form_shortcuts`); bytes do not imply POST, explicit Host and Content-Type win, duplicates are retained, and the source starts unread (`test_blank_precedence_and_raw_path_retention`). |
| Starlette `tests/test_requests.py::test_request_scope_interface` | [WEBEVEL-CORE-002](../REQUIREMENTS.md#webevel-core-002): under the pinned `GET /abc/` metadata, expose method and route but no scope mapping or protocol aliases. `tests/test_protocol_hidden.py::test_early_rejection_never_reads_upload` proves the mapping access fails and denial performs no input reads ([WEBEVEL-REQ-001](../REQUIREMENTS.md#webevel-req-001)); `test_raw_protocol_entities_are_hidden` checks all hidden inputs and delegation methods. |
| Starlette `tests/test_requests.py::test_request_raw_path` | [WEBEVEL-REQ-005](../REQUIREMENTS.md#webevel-req-005), [WEBEVEL-CORE-002](../REQUIREMENTS.md#webevel-core-002): shared values, different public access; no inferred bytes from WSGI paths (`tests/test_request_core.py::test_wsgi_does_not_strip_a_repeated_mount_prefix`), absent ASGI raw path stays `None` (`test_script_name`), and original bytes survive routing changes and copies (`test_mount_aliases_follow_routing_path_changes`, `test_blank_precedence_and_raw_path_retention`). |
| Starlette `tests/test_requests.py::test_request_client` | [WEBEVEL-REQ-002](../REQUIREMENTS.md#webevel-req-002): real peer host is a string or `None` rather than an `Address(host, port)` (`tests/test_request_core.py::test_shared_starlette_peer_address`); independently select the first forwarded entry (including empty), recompute after edits and honor `TRUST_PROXY=False` (`test_forwarded_address_uses_first_field_and_first_entry`). |
| Starlette `tests/test_requests.py::test_request_state_object`, `test_request_state` | [WEBEVEL-CORE-004](../REQUIREMENTS.md#webevel-core-004): item mutation on the transport dictionary, not `State` attribute access. `tests/test_request_core.py::test_supplied_state_keeps_identity`, `test_state_is_per_request_storage`, `test_blank_state_is_fresh`, `test_blank_honors_subclass_state_override`, and `test_transport_honors_subclass_state_override` prove transport identity, lack of WSGI `tg.*` mirroring, per-blank isolation, and a read-only property override on all three factories. The override subclass has a transport-neutral `__init__(self)`, so factories cannot pass it transport arguments ([WEBEVEL-CORE-002](../REQUIREMENTS.md#webevel-core-002)); the tests do not require them to call it. `test_subclass_copy_preserves_extensions_and_isolates_metadata` proves shallow independent state, subclass/extension preservation and independent derived URLs and query values without input reads ([WEBEVEL-REQ-003](../REQUIREMENTS.md#webevel-req-003)). |
| No listener, Unix listener, or invalid Host | [WEBEVEL-REQ-007](../REQUIREMENTS.md#webevel-req-007): target-only `tests/test_request_core.py::test_http_authority_fallback`, `test_http_asgi_unavailable_listener`, `test_invalid_host_does_not_fall_back_to_listener`; keep URLs absolute without synthesizing `Host`, distinguish authority from a supplied listener, and reject malformed fields. |
| Mounted transport path shapes | [STARLETTE-REQ-001](../REQUIREMENTS.md#starlette-req-001), [WEBEVEL-REQ-006](../REQUIREMENTS.md#webevel-req-006), [WEBOB-REQ-002](../REQUIREMENTS.md#webob-req-002): `tests/test_request_core.py::test_asgi_mount_normalizes_only_one_complete_prefix`, `test_wsgi_does_not_strip_a_repeated_mount_prefix`, `test_mount_aliases_follow_routing_path_changes`, `test_wsgi_invalid_utf8_path_is_rejected_only_on_access`. |

Run the scoped comparisons in the pinned Python 3.12 environment:

```sh
python -m pytest -q tests/test_step09_metadata.py tests/test_request_core.py tests/test_protocol_hidden.py --upstream -k test_shared_
```

Omit `--upstream -k test_shared_` for all scoped target cases; no upstream dependencies are needed for that run.
