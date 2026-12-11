"""Background checker thread for Watchdog.

Each enabled site is checked on its own schedule. A site is only marked
DOWN after its configured number of consecutive failures (retries), which
avoids false alarms from single blips. State transitions are written to
the events table and forwarded to the alerter.

"""

import logging
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("watchdog.checker")

USER_AGENT = "WatchdogUptimeMonitor/1.0"


def http_check(url: str, timeout: int) -> tuple[bool, int | None, float | None, str | None]:
    """Do one HTTP(S) GET. Returns (ok, status_code, response_ms, error)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ms = (time.monotonic() - start) * 1000
            code = resp.status
            return (200 <= code < 400, code, round(ms, 1), None)
    except urllib.error.HTTPError as exc:
        ms = (time.monotonic() - start) * 1000
        return (False, exc.code, round(ms, 1), f"HTTP {exc.code}")
    except urllib.error.URLError as exc:
        ms = (time.monotonic() - start) * 1000
        reason = exc.reason
        return (False, None, round(ms, 1), str(reason))
    except Exception as exc:
        ms = (time.monotonic() - start) * 1000
        return (False, None, round(ms, 1), f"{type(exc).__name__}: {exc}")


class Checker(threading.Thread):

    daemon = True

    def __init__(self, db, alerter):
        super().__init__(name="watchdog-checker")
        self.db = db
        self.alerter = alerter
        self._stop = threading.Event()
        self._next_run: dict[int, float] = {}
        self._fail_streak: dict[int, int] = {}

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        log.info("Checker thread started")
        while not self._stop.is_set():
            try:
                now = time.time()
                for site in self.db.list_sites():
                    if not site["enabled"]:
                        continue
                    site_id = site["id"]
                    if now < self._next_run.get(site_id, 0):
                        continue
                    self._next_run[site_id] = now + max(10, site["interval_sec"])
                    try:
                        self._check_site(site)
                    except Exception:
                        # One bad site must never stop checking for all sites.
                        log.exception("check failed for site %s", site_id)
            except Exception:
                # Never let the checker thread die: a dead thread means
                # "Last check" goes stale forever with no error shown.
                log.exception("checker loop failed, will retry")
            self._stop.wait(2)

    def _check_site(self, site: dict) -> None:
        site_id = site["id"]
        ok, code, ms, error = http_check(site["url"], site["timeout_sec"])
        self.db.record_check(site_id, ok, code, ms, error)

        if ok:
            was_down = self._fail_streak.get(site_id, 0) >= site["retries"]
            self._fail_streak[site_id] = 0
            if was_down:
                self.db.record_event(site_id, "UP", f"Recovered (HTTP {code}, {ms} ms)")
                self.alerter.send(
                    f"Watchdog: {site['name']} is back UP",
                    f"{site['url']} recovered. HTTP {code}, {ms} ms.",
                )
                log.info("%s recovered", site["name"])
            return

        streak = self._fail_streak.get(site_id, 0) + 1
        self._fail_streak[site_id] = streak
        if streak == site["retries"]:
            detail = f"HTTP {code}" if code else (error or "connection failed")
            self.db.record_event(site_id, "DOWN", detail)
            self.alerter.send(
                f"Watchdog: {site['name']} is DOWN",
                f"{site['url']} failed {streak} checks in a row. Last error: {detail}",
            )
            log.warning("%s is DOWN (%s)", site["name"], detail)
