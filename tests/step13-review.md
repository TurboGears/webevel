# Step 13 · Specification review and implementation handoff

Review input: clean webevel [`25807cf`](https://github.com/TurboGears/webevel/tree/25807cf10e0ee38068def3e469ce79988076cad3), the [parent acceptance rules](https://github.com/TurboGears/webevel/issues/1) and the [step 00 audit](https://github.com/TurboGears/webevel/issues/2). The reviewed revision is the tree containing this report: [requirements](../REQUIREMENTS.md), [target assertions](coverage.md), and [focused pass gates](implementation-gates.md). The package is still a stub. This review hands off the contract and evidence, not a passing product or a TG compatibility verdict.

## Step 00 audit crosswalk

The exact 52 IDs at `6da5b24` match the Step 00 ledger: **39 decide, 11 verify, 2 keep**. None was removed. The following crosswalk covers every row, including decisions with a later review rather than a local assertion. The detailed links lead to the observable expected results and exact target cases. An example in the historical issue is not a second specification.

| Original audit IDs (slash-separated numbers share the prefix) | Resolution and test evidence |
| --- | --- |
| `WEBEVEL-CORE-001/002/003`, `WEBEVEL-REQ-001`, `WEBOB-REQ-001/002/003` | [01 (#3)](https://github.com/TurboGears/webevel/issues/3): synchronous no-read factories, public types and subclass state, WebOb string URLs and integer listener/string host ports, original path distinct from mutable mount, synthetic byte input and no-I/O copy. [Step 09 nodes](coverage.md#step-09-target-node-index) and the installed/runtime and policy reviews cover the two keep items. |
| `WEBOB-HEADER-001/002/003/004`, `WSGI-HTTP-001`, `ASGI-HTTP-001`, `WEBEVEL-HEADER-001/002` | [01 (#3)](https://github.com/TurboGears/webevel/issues/3), [02 (#4)](https://github.com/TurboGears/webevel/issues/4) and [04 (#6)](https://github.com/TurboGears/webevel/issues/6): combined WSGI input versus ordered ASGI pairs, immutable original framing, lazy syntax checks, live header views and derived-cache invalidation, typed properties, negotiation precedence and separate response cookies. [Step 09](coverage.md#step-09-target-node-index), [framing](coverage.md#step-10-body-uploads-limits-and-incoming-disconnects), [wire](coverage.md#step-11-responses-exceptions-and-http-output). |
| `WEBEVEL-BODY-001/002/003/004/005/006`, `STARLETTE-BODY-001` | [03 (#5)](https://github.com/TurboGears/webevel/issues/5): explicit fill, state flags and source-driven calling convention, independent file/replay cursors, retained peek excess, immediate destructive reservation, explicit disposal and spill above 1 MiB. [Step 10 nodes](coverage.md#step-10-body-uploads-limits-and-incoming-disconnects) plus storage/offload review in 17. |
| `WEBOB-PARAM-001`, `WEBEVEL-PARAM-001/002/003`, `WEBEVEL-UPLOAD-001/002/003/004`, `WEBEVEL-LIMIT-001/002` | [02 (#4)](https://github.com/TurboGears/webevel/issues/4) and [03 (#5)](https://github.com/TurboGears/webevel/issues/5): query-first scalar plus all ordered values, GET-only mutation, explicit method/media gating, UTF-8 with literal incomplete escapes, explicit HTTP JSON, bounded file views and managed destinations, original-request lifetime and inclusive independent limits. [Parameter nodes](coverage.md#step-09-target-node-index), [upload/limit nodes](coverage.md#step-10-body-uploads-limits-and-incoming-disconnects), [storage review](coverage.md#integration-and-review-evidence). |
| `WEBOB-RESP-001`, `WEBEVEL-RESP-001/002/003/004/005`, `WEBEVEL-EXC-001/002`, `WEBEVEL-REDIRECT-001` | [04 (#6)](https://github.com/TurboGears/webevel/issues/6): reasons and aliases, representation/header precedence, transport-native laziness, length/suppression including 205 and CONNECT, incremental emission and cleanup precedence, exact status map, deterministic plain errors and relative targets. [Step 11 nodes](coverage.md#step-11-responses-exceptions-and-http-output); incoming disconnection also in [step 10](coverage.md#step-10-body-uploads-limits-and-incoming-disconnects). |
| `WEBEVEL-WS-001/002/003/004/005/006/007`, `STARLETTE-WS-001/002` | [05 (#7)](https://github.com/TurboGears/webevel/issues/7): pending handshake, filtered and versioned accept, explicit subprotocol negotiation/denial, typed text and bytes with recoverable JSON errors, explicit close and retained disconnect flags/data. [Step 12 nodes](coverage.md#step-12-websocket-handshakes-and-sessions). |
| `WEBEVEL-TEST-001/002` | [06 (#8)](https://github.com/TurboGears/webevel/issues/8) pinned the reference inventory; [07 (#9)](https://github.com/TurboGears/webevel/issues/9) pinned the TG control. [Acceptance evidence](#acceptance-and-review-evidence) distinguishes the green controls from later checks. |

**14 additions; 66 current IDs; no later additions or renames.** The detailed [coverage index](coverage.md) accounts for every ID. All 946 local ID links in the reviewed Markdown resolve to a current requirement heading. Additions and their departures:

| Added IDs | Resolved difference and evidence |
| --- | --- |
| `WEBEVEL-CORE-004`, `WEBEVEL-REQ-002/003/004/005/006/007`, `STARLETTE-REQ-001` | Middleware state is shared by identity, not mirrored to TG environment keys; opt out of forwarded address use; copies share their source without I/O; `blank()` starts unread and has no legacy transport/form shortcuts; original encoded path is read-only and unavailable on standard WSGI; both mount names refer to one prefix, stripped once only on ASGI; missing authority falls back without synthesizing `Host`. [Metadata nodes](coverage.md#step-09-target-node-index), [copy/framing nodes](coverage.md#step-10-body-uploads-limits-and-incoming-disconnects), [TG state differences](../TURBOGEARS_CHANGES.md#changed-expectations). |
| `WEBEVEL-HEADER-003/004/005`, `WEBEVEL-PARAM-004` | Wildcards cannot override explicit zero weights, equal offer weights use server order, an oversized suffix selects the full nonempty representation, and `POST`/`params` are read-only with detached `mixed()` results. [Header, negotiation and parameter nodes](coverage.md#step-09-target-node-index). |
| `WEBEVEL-BODY-007`, `WEBEVEL-TEST-003` | The first destructive read reserves the source across copies; an external client can submit a synthetic request on either wire without a request-side app API. [Body nodes](coverage.md#step-10-body-uploads-limits-and-incoming-disconnects), [client check](#acceptance-and-review-evidence). |

The review made these owning-step clarifications before handing off: original framing versus typed length validation (01/02 → 16/17/20); copy release and strict CRLF multipart envelopes (03/10 → 17/19); reason validation before start, stale HEAD length, producer-kind checks and the scope of named redirects/304 (04/11 → 15/21); terminal denial after `websocket.connect`, even when sending or producing the denial fails (05/12 → 22). The examples now distinguish raw non-form input from multipart, show cleanup after the response iterable, and keep quoted dispatch paths and JSON passthrough policy in the [TG adapter](../TURBOGEARS_CHANGES.md). None depends on the stub signatures. [Named review checks](#acceptance-and-review-evidence) cover rules not isolated by a local node.

## Original node reconciliation

Collected a clean `6da5b24` checkout with the same Python 3.10 test environment. Its **134** IDs exactly match the [step 08 ledger](coverage.md#original-node-reconciliation): **111** identical IDs and **23** replacements, **zero** excluded. Every row has a distinct current destination that collects. The ledger records each code/API substitution or expectation change with its requirement, including sync ASGI construction, no implicit fill, WSGI combined fields, ASGI numeric status, query precedence and exact relative redirects. A kept ID does not imply the old test body was kept. Compare `tests/...::...` lines and include parameter suffixes; do not compare only counts.

## Reference inventory

[WebOb](reference-webob.md) and [Starlette](reference-starlette.md) retain the full step 06 candidate dispositions and source/pin differences. Rechecked the 9 WebOb files (including its `conftest.py`) and 12 Starlette files against the pinned clones. No candidate sources changed since the audit; the notice files were added. Definitions, not parametrized nodes: WebOb **525 snapshot / 626 pin**, including the shadowed IPv6 definition; Starlette **248 snapshot / 253 pin**. Modules outside those paths are not part of the denominator. Every named definition in the counted paths has a source row or a whole-file exclusion. Where later examples use other modules, such as Starlette's multipart count limits, the provenance names the separate source.

Use the source row's owner and stated public fragment to find the implemented **test**, not the original framework wrapper. Multiple eligible source rows feed a single target scenario when they test the same result. An `I` (private/patch-dependent) or `O` (outside contract) fragment is excluded for the reason in its source row, even if a different fragment of the same upstream case is used. Do not copy a fixture, renderer, cookie jar, process mutation or socket client default just to preserve upstream test shape. The following joins give the runnable destination and the policy for fragments not directly reused:

| Inventory slice | Evidence or exclusion |
| --- | --- |
| WebOb request identity, mount/host/state, `blank` and Starlette request path/address/state | [Metadata map](step09-metadata.md) and [step 08 ledger](coverage.md#original-node-reconciliation). Use public fields and transport input, not private wrapper/WSGI mapping or Starlette state/address object identity. Serialized HTTP constructors and delegated applications are out of scope; both client submissions cover the public use case instead. |
| WebOb header, cache, validator, range and cookie fragments; Starlette raw headers and cookies | [Header map](step09-headers.md), [negotiation map](step09-negotiation.md) and [response cookie nodes](step11-provenance.md). Compare observable parsed values and emitted fields; typed class identity, automatic conditionals and patch-based cases are excluded. Explicit exclusions, tie-breaking, raw-only `Accept-Charset` and oversized suffix are tested under the linked target clauses, not coerced into reference parity. |
| WebOb and Starlette query, forms and JSON | [Parameter map](step09-params.md). Target honors query-first scalar precedence and no implicit read/delegation, uses strict UTF-8 without replacing invalid bytes, leaves incomplete escapes literal, and reports invalid HTTP JSON as 400. Framework binding and client-side post encoders are not portable APIs. |
| WebOb body/copy/uploads and Starlette body/receive | [Body and upload map](step10-provenance.md). Forward reads and replay use boundary sources rather than wrapper identity or a patched server. Incoming disconnect is distinct from HTTP syntax and limits. Both adapted multipart branches now receive identical CRLF framing and preserve the original payload LF. The four pinned LF originals accept the envelope; two target-only LF variants require 400 without publishing form fields. The legacy charset contrast uses the actual 925 bytes for the target wire so it reaches parsing, not the original WebOb fixture's incorrect 926-byte declaration. It checks a different expectation, not parity. |
| WebOb and Starlette response/error/output | [Response and error map](step11-provenance.md). Named status/bytes/header fragments map to materialized or wire families, including WebOb's public 405 case folded into raised/returned emission. File/static serving, automatic format/conditional handling, background tasks, wrapper-only output and patched cookie policy are excluded. Reason phrases belong to WSGI; HEAD suppression, relative Location, producer kind and send-failure ownership are checked directly. |
| Starlette WebSocket and framework-only modules | [WebSocket map](step12-provenance.md). Compare public exchanges, not raw-state enums, TestClient defaults, router dispatch or caller-managed closure. As specified, Webevel denies without the extension, uses text-only JSON, filters accept fields, rejects unsupported close codes and retains terminal state. The [uniform exclusions](reference-starlette.md#uniform-exclusions) and per-file rows explain config, convertors, background tasks, routing/schema, static files and implementation-specific failures. |

Audit boundary: normal target collection ignores the vendor tree. Adapted reference cases call public APIs with fresh inputs; no target hook, skip, xfail or patched implementation. WebOb originals use `--noconftest` to avoid its `ServerHandler.handle_error` replacement. Do not run its response module as clean original evidence: module hooks patch cookie policy even without conftest. Starlette originals use the public client fixture without BlockBuster, avoiding the patched registry and file handles. Logical response projections compare common values only **after** checking raw status, fields and ASGI event finality; they do not supply a reason on ASGI, split combined WSGI fields, absolutize a relative Location, or repair malformed output. See the [harness checks](test_http_harness.py) and [output tests](test_step11_emission.py).

## Replay

From the [separate clean environments](README.md#how-to-run): target Python **3.10.20**/pytest **8.4.2**, references Python **3.12.3**/pytest **9.1.1**, WebOb **1.8.11** and Starlette **1.11.2**. Verified both clone SHAs and installed versions; the isolated target import resolved under `site-packages` outside the checkout with neither reference installed. Against the review input, 1,298 nodes collected; the only collection additions in the reviewed revision are the two LF-only parser variants.

```sh
"$local_env/bin/python" -m pytest --collect-only -q tests
"$local_env/bin/python" -m pytest -q tests/test_http_harness.py
"$local_env/bin/python" -m pytest -q --tb=short tests --junitxml="$local_env/target.xml"
"$local_env/bin/python" -m pytest -q --tb=line tests -k test_shared_
"$refs/env/bin/python" -m pytest -q tests --upstream -k test_shared_
"$local_env/bin/python" -m pytest -q --tb=short \
    'tests/test_request_body_params.py::test_blank_client_calls_app[wsgi]' \
    'tests/test_request_body_params.py::test_blank_client_calls_app[asgi]'
```

| Run | Outcome |
| --- | --- |
| Collection / independent harness | Exit 0: **1,300** unique IDs; **20** harness passes. |
| Full target | Exit 1: **20 passed, 1,280 failed**; no errors, skips or xfails. None of the 1,280 target cases reached a passing product result. |
| Comparison selection in target / reference environments | Target exit 1: **458 failed**; reference exit 0: **458 passed** (54 reference warnings); each deselected 842. Counts include transport-labelled variants and contrasts with separate expectations; not 458 distinct upstream originals. |
| Two named client submissions | Exit 1: both fail at `Request.blank()` before constructing transport input. |

Original release commands in the [testing guide](README.md#upstream-baselines-python-312) passed **3 WebOb / 8 Starlette** cases. Replayed the original reference selections documented in [09 headers](step09-headers.md), [09 negotiation](step09-negotiation.md), [09 parameters](step09-params.md), [10 body](step10-results.md), [11 response](step11-results.md#original-release-smoke-checks), and [12 WebSocket](step12-results.md#original-release-smoke-checks) against the pins. WebOb groups passed **47, 18, 30, 17, 4, 3** cases respectively; Starlette groups passed **22, no selection, 8, 24, 32, 63 + 2**. Counts overlap across commands. Also replayed the four LF originals:

```sh
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append --noconftest -q \
    webob/tests/test_request.py::TestRequestCommon::test_POST_multipart)
```

### Target failure ownership

The [focused commands](implementation-gates.md) were collected and checked against the full result: disjoint selections, exactly 1,280 failure IDs covered, none omitted. They identify the **complete-case owner**; the first observed missing prerequisite may belong to an earlier step. Classify from the actual traceback, not from `[asgi]` in the ID (an ASGI emission case may fail constructing a `Response` without constructing a request).

| Step | Constructor stubs | Synchronous ASGI guard | Missing public API | Complete-case feature |
| --- | ---: | ---: | ---: | --- |
| 14 | 6 | 0 | 1 | Ordered values, header views; `MultiDict` export. |
| 15 | 109 | 0 | 64 | Response/HTTP exception construction, named classes and lookup. |
| 16 | 106 | 99 | 2 | HTTP factories, metadata, query and request state key. |
| 17 | 67 | 50 | 1 | Live fill/read/replay/cleanup, public body errors and both client submissions. |
| 18 | 67 | 66 | 0 | URL-encoded/non-form acquisition and explicit HTTP JSON. |
| 19 | 36 | 36 | 1 | Multipart grammar/limits and upload ownership; missing limit constants. |
| 20 | 177 | 130 | 0 | Typed headers, validators, cookies and ordered negotiation. |
| 21 | 148 | 7 | 24 | HTTP wire/streaming and producer cleanup; some named exceptions required from 15. |
| 22 | 0 | 33 | 7 | Pending WebSocket construction/accept/deny and early peer disconnect. |
| 23 | 0 | 39 | 4 | Messaging, close, disconnect and complete public exports. |
| **Total** | **716** | **460** | **104** | **1,280 failures, none attributable to collection or a broken fixture.** |

`NotImplementedError` comes from stubbed `Request.blank`, `Request.from_wsgi`, `Response`, or HTTP-exception construction. The ASGI guard rejects the stub coroutine because construction must be synchronous. Missing public names/attributes include `REQUEST_STATE`, `BodyIO`, `BodyNotBufferedError`, `MAX_BUFFERED_BODY_SIZE`, `status_map`, named HTTP exceptions, `WebSocket`, `WebSocketDisconnect`, and `WebSocketException`. After each prerequisite lands, rerun the full suite and reclassify later-owned nodes; a first exception does not prove any assertion behind it.

## Acceptance and review evidence

| Requirement | Evidence now | Remaining verification |
| --- | --- | --- |
| [WEBEVEL-TEST-001](../REQUIREMENTS.md#webevel-test-001) | [Inventory and fixture review](#reference-inventory), clean reference and harness passes, every [original node](coverage.md#original-node-reconciliation) reconciled. | 14–23 target gates; 24 installed package and server examples; 28 final independent rerun. |
| [WEBEVEL-TEST-002](../REQUIREMENTS.md#webevel-test-002) | [TG control replay](#turbogears-control). The six approved TG expectation changes are individually described and linked in [the migration gate](../TURBOGEARS_CHANGES.md#changed-expectations). | 25–26 real adapter, 27 per-case comparison, 28 independent candidate verification. |
| [WEBEVEL-TEST-003](../REQUIREMENTS.md#webevel-test-003) | Both quoted client IDs above provide the app only with protocol data built from a public `blank` request. WSGI supplies decoded `PATH_INFO` and combined fields; ASGI supplies exact mounted `raw_path` and duplicate pairs. Both check repeated query values, `PURGE`, byte input, separate cookies and relative Location. App `finally` closes the received request, and the test closes `blank`. The WSGI client, not the request, owns and closes its input. Harness passes independently for raw capture and cleanup, including pre-pull close; the product client cases are red at construction. | 17 must pass both nodes. 19 and 21 prove upload and emitter lifetime on failure, early close and cancellation; the client cleanup marker alone does not prove resource release. |

The [phase indexes](coverage.md#test-and-implementation-owners) supply the per-ID target cases. The [integration/review table](coverage.md#integration-and-review-evidence) names evidence not observable through a node, including shared backing storage, ordered executor offload, the absence of an HTTP disconnect watcher and framework policy, and installed-package/server smoke. For the clarified boundaries where no isolated node asserts every combination, verify these checks with their owners before passing that step:

- **16/17/20 framing and authority review:** invalid Host does not fall back, a supplied listener is independent of it, original WSGI length controls reads, and malformed advisory ASGI length cannot change event finality or disable counting actual retained bytes.
- **17/19 copy and upload review:** copy release does not reset a reserved live reader. Separate copy close, original finalization and body drop; verify that managed paths and views are released by their owner and explicit destinations survive.
- **15/21 suppression and redirects review:** validate producer kind before taking ownership, even on HEAD; keep ordinary 300/generic statuses free of the named-target requirement. Keep 304 suppression on the wire separate from representation construction.
- **22 denial terminal-state review:** after connect, start/body send errors, producer errors and cancellation still close the producer, preserve the original error and leave the socket terminal without another start, fallback close or close code. The existing failure cases prove event and error behavior; review terminal flags and rejected retries as well.

### TurboGears control

An independent [step 07 recipe replay](tg-wsgi-baseline/README.md#reproduce-from-a-fresh-checkout) used the same pinned Docker image and TG SHA `7cfd2a2e1d98544e609f0122c2b4584be4740376`, running as a non-root user. `pip check` and the lock comparison passed. Both commands exited 0: **1,030 collected in identical order**, **1,027 passed and 3 inherited optional-renderer skips**. All JUnit identities, outcomes and skip reasons matched; no failures, errors, xfails or xpasses. Coverage matched at 99% (24 of 5,061 statements missed). This is the control for [step 27 (#29)](https://github.com/TurboGears/webevel/issues/29); that step repeats it and compares a separate candidate using the exact 24 wheel and cumulative 26 adapter. Nothing here implies TG migration success or TG ASGI support.
