# webevel acceptance tests

The [requirements](../REQUIREMENTS.md) define expected behavior. The library is still a stub, so acceptance tests can fail on unimplemented behavior. A failing test is not permission to change the contract.

The [coverage index](coverage.md) maps requirements to evidence and links the per-case WebOb and Starlette inventories. The [step 13 review](step13-review.md) records the verified handoff, and the [implementation gates](implementation-gates.md) give the focused target commands for steps 14–23.

## Upstream black-box tests

Reuse as many applicable WebOb 1.8.11 and Starlette 1.11.2 cases as possible. Select individual tests, not entire files. Keep the upstream test name and source path traceable, and preserve the upstream license and attribution when adapting source.

- Use only public APIs and observable results, including WSGI output and ASGI messages. Exclude cases that depend on private state, internal call order or monkeypatching, including through fixtures.
- Preserve inputs and expected behavior. Adapt setup and calls to webevel's public API. Run the same assertions against the reference library and webevel where the contracts match.
- For an intentional difference, cite the stable requirement ID, link to the approved behavior and assert webevel's behavior directly. For example, [WEBEVEL-REDIRECT-001](../REQUIREMENTS.md#webevel-redirect-001) requires `/login` to remain relative on the wire. Do not normalize the difference away in a helper.
- Cover webevel-specific behavior separately. Reference libraries are test-only dependencies.

