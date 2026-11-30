# Stream-First Media Browser

A Svelte/TypeScript frontend and FastAPI service for discovering and streaming
media in a browser. The approved design uses native browser playback, an
ID-based bounded relay, and temporary in-memory UI state rather than a
downloaded media library.

## Project status

This repository is at M6-C06, documentation and operational runbook. The
browser no-download gate passes locally and runs as a release-blocking CI
check. This does not make the current production package ready for live use:

- Provider construction is opt-in and disabled in the default Compose stack.
  The explicit provider Compose overlay enables the existing adapter, which
  obtains a short-lived API token from RedGIFs automatically. No live provider
  request or deployment smoke has been verified.
- Upstream terms, rate limits, and permitted use (O6) have not been cleared.
- Hosted access control and audience gating (O7/O8) are not implemented.
- V1 session state is held in frontend RAM and lost on reload. Backend
  session endpoints are optional future functionality, not a v1 requirement
  (D16).
- VOD HLS is opt-in and requires browser-native HLS support. Live/event,
  encrypted, and low-latency playlists are rejected; MP4 remains the fallback
  (D17).
- A real Docker/Nginx/TLS smoke has not been run in the local environment.

Do not use live provider credentials or deploy to the public internet until the
release gates in [the upstream checklist](docs/upstream-compliance-checklist.md)
and [the runbook](docs/runbook.md) are cleared.

## Run the app locally

The Windows scripts install and run the local backend and frontend. They open
the frontend in your default browser and keep each server in its own console
window:

1. Install Python 3.11+ and Node.js 22.12+ (which includes npm).
2. Double-click `install.bat` once.
3. Double-click `start.bat` to start the API and frontend and open
   `http://127.0.0.1:5173`.
4. Double-click `stop.bat` to stop both local processes.

The scripts create a Python virtual environment, install the locked runtime
dependencies and frontend packages, and copy `.env.example` to `.env` without
overwriting an existing `.env`. They bind only to `127.0.0.1`. If a required
runtime is missing or a default port is occupied, the script reports the
problem instead of silently exiting. The frontend's `/health/ready` path
proxies to the backend as a local connectivity check.

By default `.env` sets `UPSTREAM_PROVIDER=disabled`, so the app does not make
live provider requests. The existing RedGIFs adapter uses a temporary token
endpoint and does not require a user-issued API key, but before enabling it,
review and confirm the provider's terms, permitted automated access, and rate
limits. The repository's [upstream checklist](docs/upstream-compliance-checklist.md)
currently records that review as open. After it is cleared, set
`UPSTREAM_PROVIDER=redgifs` in `.env` and restart the app. No fake content is
substituted when the provider is disabled.

The frontend proxies API requests to the local backend. The default local
configuration uses native browser playback; HLS support remains disabled
unless explicitly enabled and supported by the browser.

To start manually, install `backend/requirements-runtime.lock` into a Python
3.11+ environment and run `npm.cmd --prefix frontend ci`; then set
`APP_ENV=development` and run `python -m uvicorn backend.app.main:app
--host 127.0.0.1 --port 8000`, followed by
`npm.cmd --prefix frontend run dev -- --host 127.0.0.1 --port 5173`.

### 8) Production/private deployment

This repository also includes a private Compose deployment for a trusted network, but it is not approved for public or live-provider deployment. See:

- [deploy/README.md](deploy/README.md)
- [docs/runbook.md](docs/runbook.md)
- [docs/upstream-compliance-checklist.md](docs/upstream-compliance-checklist.md)

Do not enable live provider use until O6/O7/O8 are cleared.

## Repository map

- `frontend/`: Svelte application, browser tests, and generated frontend types.
- `backend/app/`: FastAPI API, provider boundary, resolver, relay, security, and
  observability.
- `backend/tests/`: provider fakes, relay fixtures, and backend test suites.
- `tests/compliance/`: release-blocking no-download scenario and harness checks.
- `docs/`: architecture summary, API reference, privacy statement, operational
  runbook, and release checklists.
- `deploy/`: production Dockerfiles, Compose topology, Nginx configuration,
  and private-deployment instructions.

## Development and verification

Use Python 3.12+ and Node.js 22.12+ with npm. From the repository root:

```powershell
python -m pip install -r backend/requirements.lock
npm.cmd --prefix frontend ci
$env:APP_ENV = "test"
python -B -m unittest discover -s backend/tests -t . -v
python -B -m unittest tests.documentation.test_docs -v
python -B -m unittest tests.compliance.test_harness_selfcheck -v
```

Frontend verification:

```powershell
npm.cmd --prefix frontend run check
npm.cmd --prefix frontend run test:unit
npm.cmd --prefix frontend run check:schema
npm.cmd --prefix frontend run build
```

The complete CI workflow also installs Chromium and runs the browser E2E and
release-blocking no-download scenario. The API's generated OpenAPI document is
committed at [`docs/openapi.json`](docs/openapi.json); regenerate it with
`python -B tools/docs/openapi_reference.py` and check it with
`python -B tools/docs/openapi_reference.py --check`.

## Documentation

- [Architecture and implemented boundaries](docs/architecture.md)
- [API reference](docs/api.md) and [generated OpenAPI](docs/openapi.json)
- [Privacy statement and limitations](docs/privacy.md)
- [Operational runbook](docs/runbook.md)
- [Upstream compliance and release checklist](docs/upstream-compliance-checklist.md)
- [Security review evidence](docs/security-review.md)
- [Private deployment instructions](deploy/README.md)
