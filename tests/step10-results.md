# Step 10 run results

Baseline: [`72cf7bb`](https://github.com/TurboGears/webevel/tree/72cf7bb), with **734** target nodes (**20 passed, 714 stub failures**) and **363** passing adapted reference nodes. All **906** node IDs from the published [`ae74981`](https://github.com/TurboGears/webevel/tree/ae74981b5d137ceae9a7bd951258f2b422b1c029) collection are retained. The next run added two direct-reader disconnect nodes (**908**); the current run adds two WSGI live-reader framing nodes (**910**). The [node index](coverage.md#step-10-body-uploads-limits-and-incoming-disconnects) maps the current evidence without changing the historical ledger. The [source map](step10-provenance.md) distinguishes shared assertions from intentional differences.

## Earlier run and reproduction

Use the separate environments and clone verification in the [test README](README.md#how-to-run). These runs used Python **3.10.20** with pytest **8.4.2** on the target, and Python **3.12.3** with pytest **9.1.1**, WebOb **1.8.11** and Starlette **1.11.2** for references. Both clean reference clones matched the README's exact revisions. The isolated target import resolved to the installed `lib/python3.10/site-packages/webevel/__init__.py`; neither reference package was installed there.

From the webevel checkout, in Bash (the first five commands after the `focus` definition are earlier pinpoint checks):

```sh
focus=(tests/test_step10_{body,limits,uploads}.py
       tests/test_request_body_params.py::test_blank_framing_matches_wsgi
       tests/test_request_body_params.py::test_json_body)
"$local_env/bin/python" -m pytest -q --tb=short \
    tests/test_step10_limits.py::test_asgi_peek_rejects_cumulative_overrun
"$local_env/bin/python" -m pytest -q --tb=short \
    tests/test_step10_limits.py::test_wsgi_fill_leaves_tail_unread_after_unknown_length_overrun
"$local_env/bin/python" -m pytest -q --tb=short \
    tests/test_step10_body.py::test_asgi_final_event_overrides_declared_length
"$local_env/bin/python" -m pytest -q --tb=short tests/test_step10_{body,limits}.py \
    -k 'test_shared_webob_buffered_copy or test_oversized_declaration_respects_total_cap_setting or test_multipart_field_limit_precedes_utf8_decoding'
"$refs/env/bin/python" -m pytest -q tests/test_step10_uploads.py --upstream -k test_shared_webob_multipart_fields
"$local_env/bin/python" -m pytest -q --tb=short \
    tests/test_request_body_params.py::test_filled_body_can_replay_stream \
    tests/test_step10_body.py::test_direct_reader_reports_premature_disconnect \
    tests/test_step10_body.py::test_response_body_producer_replacement \
    tests/test_step10_uploads.py::test_drop_and_copy_close_keep_other_upload_views_alive
"$local_env/bin/python" -m pytest --collect-only -q "${focus[@]}"
"$local_env/bin/python" -m pytest -q --tb=short "${focus[@]}"
"$local_env/bin/python" -m pytest -q tests/test_http_harness.py
"$local_env/bin/python" -m pytest --collect-only -q tests
"$local_env/bin/python" -m pytest -q --tb=short tests
"$refs/env/bin/python" -m pytest -q "${focus[@]}" --upstream -k test_shared_
"$refs/env/bin/python" -m pytest -q tests --upstream -k test_shared_
```

| Run | Result | Exit |
| --- | --- | ---: |
| ASGI cumulative peek overrun with unread final event | **1 failed** at the synchronous ASGI construction guard, before the peek assertions. | 1 |
| WSGI unknown-length overrun with unread tail | **1 failed** at the `Request.from_wsgi()` stub, before the overrun assertions. | 1 |
| ASGI final event with underdeclared length | **1 failed** at the synchronous ASGI construction guard. | 1 |
| Buffered copy and limit precedence target | **11 failed, 119 deselected**, all at request construction stubs. | 1 |
| Shared WebOb multipart | **8 passed, 31 deselected** (one WebOb deprecation warning). | 0 |
| Buffered cursor replay, direct disconnect, producer replacement and warm upload parameters | **12 failed** at request or response construction stubs. | 1 |
| Focused target collection | **178**: 54 body, 78 limits, 39 uploads, seven framing/JSON cases (four retain baseline IDs). | 0 |
| Focused target | **178 failed**, all at the missing public API or stubs. | 1 |
| Independent HTTP harness | **20 passed**. | 0 |
| Full default collection | **908**: all 734 starting IDs retained, 174 new (171 in the three step 10 modules plus three `blank()` framing variants). | 0 |
| Full default target | **20 passed, 888 failed**. No collection or fixture errors, skips or xfails. | 1 |
| Focused adapted references | **35 passed, 143 deselected** (21 WebOb, 14 Starlette; one WebOb deprecation warning). | 0 |
| Combined adapted references | **398 passed, 510 deselected** (51 WebOb deprecation warnings). | 0 |

At that checkpoint, the coverage index expanded to 183 distinct collected IDs: all 178 focused nodes plus five previously indexed replay, live-stream and ASGI framing nodes.

The original source checks were rerun with the installed releases from outside both clones. The WebOb selector includes the unadapted `test_body_file_seekable_input_is_seekable` (wrapper identity); the Starlette run includes the original second-reader case so the divergence has a checked baseline. Passing originals are not webevel coverage.

```sh
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append --noconftest -q \
    webob/tests/test_request.py \
    -k 'test_body_file_getter_unreadable or test_body_getter or test_text_body or test_body_file_seekable_input_not_seekable or test_body_property or test_body_file_noseek or test_set_body or test_body_file_seekable or test_copy_body or test_broken_seek or test_POST_multipart or test_multipart_with_charset or test_none_field_name')
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append -q \
    starlette/tests/test_requests.py starlette/tests/test_formparsers.py \
    -k 'test_request_body or test_request_stream or test_request_disconnect or test_chunked_encoding or test_request_rcv or test_max_fields_is_customizable_high')
```

- **WebOb:** 17 passed, 368 deselected, one `cgi` deprecation warning.
- **Starlette:** 24 passed (12 on each of asyncio and Trio), 192 deselected.

## Earlier first target blockers

Each row counts the first observed failure per node, not behavior after that blocker is implemented. Full counts group the pytest JUnit failure tracebacks; the baseline/new split uses the collected node IDs, so extended baseline cases remain in the baseline column.

| First missing API or stub | Baseline IDs | New IDs | Full | Focused |
| --- | ---: | ---: | ---: | ---: |
| `Request.from_wsgi()` raises `NotImplementedError` | 290 | 80 | 370 | 81 |
| `Request.from_asgi()` returns a coroutine, rejected by the ordinary sync guard | 301 | 40 | 341 | 41 |
| Subclass `Request.from_asgi()` returns a coroutine, rejected by a sync guard | 4 | 41 | 45 | 41 |
| `Request.blank()` raises `NotImplementedError` | 28 | 6 | 34 | 8 |
| `Response()` raises `NotImplementedError` | 73 | 6 | 79 | 6 |
| HTTP exception construction raises `NotImplementedError` | 12 | 0 | 12 | 0 |
| `HTTPMovedPermanently` missing | 1 | 0 | 1 | 0 |
| `BodyIO`, `MultiDict`, `REQUEST_STATE` or `BodyNotBufferedError` import missing | 5 | 0 | 5 | 0 |
| `Request.MAX_BUFFERED_BODY_SIZE` missing | 0 | 1 | 1 | 1 |
| **Total failures** | **714** | **174** | **888** | **178** |

For the focused selection, framing and the shared synthetic body hit `Request.blank()`; producer replacement hits `Response()`. The limit-default case hits the missing class attribute; other limit nodes hit the WSGI factory or limited-subclass ASGI guard. All remaining focused nodes hit the factory for the target adapter. The staged implementation still has to exercise the assertions beyond those first blockers.

## WSGI live framing and started-producer disposal

The isolated Python 3.10 target and pinned Python 3.12 reference environments used the same versions and clone revisions listed above. Run these four nodes first, then repeat the focused and full commands above with the extended focus selection:

```sh
live=tests/test_request_body_params.py::test_wsgi_live_read_preserves_original_content_length
replace=tests/test_step10_body.py::test_response_body_producer_replacement
"$local_env/bin/python" -m pytest -q --tb=short "$live" \
    "${replace}[wsgi-started-drop]" "${replace}[asgi-started-drop]"
focus+=("$live")
# Repeat focused and full commands above, then check the target-side shared subset.
"$local_env/bin/python" -m pytest -q --tb=short tests -k test_shared_
```

| Run | Result | Exit |
| --- | --- | ---: |
| Pinpoint | **4 failed** before the new assertions: both live readers at `Request.from_wsgi()`; both started-drop nodes at `Response()`. | 1 |
| Focused target collection | **180**: 54 body, 78 limits, 39 uploads, nine framing/JSON cases. | 0 |
| Focused target | **180 failed**, all at existing stubs or missing public APIs. | 1 |
| Independent HTTP harness | **20 passed**. | 0 |
| Full default collection | **910**: all 908 starting IDs retained; only `[file]` and `[stream]` added. | 0 |
| Full default target | **20 passed, 890 failed**. No collection or fixture errors, skips or xfails. | 1 |
| Target shared cases | **398 failed, 512 deselected**, at existing request or response construction blockers. | 1 |
| Focused adapted references | **35 passed, 145 deselected** (one WebOb deprecation warning). | 0 |
| Combined adapted references | **398 passed, 512 deselected** (51 WebOb deprecation warnings). | 0 |

JUnit traces show `Request.from_wsgi()` as the first blocker for **83 focused** and **372 full** nodes, up by two in each run. All other first-blocker counts match the earlier table, including the `Response()` failures for started-drop. The updated index covers 185 distinct IDs: all 180 focused nodes plus the same five previously indexed nodes.

Public coverage does not verify physical storage, executor ordering, backing-store sharing or the removal of an incomplete destination after a mid-write error. The materialization cases verify success, collision handling and cleanup after parse failure. The [review gates](coverage.md#integration-and-review-evidence) for 17 and 19 remain pending. Generic response/error/emission coverage and TG integration remain separate gates.

## Response-lifetime cursor cleanup

```sh
"$local_env/bin/python" -m pytest -q --tb=short tests/test_step10_uploads.py \
    -k response_producer_keeps_upload
```

All five variants still stop at the request factory stubs. An in-process stand-in that removes the temporary file without closing its cursor passed all five variants before the change and failed all five after it. A stand-in that rejects seeks but still permits reads also failed all five. A stand-in that closes the cursor passed all five. These stand-ins are not part of the suite.

The full collection retained the same 910 IDs. The target still had 20 harness passes and 890 failures at existing stubs or missing public APIs, including all 180 focused cases. The pinned references still passed 35 focused and 398 combined cases.
