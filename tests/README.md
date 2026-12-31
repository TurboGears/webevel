# webevel acceptance tests

The [requirements](../REQUIREMENTS.md) define expected behavior. The library is still a stub and several existing tests describe an older API. A failing test is not permission to change the contract.

## Upstream black-box tests

Reuse as many applicable WebOb 1.8.11 and Starlette test cases as possible. Select individual tests, not entire files. Keep the upstream test name and source path traceable.

- Use only public APIs and observable results, including WSGI output and ASGI messages. Exclude cases that depend on private state, internal call order or monkeypatching, including through fixtures.
- Preserve inputs and expected behavior. Adapt setup and calls to webevel's public API. Run the same assertions against the reference library and webevel where the contracts match.
- For an intentional difference, cite the stable requirement ID, link to the approved behavior and assert webevel's behavior directly. For example, [WEBEVEL-REDIRECT-001](../REQUIREMENTS.md#webevel-redirect-001) requires `/login` to remain relative on the wire. Do not normalize the difference away in a helper.
- Cover webevel-specific behavior separately. Reference libraries are test-only dependencies.

The [TG integration gate](../TURBOGEARS_CHANGES.md#acceptance-gate) runs separately and restricts what compatibility middleware may change.

### Planned reference runs

Keep the default webevel suite runnable with pytest alone on Python 3.10. Run the same eligible public examples against WebOb 1.8.11 and Starlette 1.11.2 separately on Python 3.12. Record the command, pinned test dependencies and upstream path and case name alongside the webevel case. Do not silently skip a missing reference. Starlette 1.11.2 requires Python 3.11 or later.

The 21 files under `reference/` are candidates, not an exact release snapshot. All nine WebOb files and Starlette's `test_responses.py` and `test_staticfiles.py` differ from those tags. Verify reused cases against the release, including fixture setup. For example, an oversized suffix range must follow [WEBEVEL-HEADER-005](../REQUIREMENTS.md#webevel-header-005), not the vendored unsatisfiable-range expectation.

## In-process client

For [WEBEVEL-TEST-003](../REQUIREMENTS.md#webevel-test-003), exercise a minimal test-only client against both a WSGI and an ASGI application. Give the client only the application and an already constructed `Request.blank()` instance. Build protocol inputs from public request data using the standard library, not from saved fixture arguments. Do not pass the request directly to a controller. The [synthetic body](../REQUIREMENTS.md#webevel-req-004) starts unread. Supply input through the public file interface or explicitly fill before reading `.body`. Separately compare short and overlong input with real WSGI acquisition, including when errors occur.

Submit a mounted URL with repeated query parameters, a custom method, headers and a nonempty byte body. Include an encoded slash: `/files/a%2Fb` must survive in ASGI's [original path](../REQUIREMENTS.md#webevel-req-005), while standard WSGI supplies the decoded `/files/a/b` in `PATH_INFO`. Verify what the application receives and capture the actual response status, separate `Set-Cookie` fields, relative `Location` and body. Respect each transport's header fidelity and cleanup rules. This test does not require implementing a cookie jar or following redirects.

## How to run

```
python -m pytest tests            # from the webevel/ project root
```

`test_*.py` contains executable tests. `conftest.py` supplies the `proto` fixture and in-process WSGI/ASGI helpers. `reference/` holds upstream source files, ignored by pytest. A reference file is not executable webevel coverage.

## Applying the contract to the suite

- Run shared HTTP cases through both adapters. Test transport-specific behavior separately. Do not require WSGI to recover combined headers or ASGI to send reason phrases ([WSGI-HTTP-001](../REQUIREMENTS.md#wsgi-http-001), [ASGI-HTTP-001](../REQUIREMENTS.md#asgi-http-001)).
- Construct either request without reading the body. Exercise explicit [body acquisition](../REQUIREMENTS.md#webevel-body-001) and [parameter acquisition](../REQUIREMENTS.md#webevel-param-001) in the cases that need them, not unconditionally in the harness. Test pre-acquisition errors too. For forms, exercise both `read_params()` and `body_io.fill()` followed directly by `POST` or `params`. A malformed form must fail during parsing, not during a byte-only fill.
- Drive each ASGI lifecycle on one event loop. Check message order, incremental delivery, failed sends and cancellation. For WSGI, exercise early iterator closure. Joining chunks is insufficient to demonstrate streaming or cleanup.
- Keep WebOb expectations for [duplicate parameters](../REQUIREMENTS.md#webob-param-001) and [host ports](../REQUIREMENTS.md#webob-req-001). Exercise WebSocket handshakes only on capable transports. Leave TG dispatch and controller binding to the integration suite.