The [TG integration gate](../TURBOGEARS_CHANGES.md#acceptance-gate) runs separately and restricts what compatibility middleware may change.

The 21 test files under `reference/` are candidates, not a release snapshot. Preserve the [WebOb MIT notice](reference/webob/LICENSE.txt) and [Starlette BSD 3-Clause notice](reference/starlette/LICENSE.md) with adapted cases. The inventories record the checked-in revision and the release used for comparison, not an inferred upstream origin. Verify reused cases against the pin, including fixture setup. For example, an oversized suffix range must follow [WEBEVEL-HEADER-005](../REQUIREMENTS.md#webevel-header-005), not the upstream unsatisfiable-range expectation.

## In-process client

For [WEBEVEL-TEST-003](../REQUIREMENTS.md#webevel-test-003), exercise a minimal test-only client against both a WSGI and an ASGI application. Give the client only the application and an already constructed `Request.blank()` instance. Build protocol inputs from public request data using the standard library, not from saved fixture arguments. Do not pass the request directly to a controller. The [synthetic body](../REQUIREMENTS.md#webevel-req-004) starts unread. Supply input through the public file interface or explicitly fill before reading `.body`. Separately compare short and overlong input with real WSGI acquisition, including when errors occur.

Submit a mounted URL with repeated query parameters, a custom method, headers and a nonempty byte body. Include an encoded slash: `/files/a%2Fb` must survive in ASGI's [original path](../REQUIREMENTS.md#webevel-req-005), while standard WSGI supplies the decoded `/files/a/b` in `PATH_INFO`. Verify what the application receives and capture the actual response status, separate `Set-Cookie` fields, relative `Location` and body. Respect each transport's header fidelity and cleanup rules. This test does not require implementing a cookie jar or following redirects.

## How to run

### webevel only (Python 3.10)

From the project root, in a shell with `python3.10` and `venv` available:

```sh
local_env=$(mktemp -d)
python3.10 -m venv "$local_env"
"$local_env/bin/python" -m pip install . pytest==8.4.2
(cd "$local_env" && ./bin/python -I -c 'from importlib.util import find_spec; import webevel; assert find_spec("webob") is None and find_spec("starlette") is None; print(webevel.__file__)')
"$local_env/bin/python" -m pytest -q tests/test_http_harness.py
"$local_env/bin/python" -m pytest --collect-only -q tests
"$local_env/bin/python" -m pytest -q tests
# Run the target side of the shared cases, without reference libraries:
"$local_env/bin/python" -m pytest -q tests -k test_shared_
```

The import from outside the checkout checks the installed package; the test commands run the acceptance suite from the checkout. `conftest.py` provides the `proto` fixture and in-process WSGI/ASGI helpers. Pytest ignores `tests/reference/`. At the step 06 starting revision, all 134 cases collect; the run is red because of product stubs and legacy test or harness calls. Step 08 reconciled those nodes; the [original ledger](coverage.md#original-node-reconciliation) retains their exact IDs. The [step 13 replay](step13-review.md#replay) records current results; the [step 09](step09-results.md), [step 10](step10-results.md), [step 11](step11-results.md), and [step 12](step12-results.md) reports preserve historical results.

### Upstream baselines (Python 3.12)

Use a separate, clean environment. Python 3.12 meets Starlette's Python 3.11 minimum and still provides WebOb's `cgi` import, removed in Python 3.13. Install the two releases and the tools for the selected nodes: pytest, AnyIO (pytest plugin), Trio (second async backend), HTTPX2 (Starlette test client), and python-multipart (imported by Starlette's response test module). The `httpx2[zstd]` extra matches Starlette's upstream development group and supplies the TestClient default used in the [original WebSocket header replay](step12-results.md#original-release-smoke-checks). It is only for the reference environment, not a webevel runtime dependency.

```sh
refs=$(mktemp -d)
python3.12 -m venv "$refs/env"
"$refs/env/bin/python" -m pip install WebOb==1.8.11 Starlette==1.11.2 \
    pytest==9.1.1 anyio==4.15.1 trio==0.34.0 'httpx2[zstd]==2.16.0' python-multipart==0.0.32
"$refs/env/bin/python" -c 'from importlib.metadata import version; assert (version("WebOb"), version("Starlette")) == ("1.8.11", "1.11.2")'

git clone --depth 1 --branch 1.8.11 https://github.com/Pylons/webob.git "$refs/webob"
git clone --depth 1 --branch 1.11.2 https://github.com/Kludex/starlette.git "$refs/starlette"
test "$(git -C "$refs/webob" rev-parse HEAD)" = ebf7054032ae2fb93c51c5fd3fc0adb24cc29af3
test "$(git -C "$refs/starlette" rev-parse HEAD)" = 2d1424657ace407f5cba93d9678584a42936ea5b
```

If installation or either revision check fails, stop before running the baselines. Run these separate entrypoints from outside either clone. `--import-mode=append` keeps the installed releases ahead of the source clones. WebOb's selected tests need no fixtures from `conftest.py`, which patches the standard-library WSGI handler on import. Starlette's selected tests need its `test_client_factory` fixture; do not install BlockBuster, its optional development tool that patches blocking calls.

```sh
# WebOb: host port, suffix range and unsatisfiable range baseline
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append --noconftest -q \
    webob/tests/test_request.py::TestBaseRequest::test_host_port_w_http_host_and_oddball_port \
    webob/tests/test_byterange.py::test_range_for_length_end_is_none_negative_start \
    webob/tests/test_byterange.py::test_not_satisfiable)

# Starlette: query, body, streaming iterator and WebSocket round trip
(cd "$refs" && env/bin/python -I -m pytest --import-mode=append -q \
    starlette/tests/test_requests.py::test_request_query_params \
    starlette/tests/test_requests.py::test_request_body \
    starlette/tests/test_responses.py::test_streaming_response_custom_iterator \
    starlette/tests/test_websockets.py::test_websocket_send_and_receive_text)
```

These are upstream baseline checks, not webevel coverage. To rerun an upstream case eligible as written, replace the node IDs in the matching command with the source nodes from the inventory.

### Adapted shared comparisons (Python 3.12)

Return to the webevel checkout and use the same pinned `refs` environment:

```sh
"$refs/env/bin/python" -m pytest -q tests --upstream -k test_shared_
```

`--upstream` switches the shared nodes to their named reference and rejects missing or mismatched WebOb and Starlette releases. Always pair it with `-k test_shared_` for the combined run: target-only assertions are not reference tests. Without `--upstream`, the shared nodes exercise webevel and do not import either reference. A `[wsgi]` or `[asgi]` parameter (including variants with a suffix) names a **target** adapter, not an additional transport supported by a reference. Intentional differences have direct webevel assertions and a requirement link, not a parity assertion. See the [step 09 metadata and header index](coverage.md#step-09-provenance) the [step 10 body, upload and limit index](coverage.md#step-10-body-uploads-limits-and-incoming-disconnects), and the [step 12 WebSocket index](coverage.md#step-12-websocket-handshakes-and-sessions) for adapted selections. For sockets, see also the [Starlette source and divergence map](step12-provenance.md).

## Applying the contract to the suite

- Run shared HTTP cases through both adapters. Test transport-specific behavior separately. Do not require WSGI to recover combined headers or ASGI to send reason phrases ([WSGI-HTTP-001](../REQUIREMENTS.md#wsgi-http-001), [ASGI-HTTP-001](../REQUIREMENTS.md#asgi-http-001)).
- Construct either request without reading the body. Exercise explicit [body acquisition](../REQUIREMENTS.md#webevel-body-001) and [parameter acquisition](../REQUIREMENTS.md#webevel-param-001) in the cases that need them, not unconditionally in the harness. Test pre-acquisition errors too. For forms, exercise both `read_params()` and `body_io.fill()` followed directly by `POST` or `params`. A malformed form must fail during parsing, not during a byte-only fill.
- Drive each ASGI lifecycle on one event loop. Check message order, incremental delivery, failed sends and cancellation. For WSGI, exercise early iterator closure. Joining chunks is insufficient to demonstrate streaming or cleanup.
- Keep WebOb expectations for [duplicate parameters](../REQUIREMENTS.md#webob-param-001) and [host ports](../REQUIREMENTS.md#webob-req-001). Exercise WebSocket handshakes only on capable transports. Leave TG dispatch and controller binding to the integration suite.
