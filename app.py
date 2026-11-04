"""Watchdog - zero-dependency uptime monitor.

Single entry point: starts the background checker thread and serves the
live dashboard on http://localhost:8000

    python app.py

Optional config file (config.json) next to this file enables Telegram
and/or email alerts. Copy config.example.json to get started.
"""

import logging
import os
import sys
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from alerts import Alerter, load_config
from checker import Checker
from db import Database

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s: %(message)s",
)
log = logging.getLogger("watchdog")

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "watchdog.db")
CONFIG_PATH = os.path.join(HERE, "config.json")

db = Database(DB_PATH)
config = load_config(CONFIG_PATH)
alerter = Alerter(config, dry_run=os.environ.get("WATCHDOG_DRY_RUN") == "1")
checker = Checker(db, alerter)
checker.start()

app = FastAPI(title="Watchdog", version="1.0.0")
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")


# ---------- API models ----------

class SiteIn(BaseModel):
    name: str
    url: str
    interval_sec: int = 60
    timeout_sec: int = 15
    retries: int = 2


class SiteUpdate(BaseModel):
    name: str | None = None
    url: str | None = None
    interval_sec: int | None = None
    timeout_sec: int | None = None
    retries: int | None = None
    enabled: int | None = None


# ---------- pages ----------

@app.get("/", response_class=HTMLResponse)
def index():
    with open(os.path.join(HERE, "templates", "dashboard.html"), encoding="utf-8") as f:
        return f.read()


# ---------- API ----------

@app.get("/api/sites")
def api_sites():
    out = []
    for site in db.list_sites():
        latest = db.latest_check(site["id"])
        out.append({
            **site,
            "latest": latest,
            "uptime_24h": db.uptime(site["id"], 24),
            "uptime_7d": db.uptime(site["id"], 24 * 7),
            "uptime_30d": db.uptime(site["id"], 24 * 30),
        })
    return out


@app.post("/api/sites", status_code=201)
def api_add_site(body: SiteIn):
    url = body.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "URL must start with http:// or https://")
    if not (10 <= body.interval_sec <= 86400):
        raise HTTPException(400, "Check interval must be between 10 and 86400 seconds")
    try:
        site_id = db.add_site(body.name.strip() or url, url,
                              body.interval_sec, body.timeout_sec, body.retries)
    except Exception:
        raise HTTPException(400, "That URL is already being monitored")
    return {"id": site_id}


@app.patch("/api/sites/{site_id}")
def api_update_site(site_id: int, body: SiteUpdate):
    site = db.get_site(site_id)
    if not site:
        raise HTTPException(404, "Site not found")
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if "url" in fields and not fields["url"].startswith(("http://", "https://")):
        raise HTTPException(400, "URL must start with http:// or https://")
    db.update_site(site_id, **fields)
    return {"ok": True}


@app.delete("/api/sites/{site_id}")
def api_delete_site(site_id: int):
    if not db.get_site(site_id):
        raise HTTPException(404, "Site not found")
    db.delete_site(site_id)
    return {"ok": True}


@app.get("/api/sites/{site_id}/history")
def api_history(site_id: int, limit: int = 60):
    if not db.get_site(site_id):
        raise HTTPException(404, "Site not found")
    return db.recent_checks(site_id, min(limit, 500))


@app.get("/api/events")
def api_events(limit: int = 30):
    return db.recent_events(min(limit, 200))


@app.get("/api/status")
def api_status():
    sites = db.list_sites()
    down = 0
    for s in sites:
        latest = db.latest_check(s["id"])
        if latest and not latest["ok"] and s["enabled"]:
            down += 1
    return {
        "sites": len(sites),
        "enabled": sum(1 for s in sites if s["enabled"]),
        "down": down,
        "telegram": alerter.telegram_enabled,
        "email": alerter.email_enabled,
        "uptime_sec": round(time.time() - START_TIME),
    }


START_TIME = time.time()


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("WATCHDOG_PORT", "8000"))
    log.info("Dashboard at http://localhost:%d", port)
    if not alerter.telegram_enabled and not alerter.email_enabled:
        log.info("No alerts configured (see config.example.json). Alerts will be logged only.")
    uvicorn.run(app, host="127.0.0.1", port=port)
