# Watchdog

A lightweight uptime monitor that runs on your own machine. Add your websites, and it checks them on a schedule, keeps the full history, shows a live dashboard, and pings you on Telegram or email the moment something goes down or comes back up.

No Docker, no server to rent, no heavy dependencies. Just Python, FastAPI, and SQLite. Double-click and it runs.

## What it does

- Monitors any HTTP or HTTPS URL on a schedule you choose (default every 60 seconds)
- Records every check: status code, response time, up or down, timestamp
- Live dashboard with per-site status cards, 24h / 7d / 30d uptime percentages, response-time sparklines, and a recent event log
- Telegram and email alerts on state changes (UP to DOWN, DOWN to UP)
- Retries before marking a site down, so one slow response does not page you
- Pause or resume any site, delete a site along with its full history

## Quick start

You need Python 3.10 or newer.

```bash
git clone https://github.com/MASHHOOD2019/watchdog.git
cd watchdog
pip install -r requirements.txt
python app.py
```

Open http://localhost:8000 in your browser. Add your first URL in the form at the top.

On Windows, you can run it the same way from a terminal, or wrap it in a `.bat` file:

```bat
@echo off
cd /d %~dp0
python app.py
pause
```

## Alerts

Alerts are optional. Without them, Watchdog still monitors everything and logs state changes to the dashboard.

To turn them on, copy `config.example.json` to `config.json` and fill in your values:

**Telegram** (recommended, free and instant)

1. Message [@BotFather](https://t.me/BotFather) on Telegram and create a bot. It gives you a token.
2. Message your bot once, then open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser to find your `chat_id`.
3. Put the token and chat id in `config.json`.

**Email**

Fill in the `email` section with your SMTP details. For Gmail, use an [app password](https://myaccount.google.com/apppasswords), not your normal password.

Restart the app after editing `config.json`.

## How it works

- A background thread checks every enabled site on its own schedule using the standard library (`urllib`), so there is nothing extra to install for the checking itself.
- Results go into a local SQLite database (`watchdog.db`): one row per check, plus an event row on every state change.
- A site is only marked DOWN after its configured number of consecutive failures, which filters out single blips.
- FastAPI serves both the dashboard and a small JSON API (`/api/sites`, `/api/events`, `/api/status`) that the page polls every 15 seconds.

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

## License

MIT. See [LICENSE](LICENSE).
