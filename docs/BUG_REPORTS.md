# Bug reports

How the Bug Report page, its online service and the dashboard work, and how to maintain them. For players, see
[README.md](../README.md#reporting-a-problem).

## The launcher's side

| File | Work |
|---|---|
| `launcher/src/bug_report.cpp` | State of the page: one helper command at a time |
| `launcher/src/bug_report_page.cpp`, `my_reports_page.cpp` | Drawing |
| `tools/report_flow.py` | The commands: list, prepare, send, follow |
| `tools/bug_report.py` | Logs, sessions, technical details, the report and its preview |
| `tools/report_privacy.py` | The privacy filter |
| `tools/report_service.py`, `report_http.py` | The service's API and the HTTPS request |
| `tools/report_history.py` | Files in the launcher's `user` folder |

* The newest five game sessions are listed, older ones that have a recent F5 report, and launcher logs of attempts in which the game
  did not start. Only these files can be chosen. When the last update of the launcher failed, the newest launcher log is listed as
  **Update problem** and takes the update lines of `launcher_window.log` along.
* An F5 report is made in the game with F5 or **Capture Bug Report** in the Mod Menu and stays on the PC. Its facts name what is
  unavailable or inactive instead of leaving it empty, keep the last failure of an assist, and list the newest events first. A
  capture whose screenshot failed is kept and says so.
* A report is about one log. The launcher log, version check and window log of the same session are added to it, cut to the
  lines of that session. Everything added is in the preview.
* **Prepare** filters the text and writes a draft. **Send** takes that draft, checked by its SHA-256, and never reads a log again.
* Before a request leaves, its random keys are written down. A repeated request returns the report already filed, so a lost
  answer, a closed launcher or a second click does not make a second report.
* The crash report's file (`UE4Minidump.dmp`) follows in pieces of 64 KiB, only when the player ticks its box. The filter
  cannot clean a binary file, and the page says so.

| File in `user` | Holds |
|---|---|
| `bug_reports.json` | My reports with their private receipts, and requests without an answer |
| `bug_report_draft.json` | The draft last prepared, until it is sent |
| `bug_report_client_id` | A random number, used only for the service's limits |

A receipt is what opens a report; only this PC has it and the service keeps its salted hash. Removing the files removes the list,
not the reports.

## The service

`server/it-takes-one-bug-reports` is a Cloudflare Worker with one Durable Object that stores everything in SQLite.

| Name | Kind |
|---|---|
| `it-takes-one-bug-report` | Worker |
| `REPORTS` | Binding of the Durable Object `ItTakesOneReportDesk` |
| `REPORT_LIMITER` | Rate limit per address before the Durable Object is woken |
| `ITO_BUG_REPORT_ADMIN_TOKEN` | Secret of the dashboard |

| File | Work |
|---|---|
| `src/worker.js` | Entry point, edge limit, Durable Object |
| `src/api.js` | Public API under `/v1/reports` |
| `src/admin.js`, `admin_page.js` | Dashboard under `/admin` |
| `src/service.js`, `reports.js` | Rules and storage |
| `src/limits.js`, `stats.js`, `sha256.js` | Limits, counts, hashing |
| `local/` | The same service on this PC, for tests and development |

What is kept: the newest 500 reports and the newest 100 crash reports of up to 8 MiB. An upload not finished after 24 hours is
dropped. One launcher sends 2 reports an hour and 10 a day; one address 30 a day; everyone together 300 a day. Hashes used
for the limits are forgotten after a day.

## Checking it on this PC

None of these commands reaches the published service.

```powershell
.\tools\test.ps1 -Filter bug-report-all
.\tools\worker.ps1 -Check
.\tools\worker.ps1 -DryRun
```

The tests need Node.js 22.13 or newer. To try the launcher against a local copy, start the service and then open the launcher from a
terminal with the address set. Only an address of this PC is accepted.

```powershell
cd server\it-takes-one-bug-reports
$env:ITO_BUG_REPORT_ADMIN_TOKEN = '<any text of 24 characters or more>'
node local/server.js --port 8787 --db reports.sqlite
```

```powershell
$env:ITO_BUG_REPORT_URL = 'http://127.0.0.1:8787'
```

The local dashboard is at `http://127.0.0.1:8787/admin`.

## Publishing it

Publishing is always done by hand. It needs Wrangler, signed in to the Cloudflare account.

1. Look at `namespace_id` in `wrangler.toml`: no other rate limit of the account may use the same number.
2. `.\tools\worker.ps1 -DryRun` makes the bundle and uploads nothing.
3. `.\tools\worker.ps1` publishes the Worker. The first time, this creates its storage.
4. Set the secret, a long random text used nowhere else:

```powershell
cd server\it-takes-one-bug-reports
npx --no-install wrangler secret put ITO_BUG_REPORT_ADMIN_TOKEN
```

The token is never written into a file of the repository, the launcher or an address. Setting it again replaces it.

`.\tools\worker.ps1 -Status` shows what is published and `.\tools\worker.ps1 -Logs` follows the Worker's log, which has no text
of a report.

## The dashboard

`/admin` on the service's address asks for the token and keeps it only until its tab is closed. It lists, searches and filters the reports, shows the log, downloads the crash report, changes the status, answers the player and
deletes.

| Status | What the player sees |
|---|---|
| New, Investigating | The status |
| Awaiting your test | The question whether it is fixed; the answer appears in the dashboard with the version it was given on |
| Fixed | The version with the correction |
| Cannot reproduce, Duplicate, Not a bug, Closed | The status |

A message to the player can go with any status. Saving the status again as Awaiting your test asks the question again. A deleted
report leaves the service with its log and crash report; the player's list keeps its last known status.
