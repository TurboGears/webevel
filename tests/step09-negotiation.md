# Request negotiation comparisons

Source: [WebOb 1.8.11 `tests/test_request.py`](https://github.com/Pylons/webob/blob/ebf7054032ae2fb93c51c5fd3fc0adb24cc29af3/tests/test_request.py) at `ebf7054032ae2fb93c51c5fd3fc0adb24cc29af3`. Adapted examples are © 2007 Ian Bicking and Contributors, under the [MIT license](reference/webob/LICENSE.txt) ([upstream notice](https://github.com/Pylons/webob/blob/ebf7054032ae2fb93c51c5fd3fc0adb24cc29af3/docs/license.txt)). This ledger covers the negotiation fragments in the [WebOb inventory](reference-webob.md); `test_acceptparse.py` is outside that candidate set.

## Shared source fragments

Target names are under `tests/test_step09_negotiation.py::`. Expand `[p-id]` to `[wsgi-id]` and `[asgi-id]`, and `[p]` to `[wsgi]` and `[asgi]`. `--upstream` executes WebOb's WSGI request in both slots; by default the slots are webevel's two transports. Both modes use the same inputs and shared assertions. The explicit-exclusion cases additionally check target-only matching behavior.

| Pinned source node in `tests/test_request.py` | Target node(s) |
|---|---|
| `TestRequest_functional::test_language_parsing1` | `test_shared_language_preferences[p-missing]` |
| `TestRequest_functional::test_language_parsing2` | `test_shared_language_preferences[p-descending]` |
| `TestRequest_functional::test_language_parsing3` | `test_shared_language_preferences[p-ascending]` |
| `TestRequest_functional::test_mime_parsing1` | `test_shared_mime_parsing[p-html]` |
| `TestRequest_functional::test_mime_parsing2` | `test_shared_mime_parsing[p-xml]` |
| `TestRequest_functional::test_mime_parsing3` | `test_shared_mime_parsing[p-wildcard]` |
| `TestRequest_functional::test_accept_acceptable_offers` | `test_shared_media_filter_preserves_server_order[p-wildcard-first]` and `[p-exact-first]`, each in both original offer orders. Parser truthiness is not required. |
| `TestRequest_functional::test_from_mimeparse` | `test_shared_mimeparse_best_match[p-{xbel,weighted-xbel,xml,type-wildcard,any-type,weighted-wildcard,no-match,json-wildcard,weighted-json,png,image-wildcard}]`; final tie: `test_shared_media_filter_preserves_server_order[p-mimeparse-tie]` shares filtering, not the original winner (see below). |
| `TestRequest_functional::test_request_put` | `test_shared_put_negotiation[p]` preserves the Accept and Accept-Language membership/match fragment, using header writes instead of legacy setters. The other fragments have separate owners. |
| `TestRequestCommon::test_accept_charset_no_header` | `test_shared_accept_charset_raw[p-missing]` |
| `TestRequestCommon::test_accept_charset_invalid_header[]` | `test_shared_accept_charset_raw[p-empty]` |
| `TestRequestCommon::test_accept_charset_invalid_header[, utf-7;q=0.2, utf-8;q =0.3]` | `test_shared_accept_charset_raw[p-malformed]` |
| `TestRequestCommon::test_accept_charset_valid_header` | `test_shared_accept_charset_raw[p-weighted]` |

`simpleapp`, private `.parsed` data, parser subclasses, `.header_value`, and legacy warning behavior are not copied or required. Public iteration and filtering cover the original language and MIME results without rendering a response. The additional `test_shared_language_preferences[p-ties-and-zero]` case puts the highest weight second and checks stable ties and zero exclusion through the public iteration used by TurboGears; framework fallback is not part of this test. The non-charset `*_no_header` and `*_valid_header` parser-type assertions in `TestRequestCommon` are internal-only, not additional source scenarios.

## Intentional differences

| Requirement | WebOb 1.8.11 vs. webevel | Target node(s) |
|---|---|---|
| [WEBOB-HEADER-002](../REQUIREMENTS.md#webob-header-002) | WebOb exposes typed `accept_charset`; webevel exposes only the raw field, including the original malformed/empty examples. | `test_accept_charset_has_no_typed_parser[p]`; shared raw cases above. |
| [WEBEVEL-HEADER-002](../REQUIREMENTS.md#webevel-header-002) | `TestRequestCommon::test_accept_invalid_header`, `::test_accept_encoding_invalid_header[, gzip;q=0.2, compress;q =0.3]`, `::test_accept_language_invalid_header[, da;q=0.2, en-gb;q =0.3]`: WebOb returns invalid-header objects on typed access. webevel preserves each raw value and raises HTTP 400 on first typed access. Likewise for the contract example `text/html;q=banana`; valid `image/png` with only HTML offered instead yields no match. | `test_malformed_preference_is_raw_until_structured_access[p-{media-control,encoding,language,media-quality}]`; `test_shared_unsupported_media_is_valid[p]`. |
| [WEBEVEL-HEADER-004](../REQUIREMENTS.md#webevel-header-004) | `TestRequestCommon::test_accept_encoding_invalid_header[, ]` and `::test_accept_language_invalid_header[]`: WebOb labels the inputs invalid and old matching methods can accept `gzip` or `en` at `1.0`. webevel treats these as valid empty lists: only `identity` for encoding, no match for language. With no preference field, webevel gives every offer weight `1.0`; for absent language, WebOb returns `[]` from `basic_filtering()` despite positive legacy match/quality. WebOb's empty media filtering already agrees. | `test_missing_and_empty_preferences[p-{media,encoding,language}]`. |
| [WEBEVEL-HEADER-003](../REQUIREMENTS.md#webevel-header-003) | For the three explicit `q=0` examples, filtering on both sides excludes `text/html`, `gzip`, and `en`. WebOb's `best_match()` chooses each excluded offer and `quality()` returns `0.5`, `0.5`, and `0.3` respectively. webevel returns `None` for each, or the caller's `default_match` if supplied. | `test_shared_explicit_exclusions[p-{media,encoding,language}]` checks iteration and filtering in both modes, then checks webevel's quality, winner and fallback on the same request. |
| [WEBEVEL-HEADER-004](../REQUIREMENTS.md#webevel-header-004) | Final `TestRequest_functional::test_from_mimeparse` input `image/*, application/xml` with `['image/png', 'application/xml']`: WebOb chooses XML but webevel chooses PNG. For `text/*, application/json` with HTML then JSON, WebOb chooses JSON but webevel chooses HTML. For `br, *` with gzip then br, WebOb chooses br but webevel chooses gzip. Legacy weighted tuples are accepted by WebOb and raise `TypeError` in webevel. | `test_best_match_uses_server_order_not_specificity[p-{mimeparse-tie,media,encoding}]`; language tuple rejection in `test_language_longest_range_and_range_order_set_best_match[p]`. |
| [WEBEVEL-HEADER-004](../REQUIREMENTS.md#webevel-header-004) | The media specificity example with a `level=1` parameter yields weights `0.2`, `0.6`, `0.4`, `0.8` in server order; WebOb's `quality()` gives the wildcard's `0.8` to all four and `best_match()` picks the first (parameterized HTML) instead of JSON. `text/html;q=0.1, */*;q=0.8` also picks HTML in WebOb, JSON in webevel. | `test_media_parameter_and_type_specificity_set_each_offer_weight[p-{weight-last,weight-first}]`. |
| [WEBEVEL-HEADER-004](../REQUIREMENTS.md#webevel-header-004) | For duplicate ranges `q=0.2` then `q=0.9`, webevel consistently uses `0.2`; WebOb filtering uses `0.2` but `quality()` reports `0.9` for all three fields. | `test_first_duplicate_preference_sets_weight[p-{media,encoding,language}]`. |
| [WEBEVEL-HEADER-004](../REQUIREMENTS.md#webevel-header-004) | `gzip;q=0.4` gives implicit `identity` weight `1.0` and makes it the webevel winner; WebOb agrees in filtering but `quality('identity')` is `None` and `best_match()` chooses gzip. `gzip;q=0.4, *;q=0.6, identity;q=0.2` gives WebOb `quality()` of `0.6` for all three offers and gzip wins; webevel uses the exact weights and br wins. | `test_encoding_exact_coding_and_identity[p-{implicit-identity,explicit-weights}]`. |
| [WEBEVEL-HEADER-004](../REQUIREMENTS.md#webevel-header-004) | `fr;q=0.8, en;q=0.8, en-GB;q=0.2`: WebOb gives `en-GB` weight `0.8` and chooses it. webevel gives it the longer range's `0.2` and chooses `FR-CA` via header range order. | `test_language_longest_range_and_range_order_set_best_match[p]`. |

The transport cases additionally cover ordered combined vs. duplicate header fields, reparsing on replacement/deletion without implicit body reads, and empty/default behavior. No renderer or status integration is exercised here.

## Reproduction

Set up `$local_env` and `$refs` as described in the [test README](README.md#how-to-run). Run the first three commands from the webevel checkout. The final command runs from the neutral reference directory without loading WebOb's patched WSGI fixture.

```sh
"$local_env/bin/python" -m pytest --collect-only -q tests/test_step09_negotiation.py
"$local_env/bin/python" -m pytest -q tests/test_step09_negotiation.py
"$refs/env/bin/python" -m pytest -q tests/test_step09_negotiation.py --upstream -k test_shared_
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append --noconftest -q \
  webob/tests/test_request.py -k 'test_language_parsing or test_mime_parsing or test_accept_acceptable_offers or test_from_mimeparse or test_request_put or test_accept_invalid_header or test_accept_encoding_invalid_header or test_accept_language_invalid_header or test_accept_charset')
```

Historical Step 09 stub-era run (not current Step 20 results): shared **66 passed**, 50 deselected. Target: **116 collected**, then 116 expected failures (58 `NotImplementedError` product stubs and 58 ASGI request constructors returning a coroutine).
