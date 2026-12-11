# Watchdog

A lightweight uptime monitor that runs on your own machine.

Add your websites, and it checks them on a schedule, keeps the
full history, shows a live dashboard, and pings you on Telegram
or email the moment something goes down or comes back up. No
Docker, no server to rent.

## Screenshots

![Watchdog dashboard, desktop](../screenshots/watchdog/watchdog-dashboard.png)

![Watchdog dashboard, phone width](../screenshots/watchdog/watchdog-dashboard-phone.png)

Both images are the real dashboard at `http://localhost:8000`,
captured in a headless browser on 11 Dec 2026. Two sites were
added through the API and monitored live: a local test web
server on `127.0.0.1:8899` (UP, HTTP 200, about 1.7 ms average,
100% uptime over 34 checks) and a dead port on `127.0.0.1:9`
(DOWN, `[Errno 111] Connection refused`, 0% uptime). The DOWN
state change is listed under Recent events. No Telegram or
email alert was sent; no alert channel was configured.

## What is real, and what is not

Real: a background thread checks each enabled site on its own
schedule with a plain HTTP GET, using only the Python standard
library for the checking itself. Every check is stored in a
local SQLite database with its status code, response time, and
timestamp. The dashboard is served on `http://localhost:8000`
and polls the API every 15 seconds. A site is only marked DOWN
after consecutive failures, not after one slow response.
Telegram and email alerts are optional and only fire on a state
change, UP to DOWN or DOWN to UP.

Not real: the "zero-dependency" wording in the code's own
docstring is not accurate for the whole app. The checking code
uses only `urllib`, but serving the dashboard needs FastAPI
and uvicorn: `requirements.txt` lists `fastapi>=0.115` and
`uvicorn>=0.30`, and `app.py` imports both. There is no hosted
service and no external monitoring network; it only watches
from the machine it runs on. No uptime or speed numbers are
claimed here, because none were measured. The dashboard
percentages are only as good as the checks actually recorded;
a site with no checks yet shows "n/a", not 100%.

## Usage

Open `http://localhost:8000` in a browser. Add your first URL
in the form at the top: a name, a URL, and a check interval in
seconds. Each site card shows its current state, a response-time
sparkline, 24h / 7d / 30d uptime, average response time, and the
last check. The pause button pauses or resumes a site, and the
delete button stops monitoring it and deletes its history after
a confirmation. Recent events are listed at the bottom of the
page.

| Action | Where | What it does |
|---|---|---|
| Add site | Form at the top of the dashboard | Starts monitoring a URL on the interval you set |
| Pause / resume | Pause button on a site card | Stops / restarts checks for that site, keeps its history |
| Delete site | Delete button on a site card | Stops monitoring and deletes the site with its full history |
| View history | Site card sparkline and stats | Last 60 checks as bars; uptime over 24h, 7d, 30d |
| View events | Recent events list | Every DOWN and UP state change, with time and detail |

## API

The dashboard uses a small JSON API, also usable on its own:

| Method and path | What it does |
|---|---|
| `GET /` | The dashboard page |
| `GET /api/sites` | All sites, each with its latest check and 24h / 7d / 30d uptime |
| `POST /api/sites` | Add a site. Body: `name`, `url`, `interval_sec`, `timeout_sec`, `retries` |
| `PATCH /api/sites/{id}` | Change a site's name, URL, interval, timeout, retries, or `enabled` |
| `DELETE /api/sites/{id}` | Delete a site and its history |
| `GET /api/sites/{id}/history?limit=60` | Recent checks for one site (limit capped at 500) |
| `GET /api/events?limit=30` | Recent state-change events (limit capped at 200) |
| `GET /api/status` | Site counts, how many are down, whether Telegram / email are on, uptime in seconds |

Adding a site rejects a URL that does not start with `http://`
or `https://`, rejects a check interval outside 10 to 86400
seconds, and rejects a URL that is already being monitored.

## How it works

