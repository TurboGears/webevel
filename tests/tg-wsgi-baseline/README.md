# TurboGears WSGI baseline (step 07)

Original [TG2 revision `7cfd2a2e`](https://github.com/TurboGears/tg2/tree/7cfd2a2e1d98544e609f0122c2b4584be4740376), without source edits. This is the WebOb control run for [WEBEVEL-TEST-002](../../REQUIREMENTS.md#webevel-test-002), not a migration verdict.

## Reproduce from a fresh checkout

Start from the repository root as a non-root user with Docker and access to Docker Hub, GitHub and PyPI. Run the suite as that user inside the container: TG's Mako tests exercise the fallback for unwritable directories, which root can bypass. The pinned image is Debian 12, Linux x86-64, CPython 3.12.12. Like the pinned [TG workflow](https://github.com/TurboGears/tg2/blob/7cfd2a2e1d98544e609f0122c2b4584be4740376/.github/workflows/run-tests.yml), install crank, backlash and Ming from Git, the editable TG `testing` extras, repoze.who and pytest-cov. Use the same pre-release policy but pin every resolved package in [requirements.txt](requirements.txt), including WebOb 1.8.11 and WebTest 3.0.7. The workflow's floating crank HEAD now declares 0.10.0, outside TG's `>=0.9.0,<0.10.0` range. The lock selects the compatible 0.9.0 Git revision available at the TG pin, including the `_method` override removal exercised by TG. No dependency check is bypassed.

No external service is needed. The suite uses WebTest in-process, SQLite with test-owned databases and Ming's in-memory `mim` backend; MongoDB connection-URL tests do not need a daemon. The container does not receive host credentials or pytest configuration. No Coveralls upload, plugins beyond the locked environment, selection flags, or new exclusions. Keep TG's own pytest settings, including its coverage reports.

```sh
out=$(mktemp -d)
docker run --rm -i --platform linux/amd64 --user "$(id -u):$(id -g)" \
  -e HOME=/tmp -e LANG=C.UTF-8 -e LC_ALL=C.UTF-8 -e TZ=UTC -e PYTHONHASHSEED=0 \
  --mount "type=bind,src=$PWD/tests/tg-wsgi-baseline,dst=/baseline,readonly" \
  --mount "type=bind,src=$out,dst=/results" \
  python@sha256:6760942332f453ec141ea470fa3bfb790e84e11edcf0b6331b98bee6091a7b69 \
  bash -se <<'SH'
git clone --quiet https://github.com/TurboGears/tg2.git /tmp/tg2
cd /tmp/tg2
git checkout --quiet --detach 7cfd2a2e1d98544e609f0122c2b4584be4740376
test -z "$(git status --porcelain)"
python -m venv /tmp/venv
. /tmp/venv/bin/activate
python -m pip install pip==26.1.1 setuptools==82.0.1 wheel==0.47.0 packaging==26.4
python -m pip install --no-build-isolation --pre -r /baseline/requirements.txt -e '.[testing]'
python -m pip check
python -m pip freeze --all --exclude TurboGears2 > /results/resolved.txt
diff -u /baseline/requirements.txt /results/resolved.txt

rc=0
python -m pytest --collect-only -q > /results/collect.log 2>&1 || rc=$?
printf 'collect %s\n' "$rc" > /results/exit-status.txt
test "$rc" -eq 0
# TG's --cov-append also writes coverage during collection; measure the run alone.
rm -f .coverage coverage.lcov
python -m pytest --cov=tg --junitxml=baseline.xml > /results/run.log 2>&1 || rc=$?
printf 'run %s\n' "$rc" >> /results/exit-status.txt
cp baseline.xml /results/
exit "$rc"
SH
printf 'Replay artifacts: %s\n' "$out"
```

## Results

| Command | Exit status | Result |
|---|---:|---|
| `python -m pytest --collect-only -q` | 0 | 1,030 collected; [node IDs and collection log](collect.log) |
| `python -m pytest --cov=tg --junitxml=baseline.xml` | 0 | 1,027 passed, 3 skipped, 0 failures, 0 errors, 0 xfails or xpasses; 99% TG line coverage (24 of 5,061 statements missed) |

See the [per-case JUnit report](baseline.xml), [run log](run.log) and [exit statuses](exit-status.txt). The three inherited skips are `test_default_chameleon_genshi_renderer`, `test_chameleon_genshi_base` and `test_chameleon_genshi_inheritance`. The pinned tests call `pytest.skip()` if `tgext.chameleon_genshi` cannot be imported; the optional renderer is not in the workflow's testing extras. No tests were removed or marked to skip or xfail for this baseline.

The locked recipe reproduced the collection, per-case outcomes, skip reasons, both exit statuses and the coverage summary in a second clean checkout. Compare collected node IDs and each JUnit case's outcome, not raw files: runtimes, paths and timestamps can differ. In the XML, `skipped` with type `pytest.xfail` is an expected failure, distinct from an ordinary skip. Check the console summary for unexpected passes too (non-strict XPASS can look like a pass in JUnit).

## WebOb import inventory

Run `git grep -nE '^[[:space:]]*(from webob|import webob)' -- tg tests` in the pinned TG tree to regenerate the direct import inventory.

| Pinned files | WebOb dependency |
|---|---|
| `tg/request_local.py` | `Request`, `Response`, `HTTPBadRequest`, `PATH_SAFE`; also reads the private language parser `_parsed`. |
| `tg/wsgiapp.py`, `tg/controllers/dispatcher.py`, `tg/exceptions.py`, `tg/support/responses.py`, `tg/support/statics.py` | HTTP exception classes and exports, `status_map`; dispatcher also gets `WebObResponse` indirectly from `tg.request_local`. |
| `tg/configuration/auth/fastform.py`, `tg/configuration/auth/setup.py` | Form request and redirect/unauthorized exceptions. |
| `tg/appwrappers/auth.py` | `iter_close`; also uses `_fast_setattr` to bind a plugin's environment, `is_body_seekable`/`body_file_raw` to rewind, and `get_response()` and `app_iter=`/`app_iter` for streaming and challenge replacement. |
| `tg/decorators/decoration.py`, `tg/jsonify.py`, `tg/util/webtest.py` | `create_accept_header`, `MultiDict`, `environ_from_url`, respectively. |
| `tests/test_auth_wrapper.py`, `tests/test_auth_wrapper_acceptance.py` | WebOb request/response fixtures for plugin environment replacement, streaming, and authentication challenges. Both suites stay in the comparison. |
| `tests/test_fastform.py`, `tests/test_jsonify.py`, `tests/test_rest_controller_dispatch.py`, `tests/test_stack/rendering/controllers/root.py`, `tests/test_stack/test_authz.py`, `tests/test_statics.py`, `tests/test_tg_controller_dispatch.py` | WebOb request/response, `MultiDict` and exception fixtures; the TG controller dispatch fixture also reads `webob._parsed_query_vars` directly. |
| `pyproject.toml` | Direct TG dependency; remove it from the candidate, not from WebTest. |

Migrate fixtures used by TG without changing what the tests assert. For example, `TestTGController::test_before_with_args` keeps checking `__my_before__5` after its fixture reads `request.GET['x']` instead of `webob._parsed_query_vars` ([WEBEVEL-CORE-002](../../REQUIREMENTS.md#webevel-core-002)). `TestTGController::test_removed_spurious_content_type` keeps checking the absence of `Content-Type` after its controller returns a 204 response instead of raising `HTTPNoContent` ([WEBEVEL-EXC-001](../../REQUIREMENTS.md#webevel-exc-001)). Do not replace WebTest's client-side requests; `test_before_controller_without_script_name` deliberately modifies one of those, not a TG request.

## Isolated candidate and comparison

- [Step 25](https://github.com/TurboGears/webevel/issues/27) installs the [step 24 wheel](https://github.com/TurboGears/webevel/issues/26) in a separate environment and produces a request-adapter patch from the same clean TG pin. It verifies the real adapter with an ordinary controller, a JSON submission and a mounted app. `body_file` and `app_iter` belong only to TG's WSGI request and response subclasses, respectively.
- [Step 26](https://github.com/TurboGears/webevel/issues/28) extends 25's patch through the response path and publishes **one cumulative patch** (or immutable authorized revision) against the original pin. Do not apply 25 on top of the cumulative patch. The deployed WSGI adapter, not test middleware, owns compatibility. Record the patch or revision identity and wheel SHA-256; do not modify or push the baseline TG tree.
- [Step 27](https://github.com/TurboGears/webevel/issues/29) independently repeats the baseline. In a separate fresh clone, use `git apply --check` then `git apply` for the step 26 patch (or check out the authorized revision). Install the exact wheel and editable candidate with the same environment and locked dependencies, except for recorded migration changes. Keep WebOb installed for WebTest. Capture both commands again with `candidate.xml` for the migrated run. Compare by node, account for every collection and outcome change, and verify that the dispatched request, response and exceptions actually use the installed wheel. Step 27 owns the verdict.

The [middleware allowlist](../../TURBOGEARS_CHANGES.md#wsgi-middleware-rule) defines the approved body-acquisition transformations for this comparison. The [changed expectations](../../TURBOGEARS_CHANGES.md#changed-expectations) identify the three state and three redirect nodes verified against the pinned source. Keep all other assertions unless a specific requirement authorizes a change; record the old and new behavior with its ID before accepting a new difference.
