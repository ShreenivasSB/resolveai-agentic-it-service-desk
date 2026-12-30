# ResolveAI web frontend validation report

## Environment and methodology

- Date: 30 December 2026 (local Windows environment).
- Python 3.12.4, existing `.venv`, pytest 9.2.0, FastAPI/Uvicorn, SQLite, mock LLM mode and BM25 for the browser run.
- The real Uvicorn application was served at `http://127.0.0.1:8766` using separate `data/frontend-validation.db` and `data/frontend-validation-checkpoints.db` files. Browser actions used the configured local demo employee and reviewer tokens. The existing service desk database was not used by the browser tests.
- Playwright drove Chromium using the rendered browser controls. Additional same-origin Fetch requests verified server response codes and persisted approval/account state. Screenshots were saved from the actual application and visually inspected.
- The existing Pytest fixtures use isolated SQLite files and deterministic configured providers. The repo's default pytest selection excludes the live integration marker.

## Automated regression results

| Run | Result | Elapsed |
|---|---|---:|
| Baseline before implementation, `python -m pytest -q` | 47 passed, 1 deselected | 66.72 s |
| Regression after API and UI implementation | 47 passed, 1 deselected | 80.10 s |
| Final regression including `test_web_frontend.py` | 48 passed, 1 deselected | 62.17 s |
| `python -m ruff check .` | All checks passed | — |
| `git diff --check` | No whitespace errors (Windows line-ending warning only) | — |

The new contract test requests the HTML shell and JavaScript/CSS assets, checks the page CSP, verifies authenticated identity and checks scoped employee analytics and reviewer-only approval access. Existing regression tests cover the Streamlit flow, RBAC, approval recovery, concurrent decisions and the underlying workflow.

## Browser-to-backend execution

| Case | Observed outcome | Result |
|---|---|---|
| Invalid credential | Browser displayed HTTP 401 error; reviewer subsequently connected successfully | Pass |
| Dashboard | Loaded 50 historical records initially, then 53 after three submitted incidents; final totals 37 resolved/closed, 16 escalated, 0 pending | Pass |
| Automatic incident submission and clarification | INC-9C8729C1 paused for clarification; VPN clarification resumed the workflow and produced Resolved, P3, with KB-001 evidence | Pass |
| Delayed investigation | Created an open account-lock incident without auto-investigation; Start investigation reached Awaiting Approval | Pass |
| Reviewer rejection | INC-FF538665 displayed Escalated and rejected; stored approval `executed=false` | Pass |
| Reviewer approval | INC-5C95CFF8 displayed Resolved; two verification tool outputs were visible; stored approval `executed=true` and account ACC-002 `active` | Pass |
| Duplicate decision | Replaying the completed approval via its actual REST endpoint returned HTTP 409 | Pass |
| Incident search | Unique browser VPN title returned one result; nonexistent search returned an explicit empty state | Pass |
| Status and priority filters | Resolved/P3 returned 17 rows, all showing Resolved and P3 | Pass |
| Employee role | EMP001 had a read-only employee field, approval navigation hidden, one scoped recent incident and analytics count of one | Pass |
| Employee reviewer endpoint | Direct authenticated `GET /approvals` returned HTTP 403 | Pass |
| Form validation | Empty issue description failed native browser constraint validation | Pass |
| Untrusted title | `<img src=x onerror=alert(1)>` appeared as literal text; no matching image element was created | Pass |
| System health | Real health data and simulated service table loaded | Pass |
| Desktop layout | Inspected dashboard, incident and approval screens at 1440 × 900 | Pass |
| Mobile dashboard, list and form | Inspected at 390 × 844; dashboard/list document scroll width matched client width and the form had no page overflow; wide tables scroll inside their container | Pass |

## Reproduce

Run the deterministic tests from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

For a fresh browser demo, choose unused database filenames and start the server in a PowerShell terminal:

```powershell
$env:RESOLVEAI_DB_PATH = 'data/web-demo.db'
$env:RESOLVEAI_CHECKPOINT_DB_PATH = 'data/web-demo-checkpoints.db'
$env:RESOLVEAI_LLM_MODE = 'mock'
$env:RESOLVEAI_RETRIEVAL_STRATEGY = 'bm25'
$env:RESOLVEAI_AUTH_ENABLED = 'true'
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8766
```

Open the browser at `http://127.0.0.1:8766/`. Use the reviewer token documented in the README. Submit `It is broken. Help me.` for EMP001, then send `My corporate VPN is not connecting.`. Submit `My corporate account is locked after repeated login failures.` for EMP002 with automatic investigation disabled and start it from the detail screen. Reject the pending approval. Submit a second account-lock complaint for EMP002 and approve it. Check resolution, verification evidence, approval history, search and system health. Disconnect and reconnect as EMP001 to inspect the restricted view. Resize the browser to mobile dimensions.

## Screenshots

- [Desktop overview](docs/frontend-dashboard.png)
- [Incident workflow and results](docs/frontend-incident.png)
- [Approval centre](docs/frontend-approval.png)
- [Mobile overview](docs/frontend-mobile.png)

## Final local startup check

After completing isolated validation, started the normal loopback FastAPI service on port 8000 and Streamlit on port 8501. Both health requests returned HTTP 200, and Streamlit returned `ok`. The browser connected as the local reviewer and retrieved 50 seeded incidents, 35 resolved/closed, 15 escalated and a 70% resolution rate from the normal database. API health reported mock mode, BM25 retrieval and authentication enabled.

## Failures, adjustments and limitations

- The first sandboxed loopback server was unreachable. The real browser tests ran after starting a loopback-only server with network execution permission. Two initial Playwright scripts stopped on overly strict locator assertions. Targeting the accessible combobox and the visible view heading allowed the flows to complete.
- Visual inspection exposed excessively narrow mobile table columns. A minimum table width and local horizontal scrolling were added; the mobile dashboard and list were checked again. An initial missing favicon request was corrected by adding a local icon. Other observed browser console errors corresponded to deliberate HTTP 401, 403 and 409 checks.
- Browser automation was run interactively through Playwright. The repository contains the repeatable Pytest contract test and the above demo instructions; the Playwright interaction snippets are not part of its automated test suite.
- The live-LLM integration test was intentionally deselected by existing pytest configuration. Real provider calls, alternative browser engines, device hardware, fresh installations, Docker and deployed HTTPS were not verified by this change.
- The `Request more investigation` control uses the existing approval decision endpoint. Its browser interaction, all pagination boundaries, network-disconnection recovery and full accessibility auditing were not separately exercised.
- Workflow progress reflects saved backend metadata and traces after synchronous operations, with manual refresh for external changes. There is no live streaming channel. All environment changes are synthetic SQLite operations. Bearer tokens must be re-entered after reload.