- Checking: `checker.py` runs a daemon thread, `Checker`. It
  wakes every 2 seconds, and for each enabled site whose next
  run time has arrived, it does one HTTP GET with
  `urllib.request` and the user agent `WatchdogUptimeMonitor/1.0`.
  A status code from 200 to 399 counts as up; anything else, or
  a connection error, counts as down. The next run is set to
  now plus the site's interval, with a floor of 10 seconds.
  Defaults are a 60-second interval, a 15-second timeout, and
  2 retries.
- Marking a site down: the checker keeps a failure streak per
  site. A site is only marked DOWN when the streak reaches its
  `retries` value, so with the default of 2, the second failure
  in a row triggers the DOWN event and alert. A successful check
  resets the streak to 0, and if the site was down, it records
  an UP event and sends a recovery alert.
- Storage: `db.py` uses SQLite, file `watchdog.db`, with WAL
  mode and foreign keys on. Three tables: `sites` (name, URL,
  interval, timeout, retries, enabled), `checks` (one row per
  check: site, timestamp, up or down, status code, response
  time in milliseconds, error), and `events` (site, timestamp,
  DOWN or UP, detail). Deleting a site deletes its checks and
  events too. Uptime percentages are counted from the stored
  checks over the last 24 hours, 7 days, or 30 days.
- Dashboard: `app.py` is the entry point. It starts the
  checker thread, then serves the dashboard with FastAPI and
  uvicorn on `127.0.0.1`, port 8000 by default. The page in
  `templates/dashboard.html` is plain HTML, styled by
  `static/style.css`. `static/app.js` polls `/api/sites`,
  `/api/events`, and `/api/status` every 15 seconds, draws each
  site's last 60 checks as a canvas sparkline (green bars for
  up, red for down), and shows "n/a" for any uptime window with
  no checks yet.
- Alerts: `alerts.py` sends through Telegram, email, or both,
  only when configured. Telegram posts to the Bot API
  `sendMessage` with a bot token and chat id. Email sends with
  `smtplib`, STARTTLS, default port 587. If neither channel is
  configured, or if the environment variable
  `WATCHDOG_DRY_RUN` is set to `1`, alerts are only written to
  the log, which is how local testing stays safe. An alert
  failure is logged and never breaks the checker.

## Alerts setup

Alerts are optional. Without them, Watchdog still monitors
everything and logs state changes to the dashboard.

Copy `config.example.json` to `config.json` and fill in your
own values. Any section left empty is skipped. The example file
holds only placeholder values.

Telegram: message BotFather on Telegram and create a bot to get
a token, message your bot once, then open
`https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a
browser to find your chat id. Put the token and chat id in
`config.json`.

Email: fill in the `email` section with your SMTP details. For
Gmail, use an app password, not your normal password.

Restart the app after editing `config.json`. `config.json` is
in `.gitignore`, so your real tokens are not committed.

## Project layout

```
watchdog/
  app.py               # entry point: FastAPI app + dashboard routes
  checker.py           # background checking thread
  db.py                # SQLite storage (sites, checks, events)
  alerts.py            # Telegram + email delivery
  templates/           # dashboard HTML
  static/              # dashboard CSS and JS
  config.example.json  # alert configuration template
```

## How to run

These steps were run on this Linux VM on 11 Dec 2026 with
Python 3.12, FastAPI 0.167.0, and uvicorn. The dashboard came
up at `http://localhost:8000` and two test sites were added
and monitored (see Screenshots above).

You need Python 3.10 or newer.

```bash
git clone https://github.com/MASHHOOD2019/watchdog.git
cd watchdog
pip install -r requirements.txt
python app.py
```

Open `http://localhost:8000` in your browser. Add your first
URL in the form at the top.

The port can be changed with the `WATCHDOG_PORT` environment
variable; the default is 8000. The server only listens on
`127.0.0.1`, so the dashboard is reachable from the same
machine only.

On Windows, you can run it the same way from a terminal, or
wrap it in a `.bat` file:

```bat
@echo off
cd /d %~dp0
python app.py
pause
```

## Requirements

- Python 3.10 or newer
- FastAPI 0.115 or newer, and uvicorn 0.30 or newer (from
  `requirements.txt`; the checker itself needs only the
  standard library)
- A URL to watch, starting with `http://` or `https://`
- For alerts only: a Telegram bot token and chat id, or SMTP
  details

## License

MIT. See `LICENSE`.
