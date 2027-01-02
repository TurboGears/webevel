# Step 12 run results

The starting revision [`7a3ad344`](https://github.com/TurboGears/webevel/tree/7a3ad344) collected **1,214** nodes: **20 passed, 1,194 failed** against the stubs; **442 adapted reference cases passed**. Step 12 adds **84** nodes and preserves all baseline collection and failure IDs. The [coverage index](coverage.md#step-12-websocket-handshakes-and-sessions) maps all nine socket requirements and both state tables to exact nodes. The [source map](step12-provenance.md) records the shared assertions, divergences and exclusions.

## Reproduction

Follow the [separate environments](README.md#how-to-run). The target used Python **3.10.20** and pytest **8.4.2**. The isolated target import resolved to installed `lib/python3.10/site-packages/webevel/__init__.py`; neither reference library was installed there. The reference environment used Python **3.12.3**, pytest **9.1.1**, WebOb **1.8.11**, Starlette **1.11.2**, AnyIO **4.15.1**, Trio **0.34.0**, `httpx2[zstd]==2.16.0` (with `backports-zstd==1.9.0`) and python-multipart **0.0.32**, without BlockBuster. Both source clones were clean and matched the README's exact revisions.

From the webevel checkout, in Bash:

```sh
focus=tests/test_step12_websocket.py
"$local_env/bin/python" -m pytest --collect-only -q "$focus"
"$local_env/bin/python" -m pytest -q --tb=short "$focus"
"$local_env/bin/python" -m pytest -q tests/test_http_harness.py
"$local_env/bin/python" -m pytest --collect-only -q tests
"$local_env/bin/python" -m pytest -q --tb=line tests
"$local_env/bin/python" -m pytest -q --tb=line "$focus" -k test_shared_
"$local_env/bin/python" -m pytest -q --tb=line tests -k test_shared_
"$refs/env/bin/python" -m pytest -q "$focus" --upstream -k test_shared_
"$refs/env/bin/python" -m pytest -q tests --upstream -k test_shared_
```

| Run | Result | Exit |
| --- | --- | ---: |
| Focused target collection | **84 collected**, all ordinary runnable nodes. | 0 |
| Focused target | **84 failed** at public stubs or missing exports. | 1 |
| Independent HTTP harness | **20 passed**. | 0 |
| Full target collection | **1,298 collected**. All 1,214 starting IDs are retained; the only additions are the 84 focused nodes. | 0 |
| Full target | **20 passed, 1,278 failed**. All 1,194 starting failure IDs are retained; the only additions are the 84 focused failures. No collection/fixture errors, skips or xfails. | 1 |
| Focused target shared subset | **16 failed, 68 deselected**. | 1 |
| Full target shared subset | **458 failed, 840 deselected**. | 1 |
| Focused adapted Starlette | **16 passed, 68 deselected**. | 0 |
| Combined adapted references | **458 passed, 840 deselected**, 54 inherited WebOb deprecation warnings. | 0 |

### Denial start send failure

`tests/test_step12_websocket.py::test_denial_start_send_error_propagates_and_closes_producer` was the only added collection and failure ID in this rerun. The existing denial body send failure keeps its ID. The new target case stops at the synchronous `Request.from_asgi()` guard, before it can check error identity, producer cleanup and the single unacknowledged start attempt.

### Terminal denial state rerun

All six negotiation-denial variants (fallback and extension) and the interrupted-denial cases after an acknowledged start now check that each illegal `reject()`, `accept()` and `close()` raises `RuntimeError` without changing flags, subprotocol, close data or raw I/O histories. Early peer disconnect still checks that no subprotocol was negotiated; the shared disconnect assertion checks flags and close data. An isolated assertion probe found that the old check missed all 18 state mutations (six fields across three operations); the revised check caught all 24 state or I/O mutations at the offending operation. The target still stops at the public stubs before these lifecycle checks.

That rerun reproduced the original smoke results and retained all 1,297 collection IDs and 1,277 failure IDs, including all 1,214 baseline collection IDs and 1,194 baseline failure IDs. All 83 Step 12 coverage IDs at that point resolved to collected nodes.

### Earlier assertion revisions

The protocol and exchange-order revisions were rerun with the same commands and pins. Exact collection and failure IDs match the previous run. The four exchange variants now check reads after acceptance and echo, before iteration, with different explicit and iterator values. The shared disconnect cases pass with the appropriate ASGI 2.4/2.5 scopes; the ASGI 2.0 fallback assertion still sits behind the target factory stub. The original smoke results below also reproduced. After adding `test_subprotocol_selection_changes_with_server_preference_order`, the commands above were rerun: only that node was added to the collection and failure lists, and the shared Starlette selection was unchanged. The new `soap` assertions are blocked by the same synchronous factory guard.

The existing `[binary-json]` recovery case checks generic text then binary receive/send on the same accepted connection. The input to `receive_json()` contains only the `bytes` payload key, so incorrectly indexing `event['text']` raises `KeyError` instead of satisfying the expected `TypeError` via `json.loads(None)`. Both text recovery fixtures and the two echo inputs also use only their active payload key. After each send, the case checks the full outgoing echo prefix and open flags before reading again. The reruns retained all collection and failure IDs, and the adapted reference results were unchanged. Both recovery variants still stop at the synchronous factory guard, so their read, state and wire assertions remain unexecuted against webevel.

The wire assertion rerun retained the exact collection and failure IDs and reproduced the previous run and smoke results. Bare ASGI 2.0 acceptance now requires the `headers` key to be absent. All three fallback variants attempt accept, reject and close on the same socket after denial, requiring `RuntimeError` and unchanged receive/send histories after each attempt. Direct assertion checks accepted an omitted or integer fallback code and rejected non-integers and 1005/1006; an `HTTPStatus` denial status passed only for the matching integer value. The new target lifecycle checks remain blocked by the synchronous factory stub.

The denial interruption rerun retained all 1,295 collection IDs and all 1,275 target failure IDs; the focused target (81 failures), adapted references (16 focused, 458 combined passes), and original smoke results also reproduced. The interruption cases allow lookahead without reaching EOF and check that only one producer close follows the fault. Complete denials and attempted prefixes now use the same raw ASGI start/header and body checks. A producer failure can emit nothing or a single start with only nonterminal empty bodies, if any; a completed denial still requires a final body event. A direct assertion probe reproduced the malformed headers and extra event keys accepted before the change and verified their rejection afterward. The interrupted lifecycle assertions remain blocked by the target factory stub and are not exercised by the shared reference cases.

The handshake and local-close assertion rerun retained all 1,295 collection IDs and all 1,275 target failure IDs and reproduced the previous run and smoke results. A direct assertion probe reproduced the rejection of title-cased public headers, acceptance of a float wire code, and rejection of an omitted default code. The revised checks accept the supplied header fields regardless of public key casing, reject extra fields and non-integer wire codes, and permit omission only for code 1000. The probe also checked that the reason key must be absent before ASGI 2.3 and that the expected nonempty reason is required at 2.3. The target still stops before these lifecycle assertions.

The denial test split replaced four parameterized nodes one-for-one:

| Former variant | Current node in `tests/test_step12_websocket.py` |
| --- | --- |
| `fallback` | `test_fallback_denial_closes_unused_producer` |
| `send-error` | `test_denial_send_error_propagates_and_closes_producer` |
| `producer-error` | `test_denial_producer_error_propagates_and_closes_producer` |
| `cancelled-send` | `test_cancelling_denial_send_closes_producer_and_propagates` |

The rerun reproduced the previous totals and original smoke results. Only those four IDs changed in full collection and failure summaries. The denial cases still stop at the synchronous factory guard. The four exchange variants now assert the iterator's exact payload type as well as equality; all four passed against Starlette, and their target assertions remain blocked by the same guard.

### ASGI 2.5 and interrupted denial

The rerun added exactly two collection and failure IDs: `test_accept_filters_response_headers_without_mutating_them[2.5]` and `test_close_reason_version_and_utf8_limit[2.5]` in `tests/test_step12_websocket.py`. They expect the same raw headers and close reason as the 2.1 and 2.3 threshold cases, respectively. All three denial interruption cases now require a subsequent `accept()` to raise `RuntimeError` with unchanged raw receive and send histories after an acknowledged denial start. There is no retry assertion when the producer fails before start. The ten affected nodes fail at the synchronous factory guard, before these assertions run. The shared and original reference selections are unchanged and reproduced their previous results.

The terminal denial revision reuses the fallback check for all three interruption cases after an acknowledged start. It checks rejected flags, unset negotiation and close metadata, and `RuntimeError` from each of reject, accept and close with unchanged reads and sends, including unacknowledged send attempts. No terminal-state policy is asserted for a producer failure before start. The affected selection retained its nine factory-stub failures before and after the edit. The focused target still has 83 stub failures; full collection and target totals remain 1,297 collected, 20 passed and 1,277 failed. Adapted reference runs still pass all 16 focused and 458 combined cases. The new checks remain blocked by the target factory stub.

### Optional denial headers and negotiated accepts

Both successful negotiation cases require webevel to omit the `headers` key at ASGI 2.0. The Starlette sides of the shared negotiation and JSON round-trip cases use ASGI 2.1 because Starlette always sends the accept `headers` key. A temporary version-checking send probe rejected those two accepts at 2.0 before the scope change; all 16 focused references passed with the probe afterward. Focused and combined reference totals and exact target collection and failure IDs were unchanged. A direct wire-assertion probe reproduced the denial helper's rejection of a headerless start before the fix. It now accepts omitted, empty or valid lowercase byte pairs and still rejects malformed pairs and unexpected start keys. The revised target lifecycle assertions remain blocked by the synchronous factory stub. Focused and full reruns retained the then-current totals; the exact comparison against `7a3ad344` retained every baseline collection and failure ID.

## First target blockers

The targeted tracebacks stop at these public API blockers, before the state, payload, wire-order or cleanup assertions can run. The healthy harness and upstream comparisons are not evidence of working webevel sockets.

| Behavior group (see the [exact node index](coverage.md#step-12-websocket-handshakes-and-sessions)) | Failures and actual first blocker | Remaining owner |
| --- | --- | --- |
| Ordinary HTTP CONNECT has no socket | **2**: `Request.from_wsgi` raises `NotImplementedError` (1); `Request.from_asgi` returns a coroutine instead of a synchronous request (1). | 16 |
| Pending metadata, method, parameters, body rejection, authority and state | **10**: coroutine factory guard (5); missing public `webevel.WebSocket` (5). | 22, reusing HTTP metadata from 16 |
| Accept, filtering, negotiation, early disconnect | **17**: coroutine factory guard (15); missing `webevel.exc.WebSocketDisconnect` in the early cases (2). | 22 |
| Materialized/streamed HTTP denial, fallback, exception passage and producer lifetime | **9**: coroutine factory guard (9). No target denial or cleanup event was reached. | 22, reusing HTTP response/producer work from 15/21 |
| Established message values (including same-session text and bytes), iteration, valid/binary/malformed JSON, unsupported sends | **8**: coroutine factory guard (8). | 23, handshake prerequisite in 22 |
| Detected/retained disconnects, synthetic codes, unrelated failure propagation | **6**: coroutine factory guard (4); missing `webevel.exc.WebSocketDisconnect` (2). | 23 |
| Local close, validation (codes/UTF-8), reason version, close exceptions | **27**: coroutine factory guard (26); missing `webevel.exc.WebSocketException` (1). The named subclass imports are not yet reached in the last case. | 23 |
| Invalid pending/open/rejected/local-closed operations | **5**: coroutine factory guard (5). | 22/23 |
| **Total** | **84**: 73 coroutine mismatches, 10 missing-export failures, 1 WSGI stub. | |

The 1,194 inherited failure IDs are unchanged; see the [step 11 report](step11-results.md#first-target-blockers) and its predecessor reports. The independent freeze and TG rollout stay with their existing owners.

## Original release smoke checks

Run from outside both clones, using the installed releases and the pinned fixture from Starlette's source checkout. The WebOb HTTP smoke is a control only; WebOb has no native socket reference.

```sh
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append -q \
    starlette/tests/test_websockets.py \
    -k 'not (test_websocket_headers or test_send_denial_response_with_file_response or test_send_response_duplicate_start or test_receive_before_accept or test_receive_wrong_message_type or test_send_wrong_message_type or test_send_json_invalid_mode or test_receive_json_invalid_mode)')
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append -q \
    starlette/tests/test_websockets.py::test_websocket_headers)
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append --noconftest -q \
    webob/tests/test_request.py::TestBaseRequest::test_host_port_w_http_host_and_oddball_port \
    webob/tests/test_byterange.py::test_range_for_length_end_is_none_negative_start \
    webob/tests/test_byterange.py::test_not_satisfiable)
```

- **Starlette smoke:** 63 passed, 16 deselected (exit 0). The selection includes public contrasts such as binary JSON and unsupported denial, not just behaviors adopted by webevel.
- **Original Starlette header replay:** 2 passed (exit 0), one each with `asyncio` and `trio`. The unchanged original asserts TestClient's generated `Accept-Encoding: gzip, deflate, zstd`, which the upstream test group's HTTPX2 extra supplies. The adapted shared case checks the generic contract instead: preserve the handshake fields explicitly supplied in the ASGI scope, without requiring any client-generated defaults.
- **Original WebOb HTTP smoke:** 3 passed, one `cgi` deprecation warning (exit 0).
