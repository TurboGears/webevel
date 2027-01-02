# Step 11 run results

The starting revision [`2a3ecb6`](https://github.com/TurboGears/webevel/tree/2a3ecb6) collected **910** nodes, with **20 passed, 890 stub or missing-API failures**, and **398 adapted reference passes**. The current snapshot adds **304** target nodes, preserves every baseline ID and baseline failure ID, and adds **44** passing adapted reference comparisons. The [coverage index](coverage.md#step-11-responses-exceptions-and-http-output) maps the current requirements to their exact nodes and later owners; the [source map](step11-provenance.md) records which outcomes are shared and which are not.

## Reproduction

Use the separate environments and clone verification in the [test README](README.md#how-to-run). These runs used Python **3.10.20** with pytest **8.4.2** on the target, and Python **3.12.3** with pytest **9.1.1**, WebOb **1.8.11** and Starlette **1.11.2** for references. Both reference clones matched the README's exact revisions; the isolated target import resolved to installed `lib/python3.10/site-packages/webevel/__init__.py` with neither reference library present.

From the webevel checkout, in Bash:

```sh
focus=(tests/test_step11_{response,emission,exceptions}.py)
"$local_env/bin/python" -m pytest --collect-only -q "${focus[@]}"
"$local_env/bin/python" -m pytest -q --tb=short "${focus[@]}"
"$local_env/bin/python" -m pytest -q tests/test_http_harness.py
"$local_env/bin/python" -m pytest --collect-only -q tests
"$local_env/bin/python" -m pytest -q --tb=line tests
"$local_env/bin/python" -m pytest -q --tb=line "${focus[@]}" -k test_shared_
"$local_env/bin/python" -m pytest -q --tb=line tests -k test_shared_
"$refs/env/bin/python" -m pytest -q "${focus[@]}" --upstream -k test_shared_
"$refs/env/bin/python" -m pytest -q tests --upstream -k test_shared_
```

| Run | Result | Exit |
| --- | --- | ---: |
| Focused target collection | **304**: 90 response, 88 emission, 126 exceptions. | 0 |
| Focused target | **304 failed**, all at the first public API blockers below. | 1 |
| Independent HTTP harness | **20 passed**. | 0 |
| Full target collection | **1,214**, including all 910 starting IDs. | 0 |
| Full target | **20 passed, 1,194 failed**; no collection or fixture errors, skips or xfails. | 1 |
| Focused target shared subset | **44 failed, 260 deselected**. This mode exercises webevel, not the references. | 1 |
| Full target shared subset | **442 failed, 772 deselected**. | 1 |
| Focused adapted references | **44 passed, 260 deselected** (29 WebOb, 15 Starlette; four WebOb deprecation warnings). | 0 |
| Combined adapted references | **442 passed, 772 deselected** (54 WebOb deprecation warnings). | 0 |

## First target blockers

The focused tracebacks stop at construction or a missing export, before the product assertions can exercise the wire. The independent harness run is green; it is not evidence that the product emits correctly.

| First blocker | Response | Emission | Exceptions | New failures |
| --- | ---: | ---: | ---: | ---: |
| `Response()` raises `NotImplementedError` | 90 | 88 | 2 | 180 |
| Existing HTTP exception constructor raises `NotImplementedError` | 0 | 0 | 37 | 37 |
| Missing `webevel.exc.status_map` | 0 | 0 | 9 | 9 |
| Missing named exception | 0 | 0 | 78 | 78 |
| **Total** | **90** | **88** | **126** | **304** |

The 890 inherited failures are unchanged by node ID; their first blockers are described in the [step 10 report](step10-results.md#wsgi-live-framing-and-started-producer-disposal). Standalone response and exception construction belongs to implementation step 15, with ordered headers in 14, body fill/drop in 17, typed fields and cookie behavior in 20, and wire emission, producer cleanup and request/response lifetime in 21. A passing reference or collected target cannot certify behavior behind the stubs. The new wire cases directly assert start/body order and terminal state and inspect ordered individual cookie fields, but a working target is needed to exercise those assertions end to end. The [internal review and TG comparison gates](coverage.md#integration-and-review-evidence) remain separate.

## Original release smoke checks

Run from outside either clone using the installed release, not the vendored candidate files. The WebOb selection covers the public exception originals only. Its response module changes private cookie policy in module setup even with `--noconftest`, so HEAD closure and ordinary HEAD/GET length are run only as clean public adaptations. The Starlette selection includes the disconnect example as well as shared response sources. The adapted comparisons do not run the original fixtures.

```sh
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append --noconftest -q \
    webob/tests/test_exc.py \
    -k 'test_WSGIHTTPException___str__ or test_WSGIHTTPException_headers or test_WSGIHTTPException_call_w_body or test_status_map_is_deterministic')
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append -q \
    starlette/tests/test_responses.py \
    -k 'test_empty_response or test_non_empty_response or test_text_response or test_bytes_response or test_response_memoryview or test_response_typed_memoryview or test_response_non_contiguous_memoryview or test_json_none_response or test_set_cookie_samesite_none or test_empty_204_response or test_streaming_response_unknown_size or test_streaming_response_known_size or test_streaming_response[ or test_streaming_response_custom_iterator or test_streaming_response_custom_iterable or test_streaming_response_on_client_disconnects')
```

- **WebOb:** 4 passed, 44 deselected, one `cgi` deprecation warning (exit 0).
- **Starlette:** 32 passed, 168 deselected (exit 0).
